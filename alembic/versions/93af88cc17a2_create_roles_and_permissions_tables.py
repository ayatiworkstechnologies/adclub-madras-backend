"""create roles and permissions tables

Revision ID: 93af88cc17a2
Revises: 6ed37bb63163
Create Date: 2026-11-27 12:02:26.677715

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '93af88cc17a2'
down_revision: Union[str, Sequence[str], None] = '6ed37bb63163'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
