"""etiqueta del parlant a les afirmacions del validador (transcripcions amb diversos parlants)

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-28 14:00:00

"""
from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = '0006'
down_revision: str | Sequence[str] | None = '0005'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('validationclaimref') as batch:
        batch.add_column(sa.Column('speaker_label', sqlmodel.sql.sqltypes.AutoString(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('validationclaimref') as batch:
        batch.drop_column('speaker_label')
