"""Private PDF storage and durable embeddings."""
from alembic import op
import sqlalchemy as sa

revision = 'b62af802bf22'
down_revision = 'e042f2622095'


def upgrade():
    op.add_column('applications', sa.Column('pdf', sa.LargeBinary()))
    op.add_column('applications', sa.Column('embedding', sa.JSON()))
    op.create_table('resume_drafts',
        sa.Column('token', sa.String(64), primary_key=True),
        sa.Column('user_id', sa.Integer, nullable=False),
        sa.Column('job_id', sa.Integer, nullable=False),
        sa.Column('expires_at', sa.DateTime, nullable=False, index=True),
        sa.Column('pdf', sa.LargeBinary, nullable=False),
        sa.Column('text', sa.Text, nullable=False),
        sa.Column('summary', sa.Text))


def downgrade():
    op.drop_table('resume_drafts')
    with op.batch_alter_table('applications') as batch:
        batch.drop_column('embedding')
        batch.drop_column('pdf')
