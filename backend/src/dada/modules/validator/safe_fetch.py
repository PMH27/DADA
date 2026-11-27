"""Descàrrega segura d'una URL pública per al validador (ADR 0010).

Regles (no negociables; hereten l'ADR 0009):
- La URL la dóna una persona, però és entrada NO fiable: només http/https als ports 80/443, sense usuari/clau, i totes les
  adreces a què resol el host han de ser públiques (res de loopback, xarxes privades, link-local ni metadades de núvol).
  La comprovació es repeteix a cada redirecció. Amb el descarregador real, la connexió es fa **a una IP ja validada**
  (`PinnedNetworkBackend`, ADR 0011): el nom no es torna a resoldre entre la comprovació i la connexió (DNS rebinding) i qualsevol
  connexió a una adreça no pública es talla a la capa de xarxa (filtre de sortida).
- En remot hi ha un temps total màxim per descàrrega (`VALIDATOR_FETCH_DEADLINE_S`) i l'espera de cortesia té un topall: si
  cal esperar més, es respon «massa peticions» en lloc de bloquejar el fil.
- User-Agent honest de la configuració; mai no se suplanta un navegador ni es reintenta amb un altre UA ni capçaleres.
- S'obeeix robots.txt (RFC 9309, `modules/press/robots.py`) i s'espera `max(Crawl-delay, validator_min_delay_s)` entre
  peticions al mateix host (l'últim instant es persisteix al cau). Cap cookie, cap sessió, cap proxy de l'entorn.
- Redireccions només dins el mateix host (i si robots.txt permet la ruta final). Límit de mida i només HTML.
- Davant 401/402/403/406/429/503 no s'insisteix mai: es retorna un resultat tipat perquè la UI avisi i ofereixi enganxar el text.
"""

import ipaddress
import json
import logging
import re
import socket
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from urllib.parse import SplitResult, urljoin, urlsplit

import httpcore
import httpx

from dada.core.config import Settings
from dada.modules.press.robots import RobotsRules, deny_all, from_status

log = logging.getLogger(__name__)

MAX_URL_CHARS = 2000
MAX_REDIRECTS = 3
ROBOTS_TTL_S = 24 * 3600
ROBOTS_ERROR_TTL_S = 3600
ALLOWED_PORTS = {80, 443}
BLOCKING_STATUSES = {401, 403, 406, 429, 503}
HTML_TYPES = ("text/html", "application/xhtml+xml")
_LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home.arpa", ".intranet")

Resolver = Callable[[str, int], list[str]]


class AccessOutcome(StrEnum):
    OK = "ok"
    URL_NOT_ALLOWED = "url_no_permesa"
    BLOCKED_ROBOTS = "bloquejat_robots"
    BLOCKED = "bloquejat"  # WAF / 401 / 403 / 406 / 429 / 503
    PAYWALL = "paywall"
    NOT_FOUND = "no_trobat"
    NOT_HTML = "no_html"
    TOO_LARGE = "massa_gran"
    NETWORK_ERROR = "error_xarxa"
    HTTP_ERROR = "error_http"
    DEMO_OFFLINE = "demo_sense_xarxa"
    INSUFFICIENT = "text_insuficient"  # la pàgina s'ha baixat però no té text prou llarg (ho decideix l'extractor)
    NO_TRANSCRIPT = "sense_transcripcio"
    TOO_BUSY = "massa_peticions"  # espera de cortesia o temps total superats: es proposa tornar-ho a provar


@dataclass
class FetchResult:
    outcome: AccessOutcome
    url: str
    message: str
    status_code: int | None = None
    html: str | None = None

    @property
    def ok(self) -> bool:
        return self.outcome == AccessOutcome.OK and self.html is not None


class FetchRefused(Exception):
    """La URL no passa les comprovacions de seguretat (el missatge és per a la persona)."""


class _TooBusy(Exception):
    """Espera de cortesia o temps total superats (intern a `PageFetcher`)."""


# --- Comprovació de la URL ---------------------------------------------------------------------


def default_resolver(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError, OSError) as exc:
        raise FetchRefused(f"No s'ha pogut resoldre el domini «{host}».") from exc
    return sorted({info[4][0] for info in infos})


