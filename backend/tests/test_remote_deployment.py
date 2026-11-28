"""Desplegament remot (ADR 0011): configuració, guardes, límits, claus d'accés, buidat del cos, connexió fixada (SSRF) i mode local intacte."""

import httpcore
import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlmodel import Session, select

from dada.core import config as config_mod
from dada.core import db as db_mod
from dada.core.access import sign
from dada.core.config import Settings
from dada.core.ratelimit import RateLimiter, fetch_gate, limiter
from dada.domain.models import AIDecisionLog, Claim, TextSegment
from dada.modules.validator.safe_fetch import (
    AccessOutcome,
    FetchRefused,
    PageFetcher,
    PinnedNetworkBackend,
    PinnedTransport,
)

ORIGIN = "https://dada-opal.vercel.app"
HOST = "api.example.org"
TOKEN = "t" * 32
SECRET = "s" * 32
ADMIN = {"Authorization": f"Bearer {TOKEN}"}
TEXT = "Segons l'INE, l'atur a Espanya és del 10,9% el tercer trimestre del 2026. Crec que el Govern ho fa fatal."
BODY = "Marta Vidal ha afirmat que la reforma ha fracassat. Segons l'INE, l'atur a Espanya és del 10,9% el tercer trimestre del 2026."


def _remote_env(monkeypatch, tmp_path, **extra):
    env = {
        "DADA_DEPLOYMENT": "remote", "DADA_MODE": "demo", "DATABASE_URL": f"sqlite:///{(tmp_path / 'r.db').as_posix()}",
        "CACHE_DIR": str(tmp_path / "cache"), "ADMIN_TOKEN": TOKEN, "APP_SECRET": SECRET, "ALLOWED_HOSTS": HOST,
        "CORS_ORIGINS": ORIGIN, **extra,
    }
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    config_mod.get_settings.cache_clear()
    db_mod.reset_engine_cache()
    limiter.reset()


@pytest.fixture
def remote(tmp_path, monkeypatch):
    _remote_env(monkeypatch, tmp_path)
    from dada.main import create_app

    with TestClient(create_app(), base_url=f"https://{HOST}") as c:
        yield c
    db_mod.get_engine().dispose()
    config_mod.get_settings.cache_clear()
    db_mod.reset_engine_cache()


def _client_headers(kind: str = "validator", **extra) -> dict:
    return {"Origin": ORIGIN, "X-DADA-Client": kind, **extra}


def _post_text(c, **headers):
    return c.post("/api/validator/text", json={"title": "x", "text": BODY}, headers=headers or _client_headers())


# ------------------------------------------------------------------------------------------------ configuració


def _settings(**kw) -> Settings:
    base = {"dada_deployment": "remote", "admin_token": TOKEN, "app_secret": SECRET, "allowed_hosts": [HOST], "cors_origins": [ORIGIN]}
    return Settings(_env_file=None, **{**base, **kw})


def test_cors_i_hosts_accepten_llista_separada_per_comes_i_treuen_la_barra_final(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://a.example/, https://b.example")
    monkeypatch.setenv("ALLOWED_HOSTS", "API.Example.org, other.example")
    s = Settings(_env_file=None)
    assert s.cors_origins == ["https://a.example", "https://b.example"]
    assert s.allowed_hosts == ["api.example.org", "other.example"]
    monkeypatch.setenv("CORS_ORIGINS", '["https://c.example"]')
    assert Settings(_env_file=None).cors_origins == ["https://c.example"]


def test_el_remot_exigeix_secrets_hosts_i_origens_https():
    for bad in (
        {"admin_token": None}, {"admin_token": "curt"}, {"app_secret": None}, {"allowed_hosts": []},
        {"cors_origins": []}, {"cors_origins": ["http://localhost:5180"]}, {"cors_origins": ["dada-opal.vercel.app"]},
    ):
        with pytest.raises(ValidationError):
            _settings(**bad)
    assert _settings().is_remote


def test_el_mode_local_no_exigeix_res_de_remot():
    s = Settings(_env_file=None)
    assert not s.is_remote and s.admin_token is None and s.url_fetch_mode == "on"


def test_mode_de_descarrega_d_url():
    assert _settings().url_fetch_mode == "on"  # demo: fixtures, sense xarxa
    assert _settings(dada_mode="live").url_fetch_mode == "off"  # per defecte, tancat en remot
    assert _settings(dada_mode="live", validator_url_fetch="token").url_fetch_mode == "token"
    assert Settings(_env_file=None, dada_mode="live").url_fetch_mode == "on"  # local
    with pytest.raises(ValidationError):  # mai oberta a tothom en remot amb xarxa real
        _settings(dada_mode="live", validator_url_fetch="on")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, validator_url_fetch="token")  # sense ADMIN_TOKEN


