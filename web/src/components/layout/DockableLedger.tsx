import { useState } from 'react';
import { Icon } from '../common/Icon';
import type { Position, Order, ReconciliationSummary } from '../../types/api';
import './DockableLedger.css';

interface DockableLedgerProps {
  positions?: Position[];
  orders?: Order[];
  reconciliation?: ReconciliationSummary;
  onSquareOff?: (id: string) => void;
  onFlattenAll?: () => void;
  onSelectSymbol?: (symbol: string) => void;
}

type LedgerTab = 'positions' | 'orders' | 'reconcile';

export function DockableLedger({
  positions = [],
  orders = [],
  reconciliation,
  onSquareOff,
  onFlattenAll,
  onSelectSymbol,
}: DockableLedgerProps) {
  const [isExpanded, setIsExpanded] = useState<boolean>(() =>
    typeof window !== 'undefined' ? window.innerWidth > 768 : true
  );
  const [activeTab, setActiveTab] = useState<LedgerTab>('positions');

  const openPositionsCount = positions.length;
  const workingOrdersCount = orders.filter((o) => o.status === 'PENDING').length;
  const isReconciled = reconciliation?.status === 'IN_SYNC' || !reconciliation?.mismatch_count;

  return (
    <div className={`v-ledger ${isExpanded ? 'is-expanded' : 'is-collapsed'}`}>
      {/* Ledger Header Bar */}
      <div className="v-ledger__header">
        <div className="v-ledger__tabs font-mono">
          <button
            type="button"
            className={`v-ledger__tab ${activeTab === 'positions' ? 'is-active' : ''}`}
            onClick={() => {
              setActiveTab('positions');
              if (!isExpanded) setIsExpanded(true);
            }}
          >
            <span>POSITIONS</span>
            <span className="v-ledger__tab-badge tnum">{openPositionsCount}</span>
          </button>

          <button
            type="button"
            className={`v-ledger__tab ${activeTab === 'orders' ? 'is-active' : ''}`}
            onClick={() => {
              setActiveTab('orders');
              if (!isExpanded) setIsExpanded(true);
            }}
          >
            <span>ORDERS</span>
            <span className="v-ledger__tab-badge tnum">{workingOrdersCount}</span>
          </button>

          <button
            type="button"
            className={`v-ledger__tab ${activeTab === 'reconcile' ? 'is-active' : ''}`}
            onClick={() => {
              setActiveTab('reconcile');
              if (!isExpanded) setIsExpanded(true);
            }}
          >
            <span className={`v-ledger__dot ${isReconciled ? 'is-green' : 'is-red'}`} />
            <span>3-WAY RECONCILE</span>
            <span className={`v-ledger__tab-badge tnum ${isReconciled ? 'is-green' : 'is-red'}`}>
              {isReconciled ? 'IN SYNC' : 'MISMATCH'}
            </span>
          </button>
        </div>

        <div className="v-ledger__actions">
          {openPositionsCount > 0 && onFlattenAll && (
            <button
              type="button"
              className="v-ledger__flatten-btn font-mono"
              onClick={onFlattenAll}
              title="Emergency Flatten: Square off all open positions"
            >
              <Icon name="flatten" size={11} />
              <span>FLATTEN ALL</span>
            </button>
          )}

          <button
            type="button"
            className="v-ledger__toggle-btn"
            onClick={() => setIsExpanded(!isExpanded)}
            title={isExpanded ? 'Collapse Ledger' : 'Expand Ledger'}
          >
            <Icon name={isExpanded ? 'chevron-down' : 'chevron-up'} size={14} />
          </button>
        </div>
      </div>

      {/* Expanded Table Content */}
      {isExpanded && (
        <div className="v-ledger__body">
          {activeTab === 'positions' && (
            <div className="v-ledger__table-wrapper">
              <table className="v-ledger__table font-mono">
                <thead>
                  <tr>
                    <th>SYMBOL</th>
                    <th>SIDE</th>
                    <th className="text-right">QTY</th>
                    <th className="text-right">ENTRY</th>
                    <th className="text-right">LTP</th>
                    <th className="text-right">STOP</th>
                    <th className="text-right">TARGET</th>
                    <th className="text-right">UNREALIZED P&amp;L</th>
                    <th className="text-right">R-MULTIPLE</th>
                    <th className="text-center">ACTION</th>
                  </tr>
                </thead>
                <tbody>
                  {positions.map((p) => {
                    const isGain = (p.unrealized_pnl_paise ?? 0) >= 0;
                    const entry = parseFloat(p.entry_price);
                    const current = parseFloat(p.current_price);
                    const stop = p.stop_loss ? parseFloat(p.stop_loss) : 0;
                    const risk = Math.abs(entry - stop);

                    let rMultFormatted = '—';
                    if (stop > 0 && risk > 0 && !isNaN(entry) && !isNaN(current)) {
                      const pnlPerShare = p.side === 'BUY' ? (current - entry) : (entry - current);
                      const rVal = pnlPerShare / risk;
                      rMultFormatted = (rVal >= 0 ? `+${rVal.toFixed(2)}` : rVal.toFixed(2)) + 'R';
                    } else if (p.unrealized_pnl_pct !== undefined) {
                      rMultFormatted = isGain ? `+${p.unrealized_pnl_pct.toFixed(2)}%` : `${p.unrealized_pnl_pct.toFixed(2)}%`;
                    }

                    return (
                      <tr
                        key={p.id}
                        onClick={() => onSelectSymbol?.(p.symbol)}
                        className="cursor-pointer hover:bg-[var(--bg-surface-hover)]"
                      >
                        <td className="font-bold text-main">{p.symbol}</td>
                        <td className={p.side === 'BUY' ? 'text-gain font-semibold' : 'text-loss font-semibold'}>
                          {p.side}
                        </td>
                        <td className="text-right tnum">{p.quantity}</td>
                        <td className="text-right tnum">₹{p.entry_price}</td>
                        <td className="text-right tnum font-bold text-main">₹{p.current_price}</td>
                        <td className="text-right tnum text-loss">₹{p.stop_loss || '—'}</td>
                        <td className="text-right tnum text-gain">₹{p.target || '—'}</td>
                        <td className={`text-right tnum font-bold ${isGain ? 'text-gain' : 'text-loss'}`}>
                          {isGain ? '+' : ''}₹{(p.unrealized_pnl_paise / 100).toFixed(2)}
                        </td>
                        <td className={`text-right tnum font-bold ${isGain ? 'text-gain' : 'text-loss'}`}>
                          {rMultFormatted}
                        </td>
                        <td className="text-center" onClick={(e) => e.stopPropagation()}>
                          <button
                            type="button"
                            className="v-ledger__btn-square"
                            onClick={() => onSquareOff?.(p.id)}
                          >
                            EXIT
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                  {positions.length === 0 && (
                    <tr>
                      <td colSpan={10} className="v-ledger__empty">
                        No active open positions. Bot in listening / scan mode.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}

          {activeTab === 'orders' && (
            <div className="v-ledger__table-wrapper">
              <table className="v-ledger__table font-mono">
                <thead>
                  <tr>
                    <th>ORDER ID</th>
                    <th>SYMBOL</th>
                    <th>SIDE</th>
                    <th>TYPE</th>
                    <th className="text-right">QTY</th>
                    <th className="text-right">PRICE</th>
                    <th className="text-right">PLACED AT</th>
                    <th>STATUS</th>
                  </tr>
                </thead>
                <tbody>
                  {orders.map((o) => (
                    <tr key={o.id}>
                      <td className="text-sub">{o.id}</td>
                      <td className="font-bold text-main">{o.symbol}</td>
                      <td className={o.side === 'BUY' ? 'text-gain' : 'text-loss'}>{o.side}</td>
                      <td className="text-sub">{o.order_type}</td>
                      <td className="text-right tnum">{o.quantity}</td>
                      <td className="text-right tnum">₹{o.price || 'MKT'}</td>
                      <td className="text-right tnum text-muted">
                        {o.placed_at ? o.placed_at.split('T')[1].slice(0, 8) : '—'} IST
                      </td>
                      <td>
                        <span className="v-ledger__tag font-bold">{o.status}</span>
                      </td>
                    </tr>
                  ))}
                  {orders.length === 0 && (
                    <tr>
                      <td colSpan={8} className="v-ledger__empty">
                        No pending working orders.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}

          {activeTab === 'reconcile' && (
            <div className="v-ledger__table-wrapper">
              <table className="v-ledger__table font-mono">
                <thead>
                  <tr>
                    <th>SYMBOL</th>
                    <th>SIDE</th>
                    <th className="text-right">BOT MEMORY</th>
                    <th className="text-right">POSTGRES DB</th>
                    <th className="text-right">UPSTOX OMS</th>
                    <th className="text-right">DELTA</th>
                    <th className="text-center">STATUS</th>
                    <th className="text-right">LAST AUDIT</th>
                  </tr>
                </thead>
                <tbody>
                  {reconciliation?.records.map((r) => (
                    <tr key={r.symbol}>
                      <td className="font-bold text-main">{r.symbol}</td>
                      <td className={r.side === 'BUY' ? 'text-gain' : 'text-loss'}>{r.side}</td>
                      <td className="text-right tnum">{r.bot_qty}</td>
                      <td className="text-right tnum">{r.db_ledger_qty}</td>
                      <td className="text-right tnum">{r.broker_oms_qty}</td>
                      <td className="text-right tnum font-bold text-gain">
                        {r.discrepancy_qty === 0 ? '0 (MATCH)' : `${r.discrepancy_qty} MISMATCH`}
                      </td>
                      <td className="text-center">
                        <span className="v-ledger__tag v-ledger__tag--green font-bold">
                          {r.status}
                        </span>
                      </td>
                      <td className="text-right tnum text-muted">
                        {r.last_synced_at.includes('T') ? r.last_synced_at.split('T')[1].slice(0, 8) : r.last_synced_at} IST
                      </td>
                    </tr>
                  ))}
                  {(!reconciliation || reconciliation.records.length === 0) && (
                    <tr>
                      <td colSpan={8} className="v-ledger__empty">
                        No reconciliation records logged.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
