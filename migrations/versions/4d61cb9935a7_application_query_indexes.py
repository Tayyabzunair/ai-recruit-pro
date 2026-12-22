"""Add indexes for job-scoped pipeline queries.

Revision ID: 4d61cb9935a7
Revises: ecc747a8fd95
"""
from alembic import op


revision = '4d61cb9935a7'
down_revision = 'ecc747a8fd95'
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        'ix_applications_job_status_applied',
        'applications',
        ['job_id', 'status', 'applied_at'],
    )
    op.create_index(
        'ix_applications_job_status_followup',
        'applications',
        ['job_id', 'status', 'follow_up'],
    )


def downgrade():
    op.drop_index('ix_applications_job_status_followup', table_name='applications')
    op.drop_index('ix_applications_job_status_applied', table_name='applications')