# ------------------------------------------------------------------------------------------------ amfitrió, CORS i documentació


def test_un_host_desconegut_es_rebutja_i_el_healthcheck_de_railway_passa(remote):
    assert remote.get("/api/health", headers={"Host": "evil.example"}).status_code == 400
    assert remote.get("/api/health", headers={"Host": "healthcheck.railway.app"}).status_code == 200
    assert remote.get("/api/health").status_code == 200


def test_documentacio_tancada_en_remot(remote):
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert remote.get(path).status_code == 404


def test_cors_nomes_per_a_l_origen_del_frontend(remote):
    pre = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-dada-client,authorization,content-type"}
    ok = remote.options("/api/validator/text", headers={"Origin": ORIGIN, **pre})
    assert ok.status_code == 200 and ok.headers["access-control-allow-origin"] == ORIGIN
    assert "authorization" in ok.headers["access-control-allow-headers"].lower()
    bad = remote.options("/api/validator/text", headers={"Origin": "https://evil.example", **pre})
    assert "access-control-allow-origin" not in bad.headers
    nope = remote.options("/api/validator/text", headers={"Origin": ORIGIN, "Access-Control-Request-Method": "DELETE"})
    assert nope.status_code == 400  # només GET, POST, PATCH


# ------------------------------------------------------------------------------------------------ guarda dels POST


def test_post_remot_exigeix_origen_capcalera_i_valor_correcte(remote):
    body = {"title": "x", "text": BODY}
    assert remote.post("/api/validator/text", json=body, headers={"X-DADA-Client": "validator"}).status_code == 403  # sense Origin
    assert _post_text(remote).status_code == 200
    assert remote.post("/api/validator/text", json=body, headers={"Origin": "https://evil.example", "X-DADA-Client": "validator"}).status_code == 403
    assert remote.post("/api/validator/text", json=body, headers={"Origin": ORIGIN}).status_code == 403
    assert remote.post("/api/validator/text", json=body, headers={"Origin": ORIGIN, "X-DADA-Client": "capture"}).status_code == 403


def test_limit_de_ritme_per_ip(tmp_path, monkeypatch):
    _remote_env(monkeypatch, tmp_path, RATE_LIMIT_PER_MINUTE="3")
    from dada.main import create_app

    with TestClient(create_app(), base_url=f"https://{HOST}") as c:
        codes = [_post_text(c).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]
    db_mod.get_engine().dispose()


def test_limit_de_mida_de_la_peticio(tmp_path, monkeypatch):
    _remote_env(monkeypatch, tmp_path, MAX_BODY_BYTES="3000")
    from dada.main import create_app

    with TestClient(create_app(), base_url=f"https://{HOST}") as c:
        big = c.post("/api/validator/text", json={"title": "x", "text": "a " * 5000}, headers=_client_headers())
        assert big.status_code == 413
        chunked = c.post(
            "/api/validator/text", content=iter([b"x" * 2000, b"y" * 2000]),
            headers={**_client_headers(), "Content-Type": "application/json"},
        )
        assert chunked.status_code == 413  # sense Content-Length també
        assert _post_text(c).status_code == 200
    db_mod.get_engine().dispose()


# ------------------------------------------------------------------------------------------------ claus d'accés als informes


