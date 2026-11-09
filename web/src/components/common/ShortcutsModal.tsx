import './ShortcutsModal.css';

interface ShortcutsModalProps {
  isOpen: boolean;
  onClose: () => void;
}

const TAB_SHORTCUTS = [
  { key: '1', label: 'Overview Dashboard' },
  { key: '2', label: 'Positions & Orders' },
  { key: '3', label: 'TradingView Charts' },
  { key: '4', label: 'Risk Console & Gates' },
  { key: '5', label: 'Strategy Controls' },
  { key: '6', label: 'Decision Journal' },
  { key: '7', label: 'AI News Feed' },
  { key: '8', label: 'Earnings & Blackouts' },
  { key: '9', label: 'Backtest Lab' },
  { key: '0 / g', label: 'Live Gateway & Phase 9 Gates' },
];

const GLOBAL_SHORTCUTS = [
  { key: '?', label: 'Toggle Shortcuts Help' },
  { key: 'h', label: 'Toggle Shortcuts Help' },
  { key: 'Esc', label: 'Dismiss Active Modal / Sheet' },
];

export function ShortcutsModal({ isOpen, onClose }: ShortcutsModalProps) {
  if (!isOpen) return null;

  return (
    <div className="shortcuts-backdrop" onClick={onClose} role="dialog" aria-modal="true" aria-label="Keyboard Shortcuts">
      <div className="shortcuts-dialog" onClick={(e) => e.stopPropagation()}>
        <div className="shortcuts-header">
          <div className="shortcuts-title">
            <span>Terminal Hotkeys &amp; Navigation</span>
          </div>
          <button
            type="button"
            className="shortcuts-close-btn"
            onClick={onClose}
            aria-label="Close shortcuts dialog"
          >
            &times;
          </button>
        </div>

        <div className="shortcuts-body">
          <div className="shortcuts-section">
            <div className="shortcuts-section-title">Fast Tab Switching</div>
            <div className="shortcuts-list">
              {TAB_SHORTCUTS.map((s) => (
                <div key={s.key} className="shortcut-item">
                  <span className="shortcut-label">{s.label}</span>
                  <div className="shortcut-keys">
                    <kbd className="shortcut-kbd">{s.key}</kbd>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="shortcuts-section">
            <div className="shortcuts-section-title">Global Controls</div>
            <div className="shortcuts-list">
              {GLOBAL_SHORTCUTS.map((s) => (
                <div key={s.key} className="shortcut-item">
                  <span className="shortcut-label">{s.label}</span>
                  <div className="shortcut-keys">
                    <kbd className="shortcut-kbd">{s.key}</kbd>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="shortcuts-footer">
          <span>Tip: Numeric keys work globally outside text fields</span>
          <span>Press <kbd className="shortcut-kbd" style={{ fontSize: '9px', padding: '1px 4px' }}>Esc</kbd> to exit</span>
        </div>
      </div>
    </div>
  );
}

