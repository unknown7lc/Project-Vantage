import { useEffect, useRef } from 'react';
import { Icon } from './Icon';
import './ConfirmDialog.css';

interface ConfirmDialogProps {
  isOpen: boolean;
  title: string;
  message: string;
  confirmLabel?: string;
  variant?: 'danger' | 'default';
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmDialog({
  isOpen,
  title,
  message,
  confirmLabel = 'Confirm',
  variant = 'danger',
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;

    if (isOpen && !dialog.open) {
      dialog.showModal();
    } else if (!isOpen && dialog.open) {
      dialog.close();
    }
  }, [isOpen]);

  return (
    <dialog
      ref={dialogRef}
      className="v-confirm-dialog"
      aria-labelledby="v-confirm-title"
      onCancel={(e) => {
        e.preventDefault();
        onCancel();
      }}
      onClick={(e) => {
        if (cardRef.current && !cardRef.current.contains(e.target as Node)) {
          onCancel();
        }
      }}
    >
      <div ref={cardRef} className="v-confirm-card">
        <div className="v-confirm-head">
          <span className={`v-confirm-icon ${variant === 'danger' ? 'is-danger' : ''}`}>
            <Icon name="alert" size={16} />
          </span>
          <h3 id="v-confirm-title" className="v-confirm-title">
            {title}
          </h3>
        </div>
        <p className="v-confirm-msg">{message}</p>
        <div className="v-confirm-actions">
          <button
            type="button"
            className="v-confirm-btn-cancel"
            onClick={onCancel}
            autoFocus
          >
            Cancel
          </button>
          <button
            type="button"
            className={`v-confirm-btn-ok ${variant === 'danger' ? 'is-danger' : ''}`}
            onClick={onConfirm}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </dialog>
  );
}
