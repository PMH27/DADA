"""Models de domini compartits per les 3 fases (taules SQLModel)."""

from datetime import UTC, date, datetime

from sqlalchemy import JSON, Column, Text, UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)


# --- Premsa -----------------------------------------------------------------------------------


class Outlet(SQLModel, table=True):
    """Mitjà de comunicació. L'origen de veritat és `config/outlets/*.yaml`."""

    id: int | None = Field(default=None, primary_key=True)
    slug: str = Field(index=True, unique=True)
    name: str
    country: str = "ES"
    language: str = "ca"
    homepage: str | None = None
    feeds: list = Field(default_factory=list, sa_column=Column(JSON))
    spectrum: dict = Field(default_factory=dict, sa_column=Column(JSON))
    ownership: dict = Field(default_factory=dict, sa_column=Column(JSON))
    status: str = "provisional"  # provisional | revisat
    reviewed_at: date | None = None
    reviewer: str | None = None
    active: bool = True
    content_hash: str = ""
    updated_at: datetime = Field(default_factory=utcnow)


class OutletClassificationHistory(SQLModel, table=True):
    """Historial auditable de canvis en la classificació d'un mitjà (AI Act: traçabilitat)."""

    id: int | None = Field(default=None, primary_key=True)
    outlet_id: int = Field(foreign_key="outlet.id", index=True)
    changed_at: datetime = Field(default_factory=utcnow)
    content_hash: str
    spectrum: dict = Field(default_factory=dict, sa_column=Column(JSON))
    ownership: dict = Field(default_factory=dict, sa_column=Column(JSON))
    status: str = "provisional"
    reviewer: str | None = None
    note: str | None = None


class Cluster(SQLModel, table=True):
    """Agrupació temàtica d'articles (es calcula al Bloc 2)."""

    id: int | None = Field(default=None, primary_key=True)
    label: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Article(SQLModel, table=True):
    """Només metadades públiques: titular, entradeta, URL, data i mitjà. Mai el cos sencer."""

    __table_args__ = (UniqueConstraint("outlet_id", "title_hash", name="uq_article_outlet_title"),)

    id: int | None = Field(default=None, primary_key=True)
    outlet_id: int = Field(foreign_key="outlet.id", index=True)
    url: str = Field(index=True, unique=True)  # URL canònica
    title: str
    summary: str = ""
    language: str | None = None
    published_at: datetime = Field(index=True)
    fetched_at: datetime = Field(default_factory=utcnow)
    title_hash: str = Field(index=True)
    cluster_id: int | None = Field(default=None, foreign_key="cluster.id", index=True)
    is_synthetic: bool = False  # titulars de demostració


class SourceHealth(SQLModel, table=True):
    """Estat de la ingesta de cada mitjà (live): quan ha anat bé i quan ha fallat. Només codis d'error, mai text de tercers."""

    outlet_id: int = Field(foreign_key="outlet.id", primary_key=True)
    last_attempt_at: datetime | None = None
    last_success_at: datetime | None = None
    last_error: str | None = None  # p. ex. «HTTP 403», «ConnectTimeout», «feed sense entrades»
    consecutive_failures: int = 0
    last_items: int = 0  # entrades llegides a l'última passada correcta


class ArticleFraming(SQLModel, table=True):
    """Resultat del termòmetre de framing d'un titular (determinista; desglossament complet)."""

    article_id: int = Field(foreign_key="article.id", primary_key=True)
    score: float
    label: str
    clickbait: float = 0.0
    evaluative: float = 0.0
    emotional: float = 0.0
    evaluative_ratio: float = 0.0
    matched: dict = Field(default_factory=dict, sa_column=Column(JSON))  # termes que han puntuat
    quoted_actors: list = Field(default_factory=list, sa_column=Column(JSON))
    quote_count: int = 0
    provider: str = "rules"
    computed_at: datetime = Field(default_factory=utcnow)


class ArticleAngle(SQLModel, table=True):
    """Angle i posició als eixos d'un titular per al Cercador (ADR 0018). Primer per regles (`engine = rules`, sense eixos);
    després, la IA en segon pla hi afegeix els eixos i la cita literal que els justifica. Aproximat: no és la línia del mitjà."""

    article_id: int = Field(foreign_key="article.id", primary_key=True)
    angles: list = Field(default_factory=list, sa_column=Column(JSON))  # 1–2 claus de config/angles.yaml, o ["indeterminat"]
    esquerra_dreta: int | None = None  # −3..+3
    nacional: int | None = None  # −3 (centralisme) .. +3 (sobiranisme)
    evidence: str = ""  # fragment LITERAL del titular o l'entradeta (≤ 160)
    engine: str = Field(default="rules", index=True)  # rules | groq | ollama | demo
    model: str | None = None
    prompt_version: str = "rules-v1"
    attempts: int = 0  # intents fallits de la IA (a la 3a ja no es torna a provar)
    computed_at: datetime = Field(default_factory=utcnow)


