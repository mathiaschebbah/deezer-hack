"""Générations de cartes et actions CTA"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('generations', sa.Column('id', sa.BigInteger, primary_key=True), sa.Column('status', sa.Text, nullable=False),
                    sa.Column('model', sa.Text), sa.Column('payload', JSONB), sa.Column('error', sa.Text), sa.Column('cost_usd', sa.Float),
                    sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
                    sa.Column('finished_at', sa.DateTime(timezone=True)))
    op.create_index('generations_done', 'generations', ['status', 'finished_at'])
    op.create_table('cta_actions', sa.Column('generation_id', sa.BigInteger, sa.ForeignKey('generations.id', ondelete='CASCADE'), primary_key=True),
                    sa.Column('position', sa.Integer, primary_key=True, autoincrement=False), sa.Column('kind', sa.Text, nullable=False),
                    sa.Column('result', JSONB, nullable=False),
                    sa.Column('done_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))


def downgrade():
    op.drop_table('cta_actions')
    op.drop_table('generations')
