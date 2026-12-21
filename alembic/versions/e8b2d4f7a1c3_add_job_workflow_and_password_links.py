"""Add the job submission workflow and password links

Revision ID: e8b2d4f7a1c3
Revises: c3f5a8d1e6b2
Create Date: 2026-12-18

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'e8b2d4f7a1c3'
down_revision: Union[str, Sequence[str], None] = 'c3f5a8d1e6b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _rename_permission(name: str) -> None:
    permissions = sa.table('permissions', sa.column('code', sa.String), sa.column('name', sa.String))
    op.execute(permissions.update().where(permissions.c.code == 'jobs.manage').values(name=name))


def upgrade() -> None:
    op.add_column('enquiries', sa.Column('job_key', sa.String(length=60), nullable=True))
    op.add_column('enquiries', sa.Column('job_rejected_at', sa.DateTime(), nullable=True))
    op.create_index(op.f('ix_enquiries_job_key'), 'enquiries', ['job_key'], unique=True)
    op.create_table(
        'password_links',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash'),
        sa.UniqueConstraint('user_id', name='uq_password_links_user_id'),
    )
    _rename_permission('Turn submitted jobs into listings, or reject them')


def downgrade() -> None:
    _rename_permission('Manage job listings')
    op.drop_table('password_links')
    op.drop_index(op.f('ix_enquiries_job_key'), table_name='enquiries')
    op.drop_column('enquiries', 'job_rejected_at')
    op.drop_column('enquiries', 'job_key')
