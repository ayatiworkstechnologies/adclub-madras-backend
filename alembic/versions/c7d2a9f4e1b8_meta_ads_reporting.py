"""Meta Ads reporting

The club's Meta ad account, campaigns, ad sets, ads and their daily results, copied read-only
from the Meta Marketing API; the period reach Meta reports; each sync attempt; staff links from
website campaign values to Meta campaigns. PGDA enquiries gain the Meta campaign, ad set and ad
IDs their link carried.

Revision ID: c7d2a9f4e1b8
Revises: b3c8e1f6a2d4
Create Date: 2026-12-23

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c7d2a9f4e1b8'
down_revision: Union[str, Sequence[str], None] = 'b3c8e1f6a2d4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

META_IDS = ('meta_campaign_id', 'meta_adset_id', 'meta_ad_id')


def upgrade() -> None:
    for name in META_IDS:
        op.add_column('enquiries', sa.Column(name, sa.String(length=25), server_default=sa.text("''"), nullable=False))
    op.create_index(op.f('ix_enquiries_meta_campaign_id'), 'enquiries', ['meta_campaign_id'], unique=False)

    op.create_table(
        'meta_accounts',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('account_id', sa.String(length=32), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('timezone_name', sa.String(length=64), nullable=False),
        sa.Column('timezone_offset_minutes', sa.Integer(), nullable=False),
        sa.Column('account_status', sa.Integer(), nullable=True),
        sa.Column('token_scopes', sa.JSON(), nullable=True),
        sa.Column('token_expires_at', sa.DateTime(), nullable=True),
        sa.Column('token_never_expires', sa.Boolean(), nullable=True),
        sa.Column('synced_from', sa.Date(), nullable=True),
        sa.Column('synced_to', sa.Date(), nullable=True),
        sa.Column('checked_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_meta_accounts')),
        sa.UniqueConstraint('account_id'),
    )
    op.create_table(
        'meta_campaigns',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('name', sa.String(length=400), nullable=False),
        sa.Column('objective', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('effective_status', sa.String(length=32), nullable=False),
        sa.Column('start_time', sa.DateTime(), nullable=True),
        sa.Column('stop_time', sa.DateTime(), nullable=True),
        sa.Column('created_time', sa.DateTime(), nullable=True),
        sa.Column('updated_time', sa.DateTime(), nullable=True),
        sa.Column('synced_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_meta_campaigns')),
    )
    op.create_table(
        'meta_adsets',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('campaign_id', sa.String(length=32), nullable=False),
        sa.Column('name', sa.String(length=400), nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('effective_status', sa.String(length=32), nullable=False),
        sa.Column('optimization_goal', sa.String(length=64), nullable=False),
        sa.Column('start_time', sa.DateTime(), nullable=True),
        sa.Column('end_time', sa.DateTime(), nullable=True),
        sa.Column('updated_time', sa.DateTime(), nullable=True),
        sa.Column('synced_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_meta_adsets')),
    )
    op.create_index(op.f('ix_meta_adsets_campaign_id'), 'meta_adsets', ['campaign_id'], unique=False)
    op.create_table(
        'meta_ads',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('campaign_id', sa.String(length=32), nullable=False),
        sa.Column('adset_id', sa.String(length=32), nullable=False),
        sa.Column('name', sa.String(length=400), nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('effective_status', sa.String(length=32), nullable=False),
        sa.Column('updated_time', sa.DateTime(), nullable=True),
        sa.Column('synced_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_meta_ads')),
    )
    op.create_index(op.f('ix_meta_ads_adset_id'), 'meta_ads', ['adset_id'], unique=False)
    op.create_index(op.f('ix_meta_ads_campaign_id'), 'meta_ads', ['campaign_id'], unique=False)
    op.create_table(
        'meta_insights_daily',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('level', sa.String(length=10), nullable=False),
        sa.Column('object_id', sa.String(length=32), nullable=False),
        sa.Column('campaign_id', sa.String(length=32), nullable=False),
        sa.Column('adset_id', sa.String(length=32), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('platform', sa.String(length=24), nullable=False),
        sa.Column('spend', sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column('impressions', sa.BigInteger(), nullable=True),
        sa.Column('reach', sa.BigInteger(), nullable=True),
        sa.Column('clicks', sa.BigInteger(), nullable=True),
        sa.Column('link_clicks', sa.BigInteger(), nullable=True),
        sa.Column('leads', sa.BigInteger(), nullable=True),
        sa.Column('actions', sa.JSON(), nullable=True),
        sa.Column('synced_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_meta_insights_daily')),
        sa.UniqueConstraint('level', 'object_id', 'day', 'platform', name='uq_meta_insights_daily_row'),
    )
    op.create_index('ix_meta_insights_daily_campaign_day', 'meta_insights_daily', ['campaign_id', 'day'], unique=False)
    op.create_index('ix_meta_insights_daily_level_day', 'meta_insights_daily', ['level', 'platform', 'day'], unique=False)
    op.create_table(
        'meta_reach',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('scope', sa.String(length=32), nullable=False),
        sa.Column('date_from', sa.Date(), nullable=False),
        sa.Column('date_to', sa.Date(), nullable=False),
        sa.Column('reach', sa.BigInteger(), nullable=True),
        sa.Column('fetched_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_meta_reach')),
        sa.UniqueConstraint('scope', 'date_from', 'date_to', name='uq_meta_reach_period'),
    )
    op.create_table(
        'meta_sync_runs',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('status', sa.String(length=12), nullable=False),
        sa.Column('date_from', sa.Date(), nullable=False),
        sa.Column('date_to', sa.Date(), nullable=False),
        sa.Column('rows', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('error_code', sa.String(length=20), server_default=sa.text("''"), nullable=False),
        sa.Column('message', sa.String(length=500), server_default=sa.text("''"), nullable=False),
        sa.Column('requested_by', sa.BigInteger(), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['requested_by'], ['users.id'], name=op.f('fk_meta_sync_runs_requested_by_users'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_meta_sync_runs')),
    )
    op.create_index(op.f('ix_meta_sync_runs_started_at'), 'meta_sync_runs', ['started_at'], unique=False)
    op.create_index(op.f('ix_meta_sync_runs_status'), 'meta_sync_runs', ['status'], unique=False)
    op.create_table(
        'meta_campaign_links',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('utm_campaign', sa.String(length=100), nullable=False),
        sa.Column('campaign_id', sa.String(length=32), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_meta_campaign_links_created_by_users'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_meta_campaign_links')),
        sa.UniqueConstraint('utm_campaign'),
    )


def downgrade() -> None:
    # Each table's indexes go with it; MySQL refuses to drop one a foreign key still needs.
    for table in ('meta_campaign_links', 'meta_sync_runs', 'meta_reach', 'meta_insights_daily', 'meta_ads', 'meta_adsets', 'meta_campaigns', 'meta_accounts'):
        op.drop_table(table)
    op.drop_index(op.f('ix_enquiries_meta_campaign_id'), table_name='enquiries')
    for name in reversed(META_IDS):
        op.drop_column('enquiries', name)
