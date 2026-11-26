"""validator runs (Fase 2)

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-26 12:00:00

"""
from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0004'
down_revision: str | Sequence[str] | None = '0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('validationrun',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('created_at', sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False),
    sa.Column('source_type', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('origin', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('source_url', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('video_id', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('title', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('author', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('outlet_slug', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('outlet_name', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('published_at', sqlmodel.sql.sqltypes.UTCDateTime(), nullable=True),
    sa.Column('language', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('access', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('access_note', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('limited', sa.Boolean(), nullable=False),
    sa.Column('speaker_slug', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('provider', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('ai_assisted', sa.Boolean(), nullable=False),
    sa.Column('summary', sa.JSON(), nullable=True),
    sa.Column('counts', sa.JSON(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('validationrun', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_validationrun_created_at'), ['created_at'], unique=False)

    op.create_table('validationclaimref',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('run_id', sa.Integer(), nullable=False),
    sa.Column('claim_id', sa.Integer(), nullable=False),
    sa.Column('start_s', sa.Float(), nullable=True),
    sa.Column('speaker_slug', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('speaker_how', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('engine', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('ai_assisted', sa.Boolean(), nullable=False),
    sa.Column('classification_confidence', sa.Float(), nullable=False),
    sa.Column('crossref', sa.JSON(), nullable=True),
    sa.ForeignKeyConstraint(['claim_id'], ['claim.id'], ),
    sa.ForeignKeyConstraint(['run_id'], ['validationrun.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('validationclaimref', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_validationclaimref_claim_id'), ['claim_id'], unique=True)
        batch_op.create_index(batch_op.f('ix_validationclaimref_run_id'), ['run_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('validationclaimref', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_validationclaimref_run_id'))
        batch_op.drop_index(batch_op.f('ix_validationclaimref_claim_id'))
    op.drop_table('validationclaimref')
    with op.batch_alter_table('validationrun', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_validationrun_created_at'))
    op.drop_table('validationrun')