class SearchExpansion(SQLModel, table=True):
    """Termes relacionats que la IA proposa per a una consulta del Cercador (cau de 7 dies)."""

    query: str = Field(primary_key=True)  # consulta normalitzada
    terms: list = Field(default_factory=list, sa_column=Column(JSON))
    model: str = ""
    created_at: datetime = Field(default_factory=utcnow)


# --- Hemeroteca -------------------------------------------------------------------------------


class Actor(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    slug: str = Field(index=True, unique=True)
    name: str
    role: str | None = None
    party: str | None = None
    is_synthetic: bool = False


class Statement(SQLModel, table=True):
    """Declaració o votació d'un actor públic."""

    id: int | None = Field(default=None, primary_key=True)
    actor_id: int = Field(foreign_key="actor.id", index=True)
    kind: str = "statement"  # statement | vote
    text: str
    topic: str | None = Field(default=None, index=True)
    said_at: datetime
    source_url: str | None = None
    vote: str | None = None  # a_favor | en_contra | abstencio (només kind=vote)
    source: str | None = None  # fixture | manual | json_import
    is_synthetic: bool = False


class Contradiction(SQLModel, table=True):
    """POSSIBLE contradicció entre dues declaracions/votacions d'un actor. Sempre per a revisió humana."""

    __table_args__ = (UniqueConstraint("statement_a_id", "statement_b_id", name="uq_contradiction_pair"),)

    id: int | None = Field(default=None, primary_key=True)
    actor_id: int = Field(foreign_key="actor.id", index=True)
    statement_a_id: int = Field(foreign_key="statement.id")  # la més antiga
    statement_b_id: int = Field(foreign_key="statement.id")  # la més recent
    topic_overlap: float = 0.0
    confidence: float = 0.0
    engine: str = "rules"
    status: str = "pendent_revisio"  # pendent_revisio | confirmada | descartada
    reviewer: str | None = None
    reviewed_at: datetime | None = None
    note: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


# --- Nucli compartit F1/F2/F3 -----------------------------------------------------------------


class TextSegment(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    source_type: str  # SegmentSource
    source_ref: str | None = None  # URL, id d'article, id de sessió...
    text: str
    language: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class Claim(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    segment_id: int = Field(foreign_key="textsegment.id", index=True)
    text: str
    check_worthy: bool = False
    kind: str = "unknown"  # factual | opinion | unknown
    slots: dict = Field(default_factory=dict, sa_column=Column(JSON))  # mètrica, territori, període...
    created_at: datetime = Field(default_factory=utcnow)


class Evidence(SQLModel, table=True):
    """Dada oficial consultada a un connector (sempre amb font i data de consulta)."""

    id: int | None = Field(default=None, primary_key=True)
    claim_id: int = Field(foreign_key="claim.id", index=True)
    source: str  # ine | idescat | eurostat | boe | bde | dogc
    series_id: str
    value: float | None = None
    unit: str | None = None
    period: str | None = None
    url: str
    queried_at: datetime = Field(default_factory=utcnow)
    simulated: bool = False


class Verdict(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    claim_id: int = Field(foreign_key="claim.id", index=True)
    label: str  # VerdictLabel
    confidence: float = 0.0
    rationale: str = ""
    evidence_id: int | None = Field(default=None, foreign_key="evidence.id")
    needs_review: bool = False
    details: dict = Field(default_factory=dict, sa_column=Column(JSON))  # comprovacions, font, regla aplicada
    created_at: datetime = Field(default_factory=utcnow)


# --- Compliment -------------------------------------------------------------------------------


class AIDecisionLog(SQLModel, table=True):
    """Registre de cada sortida d'IA (AI Act). Exportable a CSV/JSON."""

    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=utcnow, index=True)
    provider: str
    model: str | None = None
    task: str
    prompt_version: str | None = None
    input_text: str
    output: dict = Field(default_factory=dict, sa_column=Column(JSON))
    ai_assisted: bool = True


# --- Fase 2: validador de notícies i vídeos ---------------------------------------------------


class ValidationRun(SQLModel, table=True):
    """Informe d'una validació (URL, text o transcripció). NO conté el cos: només metadades, el resum extractiu
    (≤ 3 frases) i, via `Claim`, les afirmacions verificables. Es purga amb `SEGMENT_RETENTION_DAYS`."""

    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=utcnow, index=True)
    source_type: str  # SegmentSource: article_url | pasted_text | video_transcript
    origin: str = "fetched"  # fetched | pasted | uploaded | mock
    source_url: str | None = None
    video_id: str | None = None
    title: str = ""
    author: str | None = None
    outlet_slug: str | None = None
    outlet_name: str | None = None
    published_at: datetime | None = None
    language: str | None = None
    access: str = "ok"  # AccessOutcome
    access_note: str = ""
    limited: bool = False  # només s'ha pogut analitzar titular/entradeta
    speaker_slug: str | None = None
    provider: str = "rules"
    ai_assisted: bool = False
    summary: list = Field(default_factory=list, sa_column=Column(JSON))  # [{text, start_s}]
    counts: dict = Field(default_factory=dict, sa_column=Column(JSON))


class ValidationClaimRef(SQLModel, table=True):
    """Enllaça una afirmació verificable amb l'informe i, si n'hi ha, el segon del vídeo on es diu."""

    id: int | None = Field(default=None, primary_key=True)
    run_id: int = Field(foreign_key="validationrun.id", index=True)
    claim_id: int = Field(foreign_key="claim.id", index=True, unique=True)
    start_s: float | None = None
    speaker_slug: str | None = None
    speaker_how: str | None = None  # indicat | atribuida (heurística) | assignat (parlant → actor) | etiqueta (nom del parlant)
    speaker_label: str | None = None  # etiqueta del parlant a la transcripció (SPEAKER_00, «Pedro Sánchez»…), ≤ 60 caràcters
    engine: str = "rules"
    ai_assisted: bool = False
    classification_confidence: float = 0.0
    # Candidates «possible contradicció — pendent de revisió humana»: [{statement_id, topic_overlap, confidence, engine}].
    # No són `Contradiction`: no entren a l'Hemeroteca fins que una persona ho decideix.
    crossref: list = Field(default_factory=list, sa_column=Column(JSON))
    # Matís de context de la IA local (ADR 0017): {claim_type, tone, nuance, reason, evidence_quote, confidence, applied, model}.
    # Només pot rebaixar «Verdader» a «Falta context»; el `Verdict` del motor de regles queda intacte (auditable).
    context_ai: dict | None = Field(default=None, sa_column=Column(JSON))


class TranscriptionJob(SQLModel, table=True):
    """Feina de transcripció automàtica (ADR 0015): un fitxer via Speechmatics (servidor) o un enllaç via l'ordinador de la persona.

    L'àudio no es desa mai. El resultat (WebVTT amb parlants) és text de tercers: es buida passades `transcription_result_hours`."""

    id: str = Field(primary_key=True)  # uuid4 hex: no endevinable
    kind: str  # file | url
    backend: str  # speechmatics | worker | demo
    status: str = "queued"  # queued | running | done | failed
    language: str = "ca"
    source_url: str | None = None  # només per als enllaços (també per als segons de YouTube)
    external_id: str | None = None  # id de la feina a Speechmatics
    result: str | None = Field(default=None, sa_column=Column(Text))
    error: str | None = None
    attempts: int = 0
    lease_until: datetime | None = None  # el treballador té la feina fins aleshores
    checked_at: datetime | None = None  # darrera consulta a Speechmatics
    created_at: datetime = Field(default_factory=utcnow, index=True)
    updated_at: datetime = Field(default_factory=utcnow)


class AIJob(SQLModel, table=True):
    """Feina d'IA per al model LOCAL de l'ordinador de la persona (ADR 0017): matís de context d'afirmacions o enfocament de titulars.

    `payload` porta el prompt versionat, l'esquema i els elements; pot contenir text de tercers → es buida en acabar (o a les 24 h)."""

    id: str = Field(primary_key=True)
    kind: str  # claim_context | outlet_framing
    status: str = "queued"  # queued | running | done | failed
    ref: str | None = Field(default=None, index=True)  # p. ex. «run:12»
    payload: dict | None = Field(default=None, sa_column=Column(JSON))
    result: dict | None = Field(default=None, sa_column=Column(JSON))
    model: str | None = None
    error: str | None = None
    attempts: int = 0
    lease_until: datetime | None = None
    created_at: datetime = Field(default_factory=utcnow, index=True)
    updated_at: datetime = Field(default_factory=utcnow)


class OutletFramingScore(SQLModel, table=True):
    """Puntuació d'enfocament d'un titular respecte als altres mitjans que cobreixen el mateix tema (IA local, ADR 0016)."""

    id: int | None = Field(default=None, primary_key=True)
    outlet_slug: str = Field(index=True)
    cluster_id: int | None = None
    axis: str  # esquerra_dreta | nacional
    value: int  # -3..+3
    evidence: str = ""  # fragment literal del titular o l'entradeta que ho justifica
    model: str = ""
    created_at: datetime = Field(default_factory=utcnow, index=True)


class OutletAutoClassification(SQLModel, table=True):
    """Classificació AUTOMÀTICA d'un mitjà en un eix (ADR 0016): es publica sola si les fonts coincideixen; si no, es reté i avisa."""

    __table_args__ = (UniqueConstraint("outlet_slug", "axis", name="uq_auto_outlet_axis"),)

    id: int | None = Field(default=None, primary_key=True)
    outlet_slug: str = Field(index=True)
    axis: str
    computed_value: int | None = None
    confidence: str = "sense dades"
    sources: dict = Field(default_factory=dict, sa_column=Column(JSON))
    status: str = "sense_dades"  # publicat | retingut | sense_dades
    alert: str | None = None
    published_value: int | None = None
    published_at: datetime | None = None
    computed_at: datetime = Field(default_factory=utcnow)
