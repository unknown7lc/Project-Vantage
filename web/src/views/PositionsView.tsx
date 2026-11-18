import { useState } from 'react';
import { DenseTable, type Column } from '../components/common/DenseTable';
import { Badge } from '../components/common/Badge';
import { PnlDisplay } from '../components/common/PnlDisplay';
import type { Position, Order, ClosedPosition, PortfolioSummary } from '../types/api';
import { isMockApiMode } from '../utils/operatorAuth';
import './PositionsView.css';

interface PositionsViewProps {
  positions?: Position[];
  orders?: Order[];
  tradeHistory?: ClosedPosition[];
  portfolio?: PortfolioSummary;
  onUpdatePositions?: (positions: Position[]) => void;
  onUpdateOrders?: (orders: Order[]) => void;
  onUpdateTradeHistory?: (trades: ClosedPosition[]) => void;
  onFlattenAll?: () => void;
  canMutate?: () => boolean;
  onRequestConfirm?: (opts: {
    title: string;
    message: string;
    confirmLabel?: string;
    onConfirm: () => void;
  }) => void;
}

type TabType = 'positions' | 'working_orders' | 'order_history' | 'closed_trades';

const NIFTY_UNIVERSE = [
  { symbol: 'RELIANCE', name: 'Reliance Industries', ltp: 2945.10 },
  { symbol: 'INFY', name: 'Infosys Limited', ltp: 1858.20 },
  { symbol: 'TCS', name: 'Tata Consultancy Services', ltp: 4142.60 },
  { symbol: 'HDFCBANK', name: 'HDFC Bank Ltd', ltp: 1722.00 },
  { symbol: 'ICICIBANK', name: 'ICICI Bank Ltd', ltp: 1254.50 },
  { symbol: 'TATAMOTORS', name: 'Tata Motors Ltd', ltp: 1004.80 },
  { symbol: 'SBIN', name: 'State Bank of India', ltp: 804.50 },
  { symbol: 'LT', name: 'Larsen & Toubro Ltd', ltp: 3685.00 },
];

