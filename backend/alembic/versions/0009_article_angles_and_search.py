"""angle i posició dels titulars (Cercador), cau d'ampliació de consultes i índex FTS5 dels titulars

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-29 18:00:00

"""
from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = '0009'
down_revision: str | Sequence[str] | None = '0008'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

S = sqlmodel.sql.sqltypes.AutoString
T = sqlmodel.sql.sqltypes.UTCDateTime


def upgrade() -> None:
    op.create_table('articleangle',
    sa.Column('article_id', sa.Integer(), nullable=False), sa.Column('angles', sa.JSON(), nullable=True),
    sa.Column('esquerra_dreta', sa.Integer(), nullable=True), sa.Column('nacional', sa.Integer(), nullable=True),
    sa.Column('evidence', S(), nullable=False), sa.Column('engine', S(), nullable=False), sa.Column('model', S(), nullable=True),
    sa.Column('prompt_version', S(), nullable=False), sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('computed_at', T(), nullable=False),
    sa.ForeignKeyConstraint(['article_id'], ['article.id']), sa.PrimaryKeyConstraint('article_id'))
    with op.batch_alter_table('articleangle') as b:
        b.create_index(b.f('ix_articleangle_engine'), ['engine'], unique=False)
    op.create_table('searchexpansion',
    sa.Column('query', S(), nullable=False), sa.Column('terms', sa.JSON(), nullable=True), sa.Column('model', S(), nullable=False),
    sa.Column('created_at', T(), nullable=False), sa.PrimaryKeyConstraint('query'))
    if op.get_bind().dialect.name == "sqlite":  # cerca full-text dels titulars i entradetes, sincronitzada per triggers
        op.execute("CREATE VIRTUAL TABLE article_fts USING fts5(title, summary, content='article', content_rowid='id')")
        op.execute("CREATE TRIGGER article_fts_ai AFTER INSERT ON article BEGIN "
                   "INSERT INTO article_fts(rowid, title, summary) VALUES (new.id, new.title, new.summary); END")
        op.execute("CREATE TRIGGER article_fts_ad AFTER DELETE ON article BEGIN "
                   "INSERT INTO article_fts(article_fts, rowid, title, summary) VALUES('delete', old.id, old.title, old.summary); END")
        op.execute("CREATE TRIGGER article_fts_au AFTER UPDATE OF title, summary ON article BEGIN "
                   "INSERT INTO article_fts(article_fts, rowid, title, summary) VALUES('delete', old.id, old.title, old.summary); "
                   "INSERT INTO article_fts(rowid, title, summary) VALUES (new.id, new.title, new.summary); END")
        op.execute("INSERT INTO article_fts(article_fts) VALUES('rebuild')")


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        for t in ("article_fts_ai", "article_fts_ad", "article_fts_au"):
            op.execute(f"DROP TRIGGER IF EXISTS {t}")
        op.execute("DROP TABLE IF EXISTS article_fts")
    op.drop_table('searchexpansion')
    op.drop_table('articleangle')
