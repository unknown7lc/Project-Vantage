import { useEffect, useMemo, useRef, useState } from 'react';
import { Icon, type IconName } from './Icon';
import './CommandPalette.css';

export interface CommandItem {
  id: string;
  label: string;
  group: string;
  hint?: string;
  icon: IconName;
  action: () => void;
}

interface CommandPaletteProps {
  isOpen: boolean;
  onClose: () => void;
  commands: CommandItem[];
}

export function CommandPalette({ isOpen, onClose, commands }: CommandPaletteProps) {
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return commands;
    return commands.filter(
      (c) =>
        c.label.toLowerCase().includes(q) ||
        c.group.toLowerCase().includes(q) ||
        (c.hint && c.hint.toLowerCase().includes(q))
    );
  }, [commands, query]);

  const safeIndex = filtered.length === 0 ? 0 : Math.min(activeIndex, filtered.length - 1);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;

    if (isOpen && !dialog.open) {
      dialog.showModal();
      setTimeout(() => inputRef.current?.focus(), 10);
    } else if (!isOpen && dialog.open) {
      dialog.close();
    }
  }, [isOpen]);

  const handleClose = () => {
    setQuery('');
    setActiveIndex(0);
    onClose();
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIndex((prev) => (filtered.length ? (prev + 1) % filtered.length : 0));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIndex((prev) =>
        filtered.length ? (prev - 1 + filtered.length) % filtered.length : 0
      );
    } else if (e.key === 'Enter' && filtered[safeIndex]) {
      e.preventDefault();
      filtered[safeIndex].action();
      handleClose();
    }
  };

  return (
    <dialog
      ref={dialogRef}
      className="v-cmdk-dialog"
      aria-label="Command Palette"
      onCancel={(e) => {
        e.preventDefault();
        handleClose();
      }}
      onClick={(e) => {
        if (panelRef.current && !panelRef.current.contains(e.target as Node)) {
          handleClose();
        }
      }}
    >
      <div ref={panelRef} className="v-cmdk-panel" onKeyDown={handleKeyDown}>
        <div className="v-cmdk-search">
          <Icon name="search" size={15} />
          <input
            ref={inputRef}
            type="text"
            className="v-cmdk-input"
            placeholder="Jump to workspace, symbol, or action…"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActiveIndex(0);
            }}
          />
          <kbd className="v-cmdk-esc">Esc</kbd>
        </div>

        <div className="v-cmdk-list" role="listbox">
          {filtered.length === 0 ? (
            <div className="v-cmdk-empty">No matching commands or symbols.</div>
          ) : (
            filtered.map((item, idx) => (
              <button
                key={item.id}
                type="button"
                role="option"
                aria-selected={idx === safeIndex}
                className={`v-cmdk-item ${idx === safeIndex ? 'is-active' : ''}`}
                onMouseEnter={() => setActiveIndex(idx)}
                onClick={() => {
                  item.action();
                  handleClose();
                }}
              >
                <span className="v-cmdk-item__icon">
                  <Icon name={item.icon} size={14} />
                </span>
                <span className="v-cmdk-item__label">{item.label}</span>
                <span className="v-cmdk-item__group">{item.group}</span>
                {item.hint && <kbd className="v-cmdk-item__hint">{item.hint}</kbd>}
              </button>
            ))
          )}
        </div>
      </div>
    </dialog>
  );
}