export function PositionsView({
  positions = [],
  orders = [],
  tradeHistory = [],
  portfolio,
  onUpdatePositions,
  onUpdateOrders,
  onUpdateTradeHistory,
  onFlattenAll,
  canMutate,
  onRequestConfirm,
}: PositionsViewProps) {
  const isMock = isMockApiMode();
  const [activeTab, setActiveTab] = useState<TabType>('positions');
  const [search, setSearch] = useState('');
  const [toast, setToast] = useState<string | null>(null);

  // Flatten confirmation state
  const [flattenArmed, setFlattenArmed] = useState(false);

  // Square-off confirmation modal state
  const [squareOffTarget, setSquareOffTarget] = useState<Position | null>(null);

  // New Order modal state
  const [showOrderModal, setShowOrderModal] = useState(false);
  const [orderSymbol, setOrderSymbol] = useState(NIFTY_UNIVERSE[0].symbol);
  const [orderSide, setOrderSide] = useState<'BUY' | 'SELL'>('BUY');
  const [orderType, setOrderType] = useState<'LIMIT' | 'MARKET'>('LIMIT');
  const [orderQty, setOrderQty] = useState(25);
  const [orderPrice, setOrderPrice] = useState(NIFTY_UNIVERSE[0].ltp.toFixed(2));
  const [orderStopLoss, setOrderStopLoss] = useState((NIFTY_UNIVERSE[0].ltp * 0.985).toFixed(2));
  const [orderTarget, setOrderTarget] = useState((NIFTY_UNIVERSE[0].ltp * 1.025).toFixed(2));
  const [orderError, setOrderError] = useState<string | null>(null);

  // Compute dynamic capital and live KPIs
  const initialCapPaise = portfolio?.initial_capital_paise ?? (isMock ? 100000000 : 0);
  const totalUnrealizedPaise = positions.reduce((acc, p) => acc + p.unrealized_pnl_paise, 0);
  const totalRealizedPaise = tradeHistory.reduce((acc, t) => acc + t.realized_pnl_paise, 0);
  const netDayPnLPaise = totalUnrealizedPaise + totalRealizedPaise;

  const winTrades = tradeHistory.filter((t) => t.realized_pnl_paise > 0).length;
  const totalClosed = tradeHistory.length;
  const winRatePct = totalClosed > 0 ? (winTrades / totalClosed) * 100 : 0;
  const avgRMultiple = totalClosed > 0
    ? tradeHistory.reduce((acc, t) => acc + t.r_multiple, 0) / totalClosed
    : 0;

  const workingOrders = orders.filter((o) => o.status === 'PENDING');

  // Handlers
  const handleFlattenAll = () => {
    if (canMutate && !canMutate()) return;
    if (!flattenArmed) {
      setFlattenArmed(true);
      setTimeout(() => setFlattenArmed(false), 5000);
    } else {
      setFlattenArmed(false);
      // Close all positions into trade history
      const now = new Date().toISOString();
      const newlyClosed: ClosedPosition[] = positions.map((p) => ({
        id: `trade_${Date.now()}_${p.symbol.toLowerCase()}`,
        symbol: p.symbol,
        side: p.side,
        quantity: p.quantity,
        entry_price: p.entry_price,
        exit_price: p.current_price,
        realized_pnl_paise: p.unrealized_pnl_paise,
        realized_pnl_pct: p.unrealized_pnl_pct,
        strategy: p.strategy,
        opened_at: p.opened_at,
        closed_at: now,
        exit_reason: 'MANUAL_SQUAREOFF',
        r_multiple: p.unrealized_pnl_paise >= 0 ? 1.0 : -1.0,
      }));

      const updatedHistory = [...newlyClosed, ...tradeHistory];
      onUpdatePositions?.([]);
      onUpdateTradeHistory?.(updatedHistory);
      onFlattenAll?.();
      setToast(`FLATTEN COMPLETE: Closed all ${positions.length} active positions at market price.`);
      setTimeout(() => setToast(null), 5000);
    }
  };

  const confirmSquareOff = () => {
    if (canMutate && !canMutate()) {
      setSquareOffTarget(null);
      return;
    }
    if (!squareOffTarget) return;
    const p = squareOffTarget;
    const now = new Date().toISOString();
    const closed: ClosedPosition = {
      id: `trade_${Date.now()}_${p.symbol.toLowerCase()}`,
      symbol: p.symbol,
      side: p.side,
      quantity: p.quantity,
      entry_price: p.entry_price,
      exit_price: p.current_price,
      realized_pnl_paise: p.unrealized_pnl_paise,
      realized_pnl_pct: p.unrealized_pnl_pct,
      strategy: p.strategy,
      opened_at: p.opened_at,
      closed_at: now,
      exit_reason: 'MANUAL_SQUAREOFF',
      r_multiple: p.unrealized_pnl_paise >= 0 ? 1.2 : -0.8,
    };

    const updatedHistory = [closed, ...tradeHistory];
    const updatedPositions = positions.filter((item) => item.id !== p.id);
    onUpdatePositions?.(updatedPositions);
    onUpdateTradeHistory?.(updatedHistory);
    setSquareOffTarget(null);
    setToast(`Position ${p.symbol} squared off at ₹${p.current_price}. Booked PnL: ₹${(p.unrealized_pnl_paise / 100).toFixed(2)}.`);
    setTimeout(() => setToast(null), 5000);
  };

  const handleCancelOrder = (orderId: string) => {
    if (canMutate && !canMutate()) return;
    const exec = () => {
      const updatedOrders = orders.map((o) =>
        o.id === orderId ? { ...o, status: 'CANCELLED' as const } : o
      );
      onUpdateOrders?.(updatedOrders);
      setToast(`Order ${orderId} cancelled.`);
      setTimeout(() => setToast(null), 5000);
    };
    if (onRequestConfirm) {
      onRequestConfirm({
        title: 'Cancel Working Order',
        message: `Cancel pending order ${orderId}?`,
        confirmLabel: 'Cancel Order',
        onConfirm: exec,
      });
    } else {
      exec();
    }
  };

  const handlePlaceOrder = (e: React.FormEvent) => {
    e.preventDefault();
    if (canMutate && !canMutate()) return;
    if (!Number.isInteger(orderQty) || orderQty <= 0 || orderQty > 100000) {
      setOrderError('Quantity must be a positive whole number (1–100,000).');
      return;
    }
    const selectedStock = NIFTY_UNIVERSE.find((s) => s.symbol === orderSymbol);
    const ltp = selectedStock ? selectedStock.ltp.toFixed(2) : orderPrice;
    const effPrice = orderType === 'MARKET' ? parseFloat(ltp) : parseFloat(orderPrice);
    const sl = parseFloat(orderStopLoss);
    const tgt = parseFloat(orderTarget);

    if (isNaN(effPrice) || effPrice <= 0) {
      setOrderError('Order price must be a valid positive number.');
      return;
    }

    // Tick size validation: NSE 0.05 step
    const isTickAligned = (val: number) => Math.abs(Math.round(val * 100) % 5) === 0;
    if (orderType === 'LIMIT' && !isTickAligned(effPrice)) {
      setOrderError(`Order price ₹${effPrice.toFixed(2)} must align to NSE tick size (₹0.05). Suggested: ₹${(Math.round(effPrice * 20) / 20).toFixed(2)}`);
      return;
    }
    if (!isNaN(sl) && sl > 0 && !isTickAligned(sl)) {
      setOrderError(`Stop Loss ₹${sl.toFixed(2)} must align to NSE tick size (₹0.05). Suggested: ₹${(Math.round(sl * 20) / 20).toFixed(2)}`);
      return;
    }
    if (!isNaN(tgt) && tgt > 0 && !isTickAligned(tgt)) {
      setOrderError(`Target ₹${tgt.toFixed(2)} must align to NSE tick size (₹0.05). Suggested: ₹${(Math.round(tgt * 20) / 20).toFixed(2)}`);
      return;
    }

    // Direction sanity checks
    if (orderSide === 'BUY') {
      if (!isNaN(sl) && sl >= effPrice) {
        setOrderError(`Invalid BUY Stop Loss: Stop loss (₹${sl.toFixed(2)}) must be below entry price (₹${effPrice.toFixed(2)}).`);
        return;
      }
      if (!isNaN(tgt) && tgt <= effPrice) {
        setOrderError(`Invalid BUY Target: Target (₹${tgt.toFixed(2)}) must be above entry price (₹${effPrice.toFixed(2)}).`);
        return;
      }
    } else {
      // SELL (Short)
      if (!isNaN(sl) && sl <= effPrice) {
        setOrderError(`Invalid SELL Stop Loss: Stop loss (₹${sl.toFixed(2)}) must be above entry price (₹${effPrice.toFixed(2)}).`);
        return;
      }
      if (!isNaN(tgt) && tgt >= effPrice) {
        setOrderError(`Invalid SELL Target: Target (₹${tgt.toFixed(2)}) must be below entry price (₹${effPrice.toFixed(2)}).`);
        return;
      }
    }

    setOrderError(null);
    const now = new Date().toISOString();

    if (orderType === 'MARKET') {
      // Direct fill as position
      const newPos: Position = {
        id: `pos_${orderSymbol.toLowerCase()}_${Date.now().toString().slice(-4)}`,
        symbol: orderSymbol,
        side: orderSide,
        quantity: orderQty,
        entry_price: ltp,
        current_price: ltp,
        unrealized_pnl_paise: 0,
        unrealized_pnl_pct: 0,
        stop_loss: orderStopLoss,
        target: orderTarget,
        strategy: 'manual_discretionary',
        opened_at: now,
      };

      const filledOrder: Order = {
        id: `ord_${orderSymbol.toLowerCase()}_${Date.now().toString().slice(-4)}`,
        symbol: orderSymbol,
        side: orderSide,
        order_type: 'MARKET',
        quantity: orderQty,
        price: ltp,
        status: 'FILLED',
        strategy: 'manual_discretionary',
        placed_at: now,
        filled_at: now,
        filled_price: ltp,
        slippage_bps: 1.0,
      };

      const updatedPos = [newPos, ...positions];
      const updatedOrders = [filledOrder, ...orders];
      onUpdatePositions?.(updatedPos);
      onUpdateOrders?.(updatedOrders);
      setShowOrderModal(false);
      setToast(`Paper Order Filled: ${orderSide} ${orderQty} ${orderSymbol} @ ₹${ltp}`);
    } else {
      // Add as working limit order
      const newOrder: Order = {
        id: `ord_${orderSymbol.toLowerCase()}_${Date.now().toString().slice(-4)}`,
        symbol: orderSymbol,
        side: orderSide,
        order_type: 'LIMIT',
        quantity: orderQty,
        price: orderPrice,
        trigger_price: null,
        status: 'PENDING',
        strategy: 'manual_discretionary',
        placed_at: now,
      };

      const updatedOrders = [newOrder, ...orders];
      onUpdateOrders?.(updatedOrders);
      setShowOrderModal(false);
      setActiveTab('working_orders');
      setToast(`Paper Limit Order Placed: ${orderSide} ${orderQty} ${orderSymbol} @ ₹${orderPrice}`);
    }
    setTimeout(() => setToast(null), 5000);
  };

  // Filter datasets
  const q = search.toLowerCase();

  const filteredPositions = positions.filter(
    (p) => p.symbol.toLowerCase().includes(q) || p.strategy.toLowerCase().includes(q)
  );

  const filteredWorkingOrders = workingOrders.filter(
    (o) => o.symbol.toLowerCase().includes(q) || o.id.toLowerCase().includes(q) || o.strategy.toLowerCase().includes(q)
  );

  const filteredOrderHistory = orders.filter(
    (o) => o.symbol.toLowerCase().includes(q) || o.id.toLowerCase().includes(q) || o.strategy.toLowerCase().includes(q)
  );

  const filteredTradeHistory = tradeHistory.filter(
    (t) => t.symbol.toLowerCase().includes(q) || t.id.toLowerCase().includes(q) || t.strategy.toLowerCase().includes(q)
  );

  // Table Columns Definitions
  const positionColumns: Column<Position>[] = [
    {
      key: 'symbol',
      header: 'Symbol',
      sortable: true,
      tooltip: 'NSE Instrument Ticker',
      render: (p) => (
        <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
          <strong className="tnum">{p.symbol}</strong>
          <span style={{ fontSize: '9px', color: 'var(--text-muted)', border: '1px solid var(--border-subtle)', padding: '1px 3px' }}>NSE</span>
        </div>
      ),
    },
    {
      key: 'side',
      header: 'Side',
      sortable: true,
      render: (p) => (
        <Badge variant={p.side === 'BUY' ? 'buy' : 'sell'}>
          {p.side}
        </Badge>
      ),
    },
    {
      key: 'quantity',
      header: 'Qty',
      align: 'right',
      sortable: true,
      tooltip: 'Active share quantity in open position',
      render: (p) => <span className="tnum">{p.quantity}</span>,
    },
    {
      key: 'entry_price',
      header: 'Entry (₹)',
      align: 'right',
      sortable: true,
      sortValue: (p) => parseFloat(p.entry_price),
      tooltip: 'Volume-weighted average entry execution price',
      render: (p) => <span className="tnum">{p.entry_price}</span>,
    },
    {
      key: 'current_price',
      header: 'LTP (₹)',
      align: 'right',
      sortable: true,
      sortValue: (p) => parseFloat(p.current_price),
      tooltip: 'Last Traded Price (LTP) from real-time market ticks',
      render: (p) => <span className="tnum" style={{ fontWeight: 600 }}>{p.current_price}</span>,
    },
    {
      key: 'pnl',
      header: 'Unrealised PnL',
      align: 'right',
      sortable: true,
      sortValue: (p) => p.unrealized_pnl_paise,
      tooltip: 'Unrealized profit/loss in Indian Rupee paise and equity percentage',
      render: (p) => (
        <PnlDisplay paise={p.unrealized_pnl_paise} pct={p.unrealized_pnl_pct} />
      ),
    },
    {
      key: 'stop_loss',
      header: 'Stop Loss',
      align: 'right',
      tooltip: 'Protective exit stop price',
      render: (p) => <span className="tnum" style={{ color: 'var(--loss)' }}>{p.stop_loss}</span>,
    },
    {
      key: 'target',
      header: 'Target',
      align: 'right',
      tooltip: 'Profit target exit price',
      render: (p) => <span className="tnum" style={{ color: 'var(--gain)' }}>{p.target}</span>,
    },
    {
      key: 'strategy',
      header: 'Strategy',
      render: (p) => <Badge variant="strategy">{p.strategy}</Badge>,
    },
    {
      key: 'opened_at',
      header: 'Opened (IST)',
      align: 'right',
      render: (p) => {
        const d = new Date(p.opened_at);
        return <span className="tnum" style={{ color: 'var(--text-muted)' }}>{d.toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false })}</span>;
      },
    },
    {
      key: 'action',
      header: 'Action',
      align: 'center',
      render: (p) => (
        <button
          type="button"
          onClick={() => setSquareOffTarget(p)}
          className="v-btn-squareoff"
        >
          SQUARE OFF
        </button>
      ),
    },
  ];

  const workingOrderColumns: Column<Order>[] = [
    {
      key: 'id',
      header: 'Order ID',
      width: '110px',
      render: (o) => <span className="tnum" style={{ color: 'var(--text-muted)' }}>{o.id}</span>,
    },
    {
      key: 'symbol',
      header: 'Symbol',
      render: (o) => <strong className="tnum">{o.symbol}</strong>,
    },
    {
      key: 'side',
      header: 'Side',
      render: (o) => <Badge variant={o.side === 'BUY' ? 'buy' : 'sell'}>{o.side}</Badge>,
    },
    {
      key: 'order_type',
      header: 'Type',
      render: (o) => <span className="tnum" style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>{o.order_type}</span>,
    },
    {
      key: 'quantity',
      header: 'Qty',
      align: 'right',
      render: (o) => <span className="tnum">{o.quantity}</span>,
    },
    {
      key: 'price',
      header: 'Limit (₹)',
      align: 'right',
      render: (o) => <span className="tnum" style={{ fontWeight: 600 }}>{o.price}</span>,
    },
    {
      key: 'trigger_price',
      header: 'Trigger (₹)',
      align: 'right',
      render: (o) => <span className="tnum" style={{ color: 'var(--text-muted)' }}>{o.trigger_price ?? '—'}</span>,
    },
    {
      key: 'status',
      header: 'Status',
      align: 'center',
      render: (o) => <Badge variant="warning">{o.status}</Badge>,
    },
    {
      key: 'strategy',
      header: 'Strategy',
      render: (o) => <Badge variant="strategy">{o.strategy}</Badge>,
    },
    {
      key: 'placed_at',
      header: 'Placed (IST)',
      align: 'right',
      render: (o) => {
        const d = new Date(o.placed_at);
        return <span className="tnum" style={{ color: 'var(--text-muted)' }}>{d.toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false })}</span>;
      },
    },
    {
      key: 'action',
      header: 'Action',
      align: 'center',
      render: (o) => (
        <button
          type="button"
          onClick={() => handleCancelOrder(o.id)}
          className="v-btn-cancel-order"
        >
          CANCEL
        </button>
      ),
    },
  ];

  const orderHistoryColumns: Column<Order>[] = [
    {
      key: 'id',
      header: 'Order ID',
      width: '110px',
      render: (o) => <span className="tnum" style={{ color: 'var(--text-muted)' }}>{o.id}</span>,
    },
    {
      key: 'symbol',
      header: 'Symbol',
      render: (o) => <strong className="tnum">{o.symbol}</strong>,
    },
    {
      key: 'side',
      header: 'Side',
      render: (o) => <Badge variant={o.side === 'BUY' ? 'buy' : 'sell'}>{o.side}</Badge>,
    },
    {
      key: 'order_type',
      header: 'Type',
      render: (o) => <span className="tnum" style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>{o.order_type}</span>,
    },
    {
      key: 'quantity',
      header: 'Qty',
      align: 'right',
      render: (o) => <span className="tnum">{o.quantity}</span>,
    },
    {
      key: 'price',
      header: 'Req Price',
      align: 'right',
      render: (o) => <span className="tnum">{o.price}</span>,
    },
    {
      key: 'filled_price',
      header: 'Fill Price',
      align: 'right',
      render: (o) => <span className="tnum" style={{ fontWeight: 600 }}>{o.filled_price ?? '—'}</span>,
    },
    {
      key: 'slippage',
      header: 'Slippage',
      align: 'right',
      render: (o) => (
        <span className="tnum" style={{ color: 'var(--text-muted)' }}>
          {o.slippage_bps !== null && o.slippage_bps !== undefined ? `${o.slippage_bps} bps` : '—'}
        </span>
      ),
    },
    {
      key: 'status',
      header: 'Status',
      align: 'center',
      render: (o) => {
        let variant: 'approved' | 'warning' | 'rejected' | 'neutral' = 'neutral';
        if (o.status === 'FILLED') variant = 'approved';
        else if (o.status === 'PENDING') variant = 'warning';
        else if (o.status === 'REJECTED') variant = 'rejected';
        return <Badge variant={variant}>{o.status}</Badge>;
      },
    },
    {
      key: 'placed_at',
      header: 'Timestamp (IST)',
      align: 'right',
      render: (o) => {
        const d = new Date(o.placed_at);
        return <span className="tnum" style={{ color: 'var(--text-muted)' }}>{d.toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false })}</span>;
      },
    },
  ];

  const tradeHistoryColumns: Column<ClosedPosition>[] = [
    {
      key: 'id',
      header: 'Trade ID',
      width: '110px',
      render: (t) => <span className="tnum" style={{ color: 'var(--text-muted)' }}>{t.id}</span>,
    },
    {
      key: 'symbol',
      header: 'Symbol',
      sortable: true,
      render: (t) => <strong className="tnum">{t.symbol}</strong>,
    },
    {
      key: 'side',
      header: 'Side',
      sortable: true,
      render: (t) => <Badge variant={t.side === 'BUY' ? 'buy' : 'sell'}>{t.side}</Badge>,
    },
    {
      key: 'quantity',
      header: 'Qty',
      align: 'right',
      sortable: true,
      render: (t) => <span className="tnum">{t.quantity}</span>,
    },
    {
      key: 'entry_price',
      header: 'Entry (₹)',
      align: 'right',
      sortable: true,
      sortValue: (t) => parseFloat(t.entry_price),
      render: (t) => <span className="tnum">{t.entry_price}</span>,
    },
    {
      key: 'exit_price',
      header: 'Exit (₹)',
      align: 'right',
      sortable: true,
      sortValue: (t) => parseFloat(t.exit_price),
      render: (t) => <span className="tnum" style={{ fontWeight: 600 }}>{t.exit_price}</span>,
    },
    {
      key: 'realized_pnl',
      header: 'Realised PnL',
      align: 'right',
      sortable: true,
      sortValue: (t) => t.realized_pnl_paise,
      tooltip: 'Net closed profit or loss net of simulated brokerage and transaction taxes',
      render: (t) => <PnlDisplay paise={t.realized_pnl_paise} pct={t.realized_pnl_pct} />,
    },
    {
      key: 'r_multiple',
      header: 'R-Mult',
      align: 'right',
      sortable: true,
      sortValue: (t) => t.r_multiple,
      tooltip: 'Risk Multiple: Realized profit or loss divided by initial stop-loss risk (R)',
      render: (t) => (
        <span
          className="tnum"
          style={{
            fontWeight: 700,
            color: t.r_multiple >= 0 ? 'var(--gain)' : 'var(--loss)',
          }}
        >
          {t.r_multiple >= 0 ? `+${t.r_multiple.toFixed(1)}R` : `${t.r_multiple.toFixed(1)}R`}
        </span>
      ),
    },
    {
      key: 'exit_reason',
      header: 'Exit Reason',
      align: 'center',
      tooltip: 'The automated rule or trigger that closed this position',
      render: (t) => {
        let variant: 'approved' | 'rejected' | 'warning' | 'neutral' = 'neutral';
        if (t.exit_reason === 'TARGET_HIT') variant = 'approved';
        else if (t.exit_reason === 'STOP_LOSS') variant = 'rejected';
        else if (t.exit_reason === 'MANUAL_SQUAREOFF') variant = 'warning';
        return <Badge variant={variant}>{t.exit_reason}</Badge>;
      },
    },
    {
      key: 'closed_at',
      header: 'Closed (IST)',
      align: 'right',
      render: (t) => {
        const d = new Date(t.closed_at);
        return <span className="tnum" style={{ color: 'var(--text-muted)' }}>{d.toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false })}</span>;
      },
    },
  ];

  return (
    <div className="v-positions-view">
      {/* Top Notification Toast */}
      {toast && (
        <div className="v-pos-toast">
          <span>{toast}</span>
          <button
            type="button"
            onClick={() => setToast(null)}
            style={{ background: 'transparent', border: 'none', color: 'var(--text-muted)', cursor: 'pointer' }}
          >
            ✕
          </button>
        </div>
      )}

      {/* Institutional Top KPI Summary Grid */}
      <div className="v-pos-kpi-grid">
        <div className="v-pos-kpi-card">
          <span className="v-pos-kpi-label">Unrealised PnL (Open)</span>
          <div className="v-pos-kpi-val">
            <PnlDisplay paise={totalUnrealizedPaise} pct={(totalUnrealizedPaise / initialCapPaise) * 100} />
          </div>
          <span className="v-pos-kpi-sub tnum">{positions.length} Active Positions</span>
        </div>

        <div className="v-pos-kpi-card">
          <span className="v-pos-kpi-label">Realised PnL (Closed)</span>
          <div className="v-pos-kpi-val">
            <PnlDisplay paise={totalRealizedPaise} pct={(totalRealizedPaise / initialCapPaise) * 100} />
          </div>
          <span className="v-pos-kpi-sub tnum">{tradeHistory.length} Round-Trips Today</span>
        </div>

        <div className="v-pos-kpi-card">
          <span className="v-pos-kpi-label">Net Day PnL</span>
          <div className="v-pos-kpi-val">
            <PnlDisplay paise={netDayPnLPaise} pct={(netDayPnLPaise / initialCapPaise) * 100} />
          </div>
          <span className="v-pos-kpi-sub tnum">
            {portfolio ? `Margin: ₹${(portfolio.available_margin_paise / 100).toLocaleString('en-IN')}` : 'Paper Mode'}
          </span>
        </div>

        <div className="v-pos-kpi-card">
          <span className="v-pos-kpi-label">Win Rate &amp; Expectancy</span>
          <div className="v-pos-kpi-val tnum" style={{ color: winRatePct >= 50 ? 'var(--gain)' : 'var(--loss)' }}>
            {winRatePct.toFixed(1)}%
          </div>
          <span className="v-pos-kpi-sub tnum">
            {winTrades}W - {totalClosed - winTrades}L · Avg {avgRMultiple >= 0 ? `+${avgRMultiple.toFixed(2)}R` : `${avgRMultiple.toFixed(2)}R`}
          </span>
        </div>

        <div className="v-pos-kpi-card">
          <span className="v-pos-kpi-label">Working Limit Orders</span>
          <div className="v-pos-kpi-val tnum" style={{ color: workingOrders.length > 0 ? 'var(--accent)' : 'var(--text-muted)' }}>
            {workingOrders.length}
          </div>
          <span className="v-pos-kpi-sub tnum">Awaiting Price Triggers</span>
        </div>
      </div>

      {/* Control Bar: Subtabs & Desk Actions */}
      <div className="v-pos-controls-bar">
        <div className="v-pos-tabs-group">
          <button
            type="button"
            className={`v-pos-tab-btn ${activeTab === 'positions' ? 'is-active' : ''}`}
            onClick={() => setActiveTab('positions')}
          >
            <span>Open Positions</span>
            <span className="v-pos-tab-count tnum">{positions.length}</span>
          </button>

          <button
            type="button"
            className={`v-pos-tab-btn ${activeTab === 'working_orders' ? 'is-active' : ''}`}
            onClick={() => setActiveTab('working_orders')}
          >
            <span>Working Orders</span>
            <span className="v-pos-tab-count tnum">{workingOrders.length}</span>
          </button>

          <button
            type="button"
            className={`v-pos-tab-btn ${activeTab === 'order_history' ? 'is-active' : ''}`}
            onClick={() => setActiveTab('order_history')}
          >
            <span>Order History</span>
            <span className="v-pos-tab-count tnum">{orders.length}</span>
          </button>

          <button
            type="button"
            className={`v-pos-tab-btn ${activeTab === 'closed_trades' ? 'is-active' : ''}`}
            onClick={() => setActiveTab('closed_trades')}
          >
            <span>Closed Trades</span>
            <span className="v-pos-tab-count tnum">{tradeHistory.length}</span>
          </button>
        </div>

        <div className="v-pos-actions-group">
          <input
            type="text"
            placeholder="Filter symbol, ID, strategy..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="v-pos-search-input"
          />

          {isMock && (
            <button
              type="button"
              onClick={() => {
                setOrderError(null);
                setShowOrderModal(true);
              }}
              className="v-btn-new-order"
            >
              + NEW PAPER ORDER
            </button>
          )}

          {isMock && positions.length > 0 && (
            <button
              type="button"
              onClick={handleFlattenAll}
              className={`v-btn-flatten-all ${flattenArmed ? 'is-armed' : 'is-idle'}`}
            >
              {flattenArmed ? 'CONFIRM FLATTEN ALL?' : 'FLATTEN ALL'}
            </button>
          )}
        </div>
      </div>

      {/* Main Table Panel */}
      <div className="panel">
        <div className="panel-body" style={{ padding: 0 }}>
          {activeTab === 'positions' && (
            <DenseTable
              columns={positionColumns}
              data={filteredPositions}
              rowKey={(p) => p.id}
              emptyMessage="No active positions open."
            />
          )}

          {activeTab === 'working_orders' && (
            <DenseTable
              columns={workingOrderColumns}
              data={filteredWorkingOrders}
              rowKey={(o) => o.id}
              emptyMessage="No pending working orders."
            />
          )}

          {activeTab === 'order_history' && (
            <DenseTable
              columns={orderHistoryColumns}
              data={filteredOrderHistory}
              rowKey={(o) => o.id}
              emptyMessage="No order history."
            />
          )}

          {activeTab === 'closed_trades' && (
            <DenseTable
              columns={tradeHistoryColumns}
              data={filteredTradeHistory}
              rowKey={(t) => t.id}
              emptyMessage="No closed trades recorded today."
            />
          )}
        </div>
      </div>

      {/* Modal 1: Square-Off Confirmation */}
      {squareOffTarget && (
        <div className="v-pos-modal-overlay" onClick={() => setSquareOffTarget(null)}>
          <div className="v-pos-modal" onClick={(e) => e.stopPropagation()}>
            <div className="v-pos-modal-header">
              <span className="v-pos-modal-title">Confirm Manual Square-Off</span>
              <button
                type="button"
                className="v-pos-modal-close"
                onClick={() => setSquareOffTarget(null)}
              >
                ✕
              </button>
            </div>
            <div className="v-pos-modal-body">
              <p style={{ fontSize: '13px', color: 'var(--text-primary)', lineHeight: 1.5 }}>
                Are you sure you want to square off position <strong>{squareOffTarget.symbol}</strong> at market price?
              </p>
              <div
                style={{
                  backgroundColor: 'var(--bg-app)',
                  border: '1px solid var(--border-subtle)',
                  padding: '10px 12px',
                  borderRadius: '2px',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                }}
              >
                <div>
                  <span style={{ fontSize: '11px', color: 'var(--text-muted)' }}>Quantity: </span>
                  <strong className="tnum">{squareOffTarget.quantity}</strong>
                  <span style={{ fontSize: '11px', color: 'var(--text-muted)', marginLeft: '12px' }}>LTP: </span>
                  <strong className="tnum">₹{squareOffTarget.current_price}</strong>
                </div>
                <div>
                  <PnlDisplay paise={squareOffTarget.unrealized_pnl_paise} pct={squareOffTarget.unrealized_pnl_pct} />
                </div>
              </div>
            </div>
            <div className="v-pos-modal-footer">
              <button
                type="button"
                className="v-btn-modal-cancel"
                onClick={() => setSquareOffTarget(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="v-btn-modal-submit"
                style={{ backgroundColor: 'var(--loss)', borderColor: 'var(--loss)' }}
                onClick={confirmSquareOff}
              >
                Confirm Square-Off
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Modal 2: New Paper Order */}
      {isMock && showOrderModal && (
        <div className="v-pos-modal-overlay" onClick={() => setShowOrderModal(false)}>
          <div className="v-pos-modal" onClick={(e) => e.stopPropagation()}>
            <div className="v-pos-modal-header">
              <span className="v-pos-modal-title">Place Manual Paper Order</span>
              <button
                type="button"
                className="v-pos-modal-close"
                onClick={() => setShowOrderModal(false)}
              >
                ✕
              </button>
            </div>
            <form onSubmit={handlePlaceOrder}>
              <div className="v-pos-modal-body">
                <div className="v-pos-form-field">
                  <label className="v-pos-form-label">Instrument (NSE Universe)</label>
                  <select
                    className="v-pos-form-select"
                    value={orderSymbol}
                    onChange={(e) => {
                      const sym = e.target.value;
                      setOrderSymbol(sym);
                      const s = NIFTY_UNIVERSE.find((x) => x.symbol === sym);
                      if (s) {
                        setOrderPrice(s.ltp.toFixed(2));
                        setOrderStopLoss((s.ltp * 0.985).toFixed(2));
                        setOrderTarget((s.ltp * 1.025).toFixed(2));
                      }
                    }}
                  >
                    {NIFTY_UNIVERSE.map((stock) => (
                      <option key={stock.symbol} value={stock.symbol}>
                        {stock.symbol} - {stock.name} (LTP: ₹{stock.ltp})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="v-pos-form-row">
                  <div className="v-pos-form-field">
                    <label className="v-pos-form-label">Side</label>
                    <select
                      className="v-pos-form-select"
                      value={orderSide}
                      onChange={(e) => setOrderSide(e.target.value as 'BUY' | 'SELL')}
                    >
                      <option value="BUY">BUY (Long)</option>
                      <option value="SELL">SELL (Short)</option>
                    </select>
                  </div>

                  <div className="v-pos-form-field">
                    <label className="v-pos-form-label">Order Type</label>
                    <select
                      className="v-pos-form-select"
                      value={orderType}
                      onChange={(e) => setOrderType(e.target.value as 'LIMIT' | 'MARKET')}
                    >
                      <option value="LIMIT">LIMIT</option>
                      <option value="MARKET">MARKET</option>
                    </select>
                  </div>
                </div>

                <div className="v-pos-form-row">
                  <div className="v-pos-form-field">
                    <label className="v-pos-form-label">Quantity</label>
                    <input
                      type="number"
                      min={1}
                      max={1000}
                      className="v-pos-form-input tnum"
                      value={orderQty}
                      onChange={(e) => setOrderQty(parseInt(e.target.value, 10) || 1)}
                    />
                  </div>

                  <div className="v-pos-form-field">
                    <label className="v-pos-form-label">Order Price (₹)</label>
                    <input
                      type="number"
                      step="0.05"
                      min="0.05"
                      className="v-pos-form-input tnum"
                      value={orderType === 'MARKET' ? '' : orderPrice}
                      placeholder={orderType === 'MARKET' ? 'MARKET' : '0.00'}
                      disabled={orderType === 'MARKET'}
                      onChange={(e) => {
                        setOrderPrice(e.target.value);
                        setOrderError(null);
                      }}
                    />
                  </div>
                </div>

                <div className="v-pos-form-row">
                  <div className="v-pos-form-field">
                    <label className="v-pos-form-label">Stop Loss (₹)</label>
                    <input
                      type="number"
                      step="0.05"
                      min="0.05"
                      className="v-pos-form-input tnum"
                      value={orderStopLoss}
                      onChange={(e) => {
                        setOrderStopLoss(e.target.value);
                        setOrderError(null);
                      }}
                    />
                  </div>

                  <div className="v-pos-form-field">
                    <label className="v-pos-form-label">Target (₹)</label>
                    <input
                      type="number"
                      step="0.05"
                      min="0.05"
                      className="v-pos-form-input tnum"
                      value={orderTarget}
                      onChange={(e) => {
                        setOrderTarget(e.target.value);
                        setOrderError(null);
                      }}
                    />
                  </div>
                </div>

                {orderError && (
                  <div
                    style={{
                      color: 'var(--loss)',
                      fontSize: '11px',
                      backgroundColor: 'var(--loss-subtle)',
                      border: '1px solid var(--loss-border)',
                      padding: '6px 10px',
                      borderRadius: 'var(--radius-xs)',
                      marginTop: '8px',
                      lineHeight: 1.4,
                    }}
                  >
                    {orderError}
                  </div>
                )}
              </div>

              <div className="v-pos-modal-footer">
                <button
                  type="button"
                  className="v-btn-modal-cancel"
                  onClick={() => setShowOrderModal(false)}
                >
                  Cancel
                </button>
                <button type="submit" className="v-btn-modal-submit">
                  Dispatch Paper Order
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