def is_public_address(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr.split("%", 1)[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def check_url(url: str, resolver: Resolver = default_resolver) -> SplitResult:
    """Valida la URL i el que resol. Retorna la URL desglossada o llança `FetchRefused`."""
    url = (url or "").strip()
    if not url or len(url) > MAX_URL_CHARS or any(c in url for c in "\r\n\t "):
        raise FetchRefused("La URL no és vàlida.")
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"}:
        raise FetchRefused("Només s'accepten adreces http o https.")
    if parts.username or parts.password:
        raise FetchRefused("La URL no pot portar usuari ni contrasenya.")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise FetchRefused("La URL no té domini.")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as exc:
        raise FetchRefused("El port de la URL no és vàlid.") from exc
    if port not in ALLOWED_PORTS:
        raise FetchRefused("Només s'accepten els ports 80 i 443.")
    literal = _is_ip_literal(host)
    if host == "localhost" or host.endswith(_LOCAL_SUFFIXES) or (not literal and "." not in host):
        raise FetchRefused("Només s'accepten dominis públics (no locals ni de xarxa interna).")
    addrs = [host] if literal else resolver(host, port)
    if not addrs or not all(is_public_address(a) for a in addrs):
        raise FetchRefused("El domini no resol a una adreça pública d'Internet.")
    return parts


def _bare_host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().rstrip(".")


# --- Connexió fixada a una IP validada (ADR 0011) ------------------------------------------------


class PinnedNetworkBackend(httpcore.NetworkBackend):
    """Resol el nom UNA vegada, comprova que totes les adreces són públiques i es connecta a una d'aquestes IP.

    `httpcore` demana `connect_tcp(host, …)` amb el nom original; el TLS (SNI i certificat) i la capçalera `Host` continuen sent els
    del nom, però el socket va a l'adreça validada. Així no hi ha finestra entre «comprovar» i «connectar» (DNS rebinding) i, com que
    és la capa de xarxa, també filtra les redireccions i qualsevol connexió que `check_url` no hagués vist.
    """

    def __init__(self, resolver: Resolver = default_resolver, inner: httpcore.NetworkBackend | None = None) -> None:
        self._resolver = resolver
        self._inner = inner or httpcore.SyncBackend()

    def connect_tcp(  # noqa: ANN201
        self, host: str, port: int, timeout: float | None = None, local_address: str | None = None,
        socket_options: Iterable | None = None,
    ):
        try:
            addrs = [host] if _is_ip_literal(host) else self._resolver(host, port)
        except FetchRefused as exc:
            raise httpcore.ConnectError(str(exc)) from exc
        if not addrs or not all(is_public_address(a) for a in addrs):
            raise httpcore.ConnectError("El domini no resol a una adreça pública d'Internet.")
        last: Exception | None = None
        for addr in addrs:  # totes són públiques; es prova la següent si una no respon
            try:
                return self._inner.connect_tcp(
                    addr, port, timeout=timeout, local_address=local_address, socket_options=socket_options
                )
            except httpcore.ConnectError as exc:
                last = exc
        raise last or httpcore.ConnectError("No s'ha pogut connectar.")

    def connect_unix_socket(self, path, timeout=None, socket_options=None):  # noqa: ANN001, ANN201
        raise httpcore.ConnectError("Els sockets Unix no estan permesos.")

    def sleep(self, seconds: float) -> None:
        self._inner.sleep(seconds)


class PinnedTransport(httpx.HTTPTransport):
    """`HTTPTransport` amb el pool de `httpcore` connectat via `PinnedNetworkBackend` (httpx i httpcore estan fixats a requirements)."""

    def __init__(self, resolver: Resolver = default_resolver, backend: httpcore.NetworkBackend | None = None) -> None:
        super().__init__(trust_env=False, http2=False)
        self._pool.close()
        self._pool = httpcore.ConnectionPool(
            ssl_context=httpx.create_ssl_context(trust_env=False),
            max_connections=4, max_keepalive_connections=0,  # una connexió per petició: cap IP validada es reutilitza
            http1=True, http2=False,
            network_backend=backend or PinnedNetworkBackend(resolver),
        )


# --- Descarregador real ------------------------------------------------------------------------


class PageFetcher:
    def __init__(
        self,
        settings: Settings,
        client: httpx.Client | None = None,
        resolver: Resolver = default_resolver,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
    ):
        self._s = settings
        self._client = client
        self._resolver = resolver
        self._sleep = sleep
        self._clock = clock
        self._dir: Path = settings.cache_dir / "validator"
        self._dir.mkdir(parents=True, exist_ok=True)
        self._last_file = self._dir / "last-request.json"
        self._agent = settings.validator_user_agent.split("/", 1)[0].lower()
        self._deadline: float | None = None

    def _expired(self) -> bool:
        return self._deadline is not None and self._clock() > self._deadline

    # estat persistent, tolerant a fitxers corruptes
    @staticmethod
    def _read_json(path: Path) -> dict:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _wait_turn(self, host: str, delay: float) -> None:
        last = self._read_json(self._last_file).get(host)
        if isinstance(last, int | float):
            wait = float(last) + delay - self._clock()
            if wait > self._s.courtesy_wait_cap_s:  # en remot no es bloqueja un fil durant minuts: es demana tornar-ho a provar
                raise _TooBusy
            if wait > 0:
                self._sleep(min(wait, 120.0))

    def _mark(self, host: str) -> None:
        data = self._read_json(self._last_file)
        data[host] = self._clock()
        try:
            self._last_file.write_text(json.dumps(data), encoding="utf-8")
        except OSError:  # un cau no escrivible no ha de trencar la validació
            log.warning("No s'ha pogut desar l'últim instant de petició de %s", host)

    def _http(self) -> httpx.Client:
        return self._client or httpx.Client(
            timeout=self._s.http_timeout_s, follow_redirects=False, trust_env=False,
            headers={"User-Agent": self._s.validator_user_agent},
            transport=PinnedTransport(self._resolver),  # IP fixada + filtre de sortida (ADR 0011)
        )

    def _get(self, client: httpx.Client, url: str, delay: float, accept: str, *, cap: int = 200_000):
        """Una sola petició (amb espera prèvia). Retorna (resposta, cos en bytes | None si supera `cap`)."""
        host = _bare_host(url)
        if self._expired():
            raise _TooBusy
        self._wait_turn(host, delay)
        try:
            headers = {"Accept": accept, "Accept-Encoding": "identity", "User-Agent": self._s.validator_user_agent}  # sempre l'UA honest, sigui quin sigui el client
            with client.stream("GET", url, headers=headers, follow_redirects=False) as resp:
                self._mark(host)
                declared = resp.headers.get("content-length", "")
                if declared.isdigit() and int(declared) > cap:
                    return resp, None
                buf = bytearray()
                for chunk in resp.iter_bytes():
                    buf.extend(chunk)
                    if len(buf) > cap:
                        return resp, None
                    if self._expired():  # «slowloris»: una resposta que goteja no pot ocupar el fil indefinidament
                        raise _TooBusy
                return resp, bytes(buf)
        except httpx.HTTPError as exc:
            self._mark(host)
            log.warning("Validador: error de xarxa a %s: %s", host, type(exc).__name__)
            raise

    def _robots(self, client: httpx.Client, origin: str, delay: float) -> RobotsRules:
        cache = self._dir / ("robots-" + re.sub(r"[^A-Za-z0-9.-]", "_", urlsplit(origin).netloc) + ".json")
        blob = self._read_json(cache)
        if {"at", "status", "text"} <= blob.keys():
            ttl = ROBOTS_TTL_S if blob["status"] in (200, 404, 410) else ROBOTS_ERROR_TTL_S
            if self._clock() - float(blob["at"]) < ttl:
                return from_status(int(blob["status"]), str(blob["text"]), self._agent)
        try:
            resp, body = self._get(client, f"{origin}/robots.txt", delay, "text/plain")
        except httpx.HTTPError:
            return deny_all()
        text = body.decode("utf-8", errors="replace") if body is not None else ""
        status = resp.status_code if body is not None else 599  # robots.txt desmesurat: es tracta com un error
        try:
            cache.write_text(json.dumps({"at": self._clock(), "status": status, "text": text}), encoding="utf-8")
        except OSError:
            pass
        return from_status(status, text, self._agent)

    # --- API pública ---------------------------------------------------------------------------

    def fetch(self, url: str) -> FetchResult:
        try:
            parts = check_url(url, self._resolver)
        except FetchRefused as exc:
            return FetchResult(AccessOutcome.URL_NOT_ALLOWED, url, str(exc))
        client = self._http()
        self._deadline = self._clock() + self._s.validator_fetch_deadline_s if self._s.is_remote else None
        try:
            return self._fetch(client, parts.geturl())
        except _TooBusy:
            return FetchResult(
                AccessOutcome.TOO_BUSY, url,
                "El servidor té massa peticions a aquest mitjà o la pàgina triga massa. Torna-ho a provar d'aquí a una estona o enganxa el text.",
            )
        finally:
            if self._client is None:
                client.close()

    def _fetch(self, client: httpx.Client, url: str) -> FetchResult:
        origin_host = _bare_host(url)
        base_delay = self._s.validator_min_delay_s
        first = urlsplit(url)
        robots = self._robots(client, f"{first.scheme}://{first.netloc}", base_delay)
        delay = max(robots.crawl_delay or 0.0, base_delay)
        for _ in range(MAX_REDIRECTS + 1):
            parts = urlsplit(url)
            path = parts.path or "/"
            if parts.query:
                path += f"?{parts.query}"
            if not robots.allowed(path):
                return FetchResult(
                    AccessOutcome.BLOCKED_ROBOTS, url,
                    "El robots.txt del mitjà no permet que una eina automàtica llegeixi aquesta pàgina. "
                    "Pots enganxar el titular i el text perquè s'analitzi igualment.",
                )
            try:
                resp, body = self._get(
                    client, url, delay, "text/html,application/xhtml+xml", cap=self._s.validator_max_page_bytes
                )
            except httpx.HTTPError:
                return FetchResult(AccessOutcome.NETWORK_ERROR, url, "No s'ha pogut connectar amb el web del mitjà.")
            if resp.status_code in {301, 302, 303, 307, 308} and resp.headers.get("location"):
                nxt = urljoin(url, resp.headers["location"])
                try:
                    check_url(nxt, self._resolver)
                except FetchRefused:
                    return FetchResult(AccessOutcome.URL_NOT_ALLOWED, url, "La redirecció porta a una adreça no permesa.")
                if _bare_host(nxt) != origin_host:
                    return FetchResult(
                        AccessOutcome.URL_NOT_ALLOWED, url,
                        f"La pàgina redirigeix a un altre domini ({_bare_host(nxt)}); no se segueix. Prova amb l'adreça final.",
                    )
                url = nxt
                continue
            return classify_response(url, resp.status_code, resp.headers.get("content-type", ""), body)
        return FetchResult(AccessOutcome.HTTP_ERROR, url, "Massa redireccions.")


def classify_response(url: str, status: int, content_type: str, body: bytes | None) -> FetchResult:
    """Tradueix la resposta HTTP a un resultat tipat amb un missatge clar per a la persona."""
    if status == 402:
        return FetchResult(
            AccessOutcome.PAYWALL, url,
            "El mitjà demana subscripció (402). No se salta cap mur de pagament; pots enganxar el text al qual tinguis accés.",
            status_code=status,
        )
    if status in BLOCKING_STATUSES:
        return FetchResult(
            AccessOutcome.BLOCKED, url,
            f"El web del mitjà ha rebutjat la petició automàtica (HTTP {status}): pot ser un tallafoc, un mur de pagament o "
            "un límit de peticions. No se suplanta cap navegador ni es reintenta. Enganxa el titular i el text.",
            status_code=status,
        )
    if status in {404, 410}:
        return FetchResult(AccessOutcome.NOT_FOUND, url, "La pàgina no existeix (404/410).", status_code=status)
    if status != 200:
        return FetchResult(AccessOutcome.HTTP_ERROR, url, f"El web ha respost HTTP {status}.", status_code=status)
    ctype = content_type.split(";", 1)[0].strip().lower()
    if ctype and ctype not in HTML_TYPES:
        return FetchResult(AccessOutcome.NOT_HTML, url, f"La URL no és una pàgina web HTML ({ctype}).", status_code=status)
    if body is None:
        return FetchResult(AccessOutcome.TOO_LARGE, url, "La pàgina és massa gran per analitzar-la.", status_code=status)
    return FetchResult(AccessOutcome.OK, url, "", status_code=status, html=_decode(body, content_type))


def _decode(body: bytes, content_type: str) -> str:
    m = re.search(r"charset=([\w-]+)", content_type, re.IGNORECASE)
    for enc in ([m.group(1)] if m else []) + ["utf-8"]:
        try:
            return body.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", errors="replace")


# --- Mode demo: només fixtures locals, sense xarxa ----------------------------------------------


class FixtureFetcher:
    """`data/fixtures/validator/index.json` -> pàgines HTML de demostració. Qualsevol altra URL: «sense xarxa» (mode demo)."""

    def __init__(self, settings: Settings):
        self._dir = settings.fixtures_dir / "validator"
        try:
            self._index = json.loads((self._dir / "index.json").read_text(encoding="utf-8")).get("articles", {})
        except (OSError, ValueError):
            self._index = {}

    def fetch(self, url: str) -> FetchResult:
        url = (url or "").strip()
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
            return FetchResult(AccessOutcome.URL_NOT_ALLOWED, url, "La URL no és vàlida.")
        entry = self._index.get(url.rstrip("/"))
        if entry is None:
            return FetchResult(
                AccessOutcome.DEMO_OFFLINE, url,
                "Mode demo: no es fan peticions a Internet. Enganxa el text de la notícia o usa una de les URL d'exemple.",
            )
        status = int(entry.get("status", 200))
        if status != 200 or not entry.get("file"):
            return classify_response(url, status, "text/html", b"")
        html = (self._dir / entry["file"]).read_text(encoding="utf-8")
        return FetchResult(AccessOutcome.OK, url, "", status_code=200, html=html)


def get_fetcher(settings: Settings) -> PageFetcher | FixtureFetcher:
    return FixtureFetcher(settings) if settings.is_demo else PageFetcher(settings)
