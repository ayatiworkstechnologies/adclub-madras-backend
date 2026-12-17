"""add records to content sections

Revision ID: c9d9384ab16a
Revises: 25add1190b11
Create Date: 2026-12-16 17:20:23.753784

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c9d9384ab16a'
down_revision: Union[str, Sequence[str], None] = '25add1190b11'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('content_sections', sa.Column('collection', sa.String(length=60), nullable=True))
    op.add_column('content_sections', sa.Column('position', sa.Integer(), nullable=True))
    op.add_column('content_sections', sa.Column('published_position', sa.Integer(), nullable=True))
    op.add_column('content_sections', sa.Column('deleted_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    """Downgrade schema. Loses the order of records, and which of them were deleted."""
    op.drop_column('content_sections', 'deleted_at')
    op.drop_column('content_sections', 'published_position')
    op.drop_column('content_sections', 'position')
    op.drop_column('content_sections', 'collection')
