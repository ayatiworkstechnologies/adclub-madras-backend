"""PGDA campaign tracking and lead management

Campaign (UTM) fields on enquiries, a lead status, the member of staff a lead is assigned to and
its follow-up date, and dated follow-up notes.

Revision ID: b3c8e1f6a2d4
Revises: f4a7c2e9b1d5
Create Date: 2026-12-23

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'b3c8e1f6a2d4'
down_revision: Union[str, Sequence[str], None] = 'f4a7c2e9b1d5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UTM = ('utm_source', 'utm_medium', 'utm_campaign', 'utm_content', 'utm_term')


def upgrade() -> None:
    for name in UTM:
        op.add_column('enquiries', sa.Column(name, sa.String(length=100), server_default=sa.text("''"), nullable=False))
    op.add_column('enquiries', sa.Column('lead_status', sa.String(length=20), nullable=True))
    op.add_column('enquiries', sa.Column('assigned_to', sa.BigInteger(), nullable=True))
    op.add_column('enquiries', sa.Column('follow_up_on', sa.Date(), nullable=True))
    op.create_foreign_key(
        op.f('fk_enquiries_assigned_to_users'), 'enquiries', 'users', ['assigned_to'], ['id'], ondelete='SET NULL'
    )
    op.create_index(op.f('ix_enquiries_assigned_to'), 'enquiries', ['assigned_to'], unique=False)
    op.create_index('ix_enquiries_source_lead_status', 'enquiries', ['source', 'lead_status'], unique=False)

    # PGDA enquiries already stored become leads: new ones stay new, the rest were answered.
    op.execute("UPDATE enquiries SET lead_status = 'new' WHERE source = 'pgda' AND status = 'new'")
    op.execute("UPDATE enquiries SET lead_status = 'contacted' WHERE source = 'pgda' AND status <> 'new'")

    op.create_table(
        'enquiry_notes',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('enquiry_id', sa.BigInteger(), nullable=False),
        sa.Column('author_id', sa.BigInteger(), nullable=True),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['author_id'], ['users.id'], name=op.f('fk_enquiry_notes_author_id_users'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['enquiry_id'], ['enquiries.id'], name=op.f('fk_enquiry_notes_enquiry_id_enquiries'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_enquiry_notes')),
    )
    op.create_index(op.f('ix_enquiry_notes_author_id'), 'enquiry_notes', ['author_id'], unique=False)
    op.create_index(op.f('ix_enquiry_notes_enquiry_id'), 'enquiry_notes', ['enquiry_id'], unique=False)


def downgrade() -> None:
    # Its indexes go with it; MySQL refuses to drop one a foreign key still needs.
    op.drop_table('enquiry_notes')
    op.drop_index('ix_enquiries_source_lead_status', table_name='enquiries')
    op.drop_constraint(op.f('fk_enquiries_assigned_to_users'), 'enquiries', type_='foreignkey')
    op.drop_index(op.f('ix_enquiries_assigned_to'), table_name='enquiries')
    op.drop_column('enquiries', 'follow_up_on')
    op.drop_column('enquiries', 'assigned_to')
    op.drop_column('enquiries', 'lead_status')
    for name in reversed(UTM):
        op.drop_column('enquiries', name)