def test_els_informes_remots_nomes_s_obren_amb_la_clau(remote):
    rep = _post_text(remote).json()
    rid, key = rep["run_id"], rep["access_key"]
    assert key == sign("run", rid) and len(key) == 24
    assert remote.get(f"/api/validator/runs/{rid}").status_code == 404  # id seqüencial sense clau
    assert remote.get(f"/api/validator/runs/{rid}?k=" + "0" * 24).status_code == 404
    assert remote.get(f"/api/validator/runs/{rid}?k={sign('run', rid + 1)}").status_code == 404  # la clau d'un altre informe no val
    ok = remote.get(f"/api/validator/runs/{rid}?k={key}")
    assert ok.status_code == 200 and ok.json()["run_id"] == rid and ok.json()["access_key"] == key
    assert remote.get(f"/api/validator/runs/{rid}/export?format=csv").status_code == 404
    assert remote.get(f"/api/validator/runs/{rid}/export?format=csv&k={key}").status_code == 200
    assert remote.get(f"/api/validator/runs/{rid}", headers=ADMIN).status_code == 200  # l'administrador no necessita la clau
    assert remote.get(f"/api/validator/runs/{rid}", headers={"Authorization": "Bearer mal"}).status_code == 404


# ------------------------------------------------------------------------------------------------ descàrrega d'URL


def test_en_demo_remot_les_url_d_exemple_funcionen_sense_token(remote):
    r = remote.post("/api/validator/url", json={"url": "https://demo.dada.local/economia/atur-baixa"}, headers=_client_headers())
    assert r.status_code == 200 and r.json()["access"] == "ok" and r.json()["access_key"]
    caps = remote.get("/api/system/capabilities").json()
    assert caps.pop("transcription")["file"] is True  # demo: transcripció simulada (sense cap petició de sortida)
    assert caps == {"deployment": "remote", "mode": "demo", "url_fetch": "on", "admin_configured": True, "admin": False}
    assert remote.get("/api/system/capabilities", headers=ADMIN).json()["admin"] is True


def test_en_live_remot_la_descarrega_d_url_esta_tancada_per_defecte(tmp_path, monkeypatch):
    _remote_env(monkeypatch, tmp_path, DADA_MODE="live")
    from dada.main import create_app

    with TestClient(create_app(), base_url=f"https://{HOST}") as c:
        r = c.post("/api/validator/url", json={"url": "https://exemple.cat/a"}, headers=_client_headers())
        assert r.status_code == 403 and "enganxa el text" in r.json()["detail"].lower()
        assert c.get("/api/system/capabilities").json()["url_fetch"] == "off"
        assert _post_text(c).status_code == 200  # text i transcripció no depenen de la xarxa
    db_mod.get_engine().dispose()


def test_amb_url_fetch_token_cal_el_token_i_les_ip_privades_es_rebutgen_sense_xarxa(tmp_path, monkeypatch):
    _remote_env(monkeypatch, tmp_path, DADA_MODE="live", VALIDATOR_URL_FETCH="token")
    from dada.main import create_app

    with TestClient(create_app(), base_url=f"https://{HOST}") as c:
        body = {"url": "http://169.254.169.254/latest/meta-data/"}
        assert c.post("/api/validator/url", json=body, headers=_client_headers()).status_code == 401
        assert c.post("/api/validator/url", json=body, headers=_client_headers(Authorization="Bearer " + "x" * 32)).status_code == 401
        ok = c.post("/api/validator/url", json=body, headers=_client_headers(**ADMIN))
        assert ok.status_code == 200 and ok.json()["access"] == AccessOutcome.URL_NOT_ALLOWED.value  # cap petició de xarxa
        # un vídeo no fa xarxa (la transcripció la dona la persona): no cal token
        vid = c.post("/api/validator/url", json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}, headers=_client_headers())
        assert vid.status_code == 200 and vid.json()["access"] == AccessOutcome.NO_TRANSCRIPT.value
    db_mod.get_engine().dispose()


