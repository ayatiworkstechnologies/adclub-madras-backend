"""Track the email that tells staff about each enquiry

Revision ID: f4a7c2e9b1d5
Revises: e8b2d4f7a1c3
Create Date: 2026-12-22

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'f4a7c2e9b1d5'
down_revision: Union[str, Sequence[str], None] = 'e8b2d4f7a1c3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Enquiries already stored keep no status: nothing is sent about them now.
    op.add_column('enquiries', sa.Column('notify_status', sa.String(length=10), nullable=True))
    op.add_column('enquiries', sa.Column('notify_attempts', sa.SmallInteger(), server_default=sa.text('0'), nullable=False))
    op.add_column('enquiries', sa.Column('notify_error', sa.String(length=255), server_default=sa.text("''"), nullable=False))
    op.add_column('enquiries', sa.Column('notify_attempted_at', sa.DateTime(), nullable=True))
    op.create_index(op.f('ix_enquiries_notify_status'), 'enquiries', ['notify_status'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_enquiries_notify_status'), table_name='enquiries')
    op.drop_column('enquiries', 'notify_attempted_at')
    op.drop_column('enquiries', 'notify_error')
    op.drop_column('enquiries', 'notify_attempts')
    op.drop_column('enquiries', 'notify_status')
