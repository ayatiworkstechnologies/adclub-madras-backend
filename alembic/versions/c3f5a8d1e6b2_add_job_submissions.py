"""Add job submissions: the company's logo on an enquiry

Revision ID: c3f5a8d1e6b2
Revises: b7e1c4a2d9f0
Create Date: 2026-12-18

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c3f5a8d1e6b2'
down_revision: Union[str, Sequence[str], None] = 'b7e1c4a2d9f0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('enquiries', sa.Column('logo_id', sa.BigInteger(), nullable=True))
    op.create_index(op.f('ix_enquiries_logo_id'), 'enquiries', ['logo_id'], unique=False)
    op.create_foreign_key(op.f('fk_enquiries_logo_id_media_assets'), 'enquiries', 'media_assets', ['logo_id'], ['id'])


def downgrade() -> None:
    op.drop_constraint(op.f('fk_enquiries_logo_id_media_assets'), 'enquiries', type_='foreignkey')
    op.drop_index(op.f('ix_enquiries_logo_id'), table_name='enquiries')
    op.drop_column('enquiries', 'logo_id')