def test_concurrencia_de_descarregues():
    with fetch_gate.slot(1):
        with pytest.raises(Exception) as exc:  # noqa: PT011
            with fetch_gate.slot(1):
                pass
        assert getattr(exc.value, "status_code", None) == 503
    with fetch_gate.slot(1):  # alliberat en sortir
        pass


# ------------------------------------------------------------------------------------------------ administració


ADMIN_CALLS = [
    ("post", "/api/compliance/retention/run?dry_run=true"),
    ("get", "/api/compliance/ai-decisions?format=json&limit=5"),
    ("post", "/api/press/ingest"),
    ("post", "/api/press/process"),
    ("post", "/api/trackrecord/detect"),
    ("patch", "/api/contradictions/1"),
    ("post", "/api/segments"),
    ("get", "/api/factcheck/claims"),
]


@pytest.mark.parametrize(("method", "path"), ADMIN_CALLS)
def test_els_endpoints_d_administracio_demanen_el_token_en_remot(remote, method, path):
    kw = {"json": {"status": "revisat"}} if method == "patch" else {}
    base = {"Origin": ORIGIN, "X-DADA-Client": "capture"}
    assert getattr(remote, method)(path, headers=base, **kw).status_code == 401, path
    assert getattr(remote, method)(path, headers={**base, "Authorization": "Bearer nope"}, **kw).status_code == 401, path


def test_amb_el_token_l_administracio_funciona_i_hi_ha_limit_d_intents(remote):
    assert remote.post("/api/compliance/retention/run?dry_run=true", headers=ADMIN).status_code == 200
    assert remote.get("/api/compliance/ai-decisions?format=csv&limit=5", headers=ADMIN).status_code == 200
    assert remote.get("/api/factcheck/claims", headers=ADMIN).status_code == 200
    codes = [remote.post("/api/press/process", headers={"Authorization": "Bearer mal"}).status_code for _ in range(10)]
    assert codes[:8] == [401] * 8 and codes[8:] == [429, 429]
    assert remote.post("/api/press/process", headers=ADMIN).status_code == 429  # bloquejat també amb el token bo fins que passi el minut


def test_la_captura_en_remot_demana_guarda_de_client_i_token(remote):
    payload = {"title": "Titular de prova", "url": "https://elpais.com/espana/2026-11-27/prova.html"}
    assert remote.post("/api/segments", json=payload, headers={"Origin": ORIGIN, "X-DADA-Client": "capture"}).status_code == 401
    assert remote.post("/api/segments", json=payload, headers={"X-DADA-Client": "capture", **ADMIN}).status_code == 403  # sense Origin
    assert remote.post("/api/segments", json=payload, headers={"Origin": ORIGIN, "X-DADA-Client": "capture", **ADMIN}).status_code == 200


def test_local_no_exigeix_token_si_no_n_hi_ha_de_configurat(client):
    assert client.post("/api/compliance/retention/run?dry_run=true").status_code == 200
    assert client.get("/api/compliance/ai-decisions?limit=1").status_code == 200
    caps = client.get("/api/system/capabilities").json()
    assert caps["deployment"] == "local" and caps["url_fetch"] == "on" and caps["admin_configured"] is False
    assert client.get("/openapi.json").status_code == 200


