"""create content sections and revisions tables

Revision ID: 25add1190b11
Revises: 276709e10774
Create Date: 2026-12-16 15:09:29.165382

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '25add1190b11'
down_revision: Union[str, Sequence[str], None] = '276709e10774'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('content_sections',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('page_slug', sa.String(length=60), nullable=False),
    sa.Column('section_key', sa.String(length=60), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('draft_revision_id', sa.BigInteger(), nullable=True),
    sa.Column('published_revision_id', sa.BigInteger(), nullable=True),
    sa.Column('updated_by', sa.BigInteger(), nullable=True),
    sa.Column('updated_at', sa.DateTime(), nullable=True),
    sa.Column('published_by', sa.BigInteger(), nullable=True),
    sa.Column('published_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['published_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['updated_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('page_slug', 'section_key', name='uq_content_sections_page_section')
    )
    op.create_table('content_media',
    sa.Column('section_id', sa.BigInteger(), nullable=False),
    sa.Column('state', sa.String(length=10), nullable=False),
    sa.Column('media_id', sa.BigInteger(), nullable=False),
    sa.ForeignKeyConstraint(['media_id'], ['media_assets.id'], ),
    sa.ForeignKeyConstraint(['section_id'], ['content_sections.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('section_id', 'state', 'media_id')
    )
    op.create_index(op.f('ix_content_media_media_id'), 'content_media', ['media_id'], unique=False)
    op.create_table('content_revisions',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('section_id', sa.BigInteger(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('data', sa.JSON(), nullable=False),
    sa.Column('restored_from', sa.Integer(), nullable=True),
    sa.Column('created_by', sa.BigInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['section_id'], ['content_sections.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('section_id', 'number', name='uq_content_revisions_section_number')
    )
    # The two tables point at each other, so these wait until both exist.
    op.create_foreign_key('fk_content_sections_draft', 'content_sections', 'content_revisions', ['draft_revision_id'], ['id'])
    op.create_foreign_key('fk_content_sections_published', 'content_sections', 'content_revisions', ['published_revision_id'], ['id'])


def downgrade() -> None:
    """Downgrade schema. Deletes all CMS content and its history."""
    # Dropping a table drops its indexes; MySQL rejects removing the FK index first.
    op.drop_table('content_media')
    op.drop_constraint('fk_content_sections_published', 'content_sections', type_='foreignkey')
    op.drop_constraint('fk_content_sections_draft', 'content_sections', type_='foreignkey')
    op.drop_table('content_revisions')
    op.drop_table('content_sections')
