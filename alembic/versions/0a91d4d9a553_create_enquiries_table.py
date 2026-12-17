"""create enquiries table

Revision ID: 0a91d4d9a553
Revises: c9d9384ab16a
Create Date: 2026-12-16 18:11:15.574360

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0a91d4d9a553'
down_revision: Union[str, Sequence[str], None] = 'c9d9384ab16a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('enquiries',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('email', sa.String(length=255), nullable=False),
    sa.Column('mobile', sa.String(length=16), nullable=False),
    sa.Column('profile', sa.String(length=60), nullable=False),
    sa.Column('note', sa.Text(), nullable=False),
    sa.Column('ip_address', sa.String(length=45), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('handled_at', sa.DateTime(), nullable=True),
    sa.Column('handled_by', sa.BigInteger(), nullable=True),
    sa.ForeignKeyConstraint(['handled_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_enquiries_created_at'), 'enquiries', ['created_at'], unique=False)
    op.create_index('ix_enquiries_email_created_at', 'enquiries', ['email', 'created_at'], unique=False)
    op.create_index(op.f('ix_enquiries_handled_by'), 'enquiries', ['handled_by'], unique=False)
    op.create_index('ix_enquiries_ip_created_at', 'enquiries', ['ip_address', 'created_at'], unique=False)
    op.create_index('ix_enquiries_mobile_created_at', 'enquiries', ['mobile', 'created_at'], unique=False)
    op.create_index('ix_enquiries_status_created_at', 'enquiries', ['status', 'created_at'], unique=False)


def downgrade() -> None:
    """Downgrade schema. Deletes every enquiry."""
    op.drop_table('enquiries')
