"""schema v1

Revision ID: 0001
Revises: 
Create Date: 2026-11-09
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0001'
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('audit_log',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
    sa.Column('ts', sa.DateTime(timezone=True), nullable=False),
    sa.Column('actor', sa.String(length=64), nullable=False),
    sa.Column('action', sa.String(length=64), nullable=False),
    sa.Column('target', sa.String(length=128), nullable=True),
    sa.Column('before', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('after', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('detail', sa.Text(), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_audit_log'))
    )
    with op.batch_alter_table('audit_log', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_audit_log_action'), ['action'], unique=False)
        batch_op.create_index(batch_op.f('ix_audit_log_ts'), ['ts'], unique=False)

    op.create_table('candles_1m',
    sa.Column('symbol', sa.String(length=32), nullable=False),
    sa.Column('ts', sa.DateTime(timezone=True), nullable=False),
    sa.Column('open', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('high', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('low', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('close', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('volume', sa.BigInteger(), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'ts', name=op.f('pk_candles_1m'))
    )
    op.create_table('candles_5m',
    sa.Column('symbol', sa.String(length=32), nullable=False),
    sa.Column('ts', sa.DateTime(timezone=True), nullable=False),
    sa.Column('open', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('high', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('low', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('close', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('volume', sa.BigInteger(), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'ts', name=op.f('pk_candles_5m'))
    )
    op.create_table('config_registry',
    sa.Column('key', sa.String(length=128), nullable=False),
    sa.Column('label', sa.String(length=128), nullable=False),
    sa.Column('group_name', sa.String(length=32), nullable=False),
    sa.Column('type', sa.String(length=8), nullable=False),
    sa.Column('unit', sa.String(length=32), nullable=True),
    sa.Column('default_value', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('value', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('min_value', sa.Numeric(precision=18, scale=6, asdecimal=False), nullable=True),
    sa.Column('max_value', sa.Numeric(precision=18, scale=6, asdecimal=False), nullable=True),
    sa.Column('step_value', sa.Numeric(precision=18, scale=6, asdecimal=False), nullable=True),
    sa.Column('options', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('level', sa.String(length=10), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_by', sa.String(length=64), nullable=False),
    sa.CheckConstraint("level IN ('normal', 'sensitive')", name=op.f('ck_config_registry_level')),
    sa.CheckConstraint("type IN ('number', 'string', 'boolean', 'select')", name=op.f('ck_config_registry_type')),
    sa.PrimaryKeyConstraint('key', name=op.f('pk_config_registry'))
    )
    with op.batch_alter_table('config_registry', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_config_registry_group_name'), ['group_name'], unique=False)

    op.create_table('positions',
    sa.Column('id', sa.String(length=40), nullable=False),
    sa.Column('symbol', sa.String(length=32), nullable=False),
    sa.Column('side', sa.String(length=4), nullable=False),
    sa.Column('quantity', sa.Integer(), nullable=False),
    sa.Column('entry_price', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('stop_loss', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('target', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('strategy', sa.String(length=64), nullable=False),
    sa.Column('mode', sa.String(length=8), nullable=False),
    sa.Column('opened_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("side IN ('BUY', 'SELL')", name=op.f('ck_positions_side')),
    sa.CheckConstraint('quantity > 0', name=op.f('ck_positions_quantity_positive')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_positions'))
    )
    with op.batch_alter_table('positions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_positions_symbol'), ['symbol'], unique=False)

    op.create_table('system_state',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('mode', sa.String(length=8), nullable=False),
    sa.Column('halted', sa.Boolean(), nullable=False),
    sa.Column('halted_reason', sa.Text(), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("mode IN ('PAPER', 'LIVE')", name=op.f('ck_system_state_mode')),
    sa.CheckConstraint('id = 1', name=op.f('ck_system_state_singleton')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_system_state'))
    )
    op.create_table('tick_runs',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('status', sa.String(length=8), nullable=False),
    sa.Column('latency_ms', sa.Integer(), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.CheckConstraint("status IN ('RUNNING', 'OK', 'SKIPPED', 'FAILED')", name=op.f('ck_tick_runs_status')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_tick_runs'))
    )
    with op.batch_alter_table('tick_runs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_tick_runs_started_at'), ['started_at'], unique=False)

    op.create_table('ticks',
    sa.Column('symbol', sa.String(length=32), nullable=False),
    sa.Column('ts', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ltp', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('volume', sa.BigInteger(), nullable=False),
    sa.Column('source', sa.String(length=16), nullable=False),
    sa.PrimaryKeyConstraint('symbol', 'ts', name=op.f('pk_ticks'))
    )
    op.create_table('trades',
    sa.Column('id', sa.String(length=40), nullable=False),
    sa.Column('position_id', sa.String(length=40), nullable=False),
    sa.Column('symbol', sa.String(length=32), nullable=False),
    sa.Column('side', sa.String(length=4), nullable=False),
    sa.Column('quantity', sa.Integer(), nullable=False),
    sa.Column('entry_price', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('exit_price', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('realized_pnl_paise', sa.BigInteger(), nullable=False),
    sa.Column('fees_paise', sa.BigInteger(), nullable=False),
    sa.Column('r_multiple', sa.Numeric(precision=8, scale=2), nullable=False),
    sa.Column('strategy', sa.String(length=64), nullable=False),
    sa.Column('mode', sa.String(length=8), nullable=False),
    sa.Column('exit_reason', sa.String(length=20), nullable=False),
    sa.Column('opened_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('closed_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("exit_reason IN ('TARGET_HIT', 'STOP_LOSS', 'MANUAL_SQUAREOFF', 'EOD_SQUAREOFF')", name=op.f('ck_trades_exit_reason')),
    sa.CheckConstraint("side IN ('BUY', 'SELL')", name=op.f('ck_trades_side')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_trades'))
    )
    with op.batch_alter_table('trades', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_trades_closed_at'), ['closed_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_trades_position_id'), ['position_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_trades_symbol'), ['symbol'], unique=False)

    op.create_table('config_change_requests',
    sa.Column('id', sa.String(length=40), nullable=False),
    sa.Column('key', sa.String(length=128), nullable=False),
    sa.Column('new_value', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('base_version', sa.Integer(), nullable=False),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('requested_by', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('resolved_by', sa.String(length=64), nullable=True),
    sa.CheckConstraint("status IN ('PENDING', 'APPLIED', 'REJECTED', 'EXPIRED', 'SUPERSEDED')", name=op.f('ck_config_change_requests_status')),
    sa.ForeignKeyConstraint(['key'], ['config_registry.key'], name=op.f('fk_config_change_requests_key_config_registry')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_config_change_requests'))
    )
    with op.batch_alter_table('config_change_requests', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_config_change_requests_key'), ['key'], unique=False)

    op.create_table('orders',
    sa.Column('id', sa.String(length=40), nullable=False),
    sa.Column('symbol', sa.String(length=32), nullable=False),
    sa.Column('side', sa.String(length=4), nullable=False),
    sa.Column('order_type', sa.String(length=12), nullable=False),
    sa.Column('quantity', sa.Integer(), nullable=False),
    sa.Column('price', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('trigger_price', sa.Numeric(precision=12, scale=2), nullable=True),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('strategy', sa.String(length=64), nullable=False),
    sa.Column('mode', sa.String(length=8), nullable=False),
    sa.Column('placed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('filled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('filled_price', sa.Numeric(precision=12, scale=2), nullable=True),
    sa.Column('slippage_bps', sa.Numeric(precision=8, scale=2), nullable=True),
    sa.Column('fees_paise', sa.BigInteger(), nullable=False),
    sa.Column('position_id', sa.String(length=40), nullable=True),
    sa.Column('reject_reason', sa.Text(), nullable=True),
    sa.CheckConstraint("order_type IN ('LIMIT', 'MARKET', 'STOP_LOSS')", name=op.f('ck_orders_order_type')),
    sa.CheckConstraint("side IN ('BUY', 'SELL')", name=op.f('ck_orders_side')),
    sa.CheckConstraint("status IN ('PENDING', 'FILLED', 'CANCELLED', 'REJECTED')", name=op.f('ck_orders_status')),
    sa.CheckConstraint('quantity > 0', name=op.f('ck_orders_quantity_positive')),
    sa.ForeignKeyConstraint(['position_id'], ['positions.id'], name=op.f('fk_orders_position_id_positions')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_orders'))
    )
    with op.batch_alter_table('orders', schema=None) as batch_op:
        batch_op.create_index('ix_orders_status_placed_at', ['status', 'placed_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_orders_symbol'), ['symbol'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('orders', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_orders_symbol'))
        batch_op.drop_index('ix_orders_status_placed_at')

    op.drop_table('orders')
    with op.batch_alter_table('config_change_requests', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_config_change_requests_key'))

    op.drop_table('config_change_requests')
    with op.batch_alter_table('trades', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_trades_symbol'))
        batch_op.drop_index(batch_op.f('ix_trades_position_id'))
        batch_op.drop_index(batch_op.f('ix_trades_closed_at'))

    op.drop_table('trades')
    op.drop_table('ticks')
    with op.batch_alter_table('tick_runs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_tick_runs_started_at'))

    op.drop_table('tick_runs')
    op.drop_table('system_state')
    with op.batch_alter_table('positions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_positions_symbol'))

    op.drop_table('positions')
    with op.batch_alter_table('config_registry', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_config_registry_group_name'))

    op.drop_table('config_registry')
    op.drop_table('candles_5m')
    op.drop_table('candles_1m')
    with op.batch_alter_table('audit_log', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_audit_log_ts'))
        batch_op.drop_index(batch_op.f('ix_audit_log_action'))

    op.drop_table('audit_log')