def test_local_amb_token_configurat_tambe_el_demana(settings_env, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    config_mod.get_settings.cache_clear()
    limiter.reset()
    from dada.main import create_app

    with TestClient(create_app()) as c:
        assert c.post("/api/compliance/retention/run").status_code == 401
        assert c.post("/api/compliance/retention/run", headers=ADMIN).status_code == 200


# ------------------------------------------------------------------------------------------------ verificador en remot: no es conserva el text


def test_el_verificador_remot_no_conserva_el_cos_ni_els_registres_d_ia(remote):
    r = remote.post("/api/factcheck/verify", json={"text": TEXT}, headers=_client_headers("factcheck"))
    assert r.status_code == 200
    claims = r.json()["claims"]
    kept = [c for c in claims if c["verdict"]]
    assert kept and any(c["kind"] == "opinion" for c in claims)  # la resposta que veu la persona és completa
    assert all(c["access_key"] == sign("claim", c["claim_id"]) for c in kept)
    assert all(c["access_key"] is None for c in claims if not c["verdict"])
    with Session(db_mod.get_engine()) as s:
        stored = {c.id for c in s.exec(select(Claim)).all()}
        assert {c["claim_id"] for c in kept} <= stored
        assert not {c["claim_id"] for c in claims if not c["verdict"]} & stored
        segs = s.exec(select(TextSegment).where(TextSegment.source_type == "pasted_text")).all()
        assert segs and all(seg.text == "" for seg in segs)
        logs = s.exec(select(AIDecisionLog).where(AIDecisionLog.task.in_(["classify_claims", "extract_slots"]))).all()
        assert logs and all(row.input_text.startswith("[redactat") for row in logs)
        assert "Govern ho fa fatal" not in "".join(row.input_text for row in s.exec(select(AIDecisionLog)).all())


def test_el_detall_d_una_afirmacio_remota_demana_la_clau(remote):
    r = remote.post("/api/factcheck/verify", json={"text": TEXT}, headers=_client_headers("factcheck")).json()
    claim = next(c for c in r["claims"] if c["verdict"])
    cid, key = claim["claim_id"], claim["access_key"]
    assert remote.get(f"/api/factcheck/claims/{cid}").status_code == 404
    assert remote.get(f"/api/factcheck/claims/{cid}?k={key}").status_code == 200
    assert remote.get("/api/factcheck/claims").status_code == 401  # l'historial és d'administració


def test_el_verificador_remot_demana_guarda_de_client(remote):
    assert remote.post("/api/factcheck/verify", json={"text": TEXT}).status_code == 403
    assert remote.post("/api/factcheck/verify", json={"text": TEXT}, headers={"Origin": ORIGIN}).status_code == 403


def test_el_verificador_local_continua_sense_guarda(client):
    assert client.post("/api/factcheck/verify", json={"text": TEXT}).status_code == 200
    assert client.get("/api/factcheck/claims").status_code == 200


# ------------------------------------------------------------------------------------------------ limitador


def test_el_topall_global_atura_la_rotacio_d_ip_falsificades(tmp_path, monkeypatch):
    from fastapi import HTTPException, Request

    from dada.core.ratelimit import rate_limited

    _remote_env(monkeypatch, tmp_path, RATE_LIMIT_PER_MINUTE="1")
    dep = rate_limited("prova", "rate_limit_per_minute")

    def call(ip: str) -> int:
        req = Request({"type": "http", "client": (ip, 1), "headers": [], "method": "POST", "path": "/"})
        try:
            dep(req)
            return 200
        except HTTPException as exc:
            return exc.status_code

    assert [call(f"10.0.0.{i}") for i in range(8)] == [200] * 6 + [429, 429]  # 1 per IP, 6 en total
    assert call("10.0.0.0") == 429  # i la mateixa IP segueix limitada
    config_mod.get_settings.cache_clear()


def test_rate_limiter_finestra_lliscant_i_neteja():
    t = [0.0]
    rl = RateLimiter(clock=lambda: t[0])
    assert [rl.allow("a", 2) for _ in range(3)] == [True, True, False]
    assert rl.allow("b", 2)  # una altra IP no es veu afectada
    t[0] = 61.0
    assert rl.allow("a", 2)
    assert rl.count("a") == 1 and rl.count("zzz") == 0


# ------------------------------------------------------------------------------------------------ connexió fixada (SSRF / DNS rebinding)


class _FakeStream(httpcore.NetworkStream):
    def __init__(self, payload: bytes) -> None:
        self._data = payload

    def read(self, max_bytes, timeout=None):  # noqa: ANN001, ANN201
        data, self._data = self._data[:max_bytes], self._data[max_bytes:]
        return data

    def write(self, buffer, timeout=None):  # noqa: ANN001
        pass

    def close(self) -> None:
        pass


class _FakeBackend(httpcore.NetworkBackend):
    def __init__(self) -> None:
        self.connected: list[tuple[str, int]] = []

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):  # noqa: ANN001, ANN201
        self.connected.append((host, port))
        return _FakeStream(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")

    def connect_unix_socket(self, path, timeout=None, socket_options=None):  # noqa: ANN001, ANN201
        raise AssertionError("no s'hauria de cridar")


def test_la_connexio_es_fa_a_la_ip_validada_i_no_al_nom():
    inner = _FakeBackend()
    backend = PinnedNetworkBackend(lambda h, p: ["93.184.216.34"], inner=inner)
    client = httpx.Client(transport=PinnedTransport(backend=backend))
    assert client.get("http://exemple.cat/pagina").text == "ok"
    assert inner.connected == [("93.184.216.34", 80)]  # el socket va a la IP validada; la capçalera Host continua sent el nom


@pytest.mark.parametrize("answer", [["127.0.0.1"], ["10.0.0.5"], ["169.254.169.254"], ["fd12::1"], ["93.184.216.34", "10.0.0.5"], []])
def test_dns_rebinding_i_adreces_privades_es_tallen_a_la_capa_de_xarxa(answer):
    inner = _FakeBackend()
    # Simula que `check_url` ha vist una IP pública però, en connectar, el DNS ja contesta una adreça interna.
    backend = PinnedNetworkBackend(lambda h, p: answer, inner=inner)
    client = httpx.Client(transport=PinnedTransport(backend=backend))
    with pytest.raises(httpx.ConnectError):
        client.get("http://rebind.exemple.cat/")
    assert inner.connected == []


def test_ip_literals_privades_i_sockets_unix_es_rebutgen():
    inner = _FakeBackend()
    backend = PinnedNetworkBackend(lambda h, p: ["93.184.216.34"], inner=inner)
    with pytest.raises(httpcore.ConnectError):
        backend.connect_tcp("169.254.169.254", 80)
    with pytest.raises(httpcore.ConnectError):
        backend.connect_unix_socket("/var/run/docker.sock")

    def refuses(_h, _p):
        raise FetchRefused("no resol")

    with pytest.raises(httpcore.ConnectError):
        PinnedNetworkBackend(refuses, inner=inner).connect_tcp("x.cat", 80)
    assert inner.connected == []


# ------------------------------------------------------------------------------------------------ termini i espera de cortesia en remot


def test_l_espera_de_cortesia_massa_llarga_no_bloqueja_el_servidor(tmp_path):
    s = _settings(cache_dir=tmp_path / "cache", validator_min_delay_s=60.0)
    now = 1_000_000.0
    sleeps: list[float] = []
    fetcher = PageFetcher(
        s, client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="User-agent: *\nAllow: /"))),
        resolver=lambda h, p: ["93.184.216.34"], sleep=sleeps.append, clock=lambda: now,
    )
    (tmp_path / "cache" / "validator" / "last-request.json").write_text('{"exemple.cat": %s}' % (now - 1), encoding="utf-8")
    res = fetcher.fetch("https://exemple.cat/article")
    assert res.outcome == AccessOutcome.TOO_BUSY and "torna-ho a provar" in res.message.lower()
    assert sleeps == []  # no s'ha dormit 60 s


def test_el_temps_total_de_la_descarrega_s_acaba(tmp_path):
    s = _settings(cache_dir=tmp_path / "cache", validator_min_delay_s=0.0, validator_fetch_deadline_s=10.0)
    ticks = iter(range(0, 1000, 20))  # cada lectura del rellotge avança 20 s: el termini de 10 s ja ha passat

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /")
        return httpx.Response(200, text="<html></html>")

    fetcher = PageFetcher(
        s, client=httpx.Client(transport=httpx.MockTransport(handler)), resolver=lambda h, p: ["93.184.216.34"],
        sleep=lambda _s: None, clock=lambda: float(next(ticks)),
    )
    assert fetcher.fetch("https://exemple.cat/article").outcome == AccessOutcome.TOO_BUSY
