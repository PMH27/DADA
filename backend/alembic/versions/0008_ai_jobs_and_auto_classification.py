"""feines d'IA locals, enfocament per IA, classificació automàtica de mitjans i matís de context

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-29 12:00:00

"""
from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = '0008'
down_revision: str | Sequence[str] | None = '0007'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

S = sqlmodel.sql.sqltypes.AutoString
T = sqlmodel.sql.sqltypes.UTCDateTime


def upgrade() -> None:
    op.create_table('aijob',
    sa.Column('id', S(), nullable=False), sa.Column('kind', S(), nullable=False), sa.Column('status', S(), nullable=False),
    sa.Column('ref', S(), nullable=True), sa.Column('payload', sa.JSON(), nullable=True), sa.Column('result', sa.JSON(), nullable=True),
    sa.Column('model', S(), nullable=True), sa.Column('error', S(), nullable=True), sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('lease_until', T(), nullable=True), sa.Column('created_at', T(), nullable=False), sa.Column('updated_at', T(), nullable=False),
    sa.PrimaryKeyConstraint('id'))
    with op.batch_alter_table('aijob') as b:
        b.create_index(b.f('ix_aijob_ref'), ['ref'], unique=False)
        b.create_index(b.f('ix_aijob_created_at'), ['created_at'], unique=False)
    op.create_table('outletframingscore',
    sa.Column('id', sa.Integer(), nullable=False), sa.Column('outlet_slug', S(), nullable=False), sa.Column('cluster_id', sa.Integer(), nullable=True),
    sa.Column('axis', S(), nullable=False), sa.Column('value', sa.Integer(), nullable=False), sa.Column('evidence', S(), nullable=False),
    sa.Column('model', S(), nullable=False), sa.Column('created_at', T(), nullable=False), sa.PrimaryKeyConstraint('id'))
    with op.batch_alter_table('outletframingscore') as b:
        b.create_index(b.f('ix_outletframingscore_outlet_slug'), ['outlet_slug'], unique=False)
        b.create_index(b.f('ix_outletframingscore_created_at'), ['created_at'], unique=False)
    op.create_table('outletautoclassification',
    sa.Column('id', sa.Integer(), nullable=False), sa.Column('outlet_slug', S(), nullable=False), sa.Column('axis', S(), nullable=False),
    sa.Column('computed_value', sa.Integer(), nullable=True), sa.Column('confidence', S(), nullable=False), sa.Column('sources', sa.JSON(), nullable=True),
    sa.Column('status', S(), nullable=False), sa.Column('alert', S(), nullable=True), sa.Column('published_value', sa.Integer(), nullable=True),
    sa.Column('published_at', T(), nullable=True), sa.Column('computed_at', T(), nullable=False), sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('outlet_slug', 'axis', name='uq_auto_outlet_axis'))
    with op.batch_alter_table('outletautoclassification') as b:
        b.create_index(b.f('ix_outletautoclassification_outlet_slug'), ['outlet_slug'], unique=False)
    with op.batch_alter_table('validationclaimref') as b:
        b.add_column(sa.Column('context_ai', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('validationclaimref') as b:
        b.drop_column('context_ai')
    op.drop_table('outletautoclassification')
    op.drop_table('outletframingscore')
    op.drop_table('aijob')
