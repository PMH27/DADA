"""Models de domini compartits per les 3 fases (taules SQLModel)."""

from datetime import UTC, date, datetime

from sqlalchemy import JSON, Column, UniqueConstraint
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
