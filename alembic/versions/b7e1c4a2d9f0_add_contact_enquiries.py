"""Add contact enquiries: company and message columns, and an index by form

Revision ID: b7e1c4a2d9f0
Revises: 0a91d4d9a553
Create Date: 2026-12-17

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'b7e1c4a2d9f0'
down_revision: Union[str, Sequence[str], None] = '0a91d4d9a553'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Existing rows get an empty company; new rows always give one.
    op.add_column('enquiries', sa.Column('company', sa.String(length=120), server_default='', nullable=False))
    op.alter_column('enquiries', 'company', existing_type=sa.String(length=120), existing_nullable=False, server_default=None)
    # TEXT cannot have a plain default in MySQL: add it, fill it, then require it.
    op.add_column('enquiries', sa.Column('message', sa.Text(), nullable=True))
    op.execute("UPDATE enquiries SET message = '' WHERE message IS NULL")
    op.alter_column('enquiries', 'message', existing_type=sa.Text(), nullable=False)
    op.create_index('ix_enquiries_source_created_at', 'enquiries', ['source', 'created_at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_enquiries_source_created_at', table_name='enquiries')
    op.drop_column('enquiries', 'message')
    op.drop_column('enquiries', 'company')
