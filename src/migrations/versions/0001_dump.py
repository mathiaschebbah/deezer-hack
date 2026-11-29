"""Tables du dump Pipe"""
from alembic import op
import sqlalchemy as sa

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None

T, I = sa.Text, sa.Integer


def upgrade():
    op.create_table('calls', sa.Column('id', sa.BigInteger, primary_key=True), *[sa.Column(c, T) for c in ('account', 'endpoint', 'variant')],
                    sa.Column('page', I), sa.Column('variables', T), sa.Column('query', T), sa.Column('http', I), sa.Column('ok', I),
                    sa.Column('errors', T), sa.Column('cost', T), sa.Column('ms', I), sa.Column('at', T))
    op.create_index('calls_acc_ep', 'calls', ['account', 'endpoint'])
    op.create_table('raw', sa.Column('call_id', I, primary_key=True, autoincrement=False), *[sa.Column(c, T) for c in ('account', 'endpoint', 'variant')],
                    sa.Column('page', I), sa.Column('data', T))
    op.create_index('raw_acc_ep', 'raw', ['account', 'endpoint'])
    op.create_table('entities', sa.Column('type', T, primary_key=True), sa.Column('id', T, primary_key=True), sa.Column('data', T), sa.Column('accounts', T))
    op.create_index('ent_type', 'entities', ['type'])
    op.create_table('relations', sa.Column('account', T, primary_key=True), sa.Column('relation', T, primary_key=True), sa.Column('parent_type', T),
                    sa.Column('parent_id', T, primary_key=True), sa.Column('child_type', T, primary_key=True), sa.Column('child_id', T, primary_key=True),
                    sa.Column('position', I, primary_key=True, autoincrement=False), sa.Column('meta', T))
    op.create_index('rel_child', 'relations', ['child_type', 'child_id'])
    op.create_index('rel_rel', 'relations', ['account', 'relation'])
    op.create_index('rel_parent', 'relations', ['parent_id'])
    op.create_table('endpoint_status', *[sa.Column(c, T, primary_key=True) for c in ('account', 'endpoint', 'variant')],
                    *[sa.Column(c, I) for c in ('ok', 'depth', 'pages', 'items')], sa.Column('error', T))
    op.create_table('simple_album', sa.Column('id', T, primary_key=True), sa.Column('data', T))
    op.create_table('lyrics', sa.Column('track_id', T, primary_key=True),
                    *[sa.Column(c, T) for c in ('lyrics_id', 'text', 'synchronized_lines', 'word_by_word', 'writers', 'copyright', 'licence')])
    op.create_table('schema_index', *[sa.Column(c, T, primary_key=True) for c in ('kind', 'parent', 'name')], sa.Column('args', T), sa.Column('type', T),
                    sa.Column('deprecated', I), sa.Column('description', T))


def downgrade():
    for t in ('schema_index', 'lyrics', 'simple_album', 'endpoint_status', 'relations', 'entities', 'raw', 'calls'):
        op.drop_table(t)
