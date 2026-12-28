"""Meta details entered in the CMS

One row: the ad account and app IDs, and the access token and app secret, encrypted with a key
from the server's settings (CREDENTIALS_KEY). Used only while the settings file has no Meta
details of its own.

Revision ID: d1e5b7a3c9f2
Revises: c7d2a9f4e1b8
Create Date: 2026-12-24

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'd1e5b7a3c9f2'
down_revision: Union[str, Sequence[str], None] = 'c7d2a9f4e1b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'meta_credentials',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('ad_account_id', sa.String(length=25), nullable=False),
        sa.Column('app_id', sa.String(length=25), server_default=sa.text("''"), nullable=False),
        sa.Column('token_encrypted', sa.Text(), nullable=False),
        sa.Column('app_secret_encrypted', sa.Text(), nullable=False),
        sa.Column('token_hint', sa.String(length=4), server_default=sa.text("''"), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['updated_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )


def downgrade() -> None:
    op.drop_table('meta_credentials')
