import { useEffect, useRef, useState } from 'react';
import { Icon } from './Icon';
import { api, ApiHttpError } from '../../api/client';
import { isMockApiMode } from '../../utils/operatorAuth';
import './OperatorUnlockModal.css';

interface OperatorUnlockModalProps {
  isOpen: boolean;
  onClose: () => void;
  onUnlock: (token: string) => void;
}

export function OperatorUnlockModal({
  isOpen,
  onClose,
  onUnlock,
}: OperatorUnlockModalProps) {
  const [passphrase, setPassphrase] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [isVerifying, setIsVerifying] = useState(false);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const isMock = isMockApiMode();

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
    setPassphrase('');
    setError(null);
    onClose();
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isVerifying) return;
    if (passphrase.length === 0) {
      setError('Enter the operator passphrase.');
      return;
    }

    setIsVerifying(true);
    setError(null);
    try {
      await api.verifyOperatorToken(passphrase);
      onUnlock(passphrase);
      setPassphrase('');
      setError(null);
      onClose();
    } catch (err: unknown) {
      if (err instanceof ApiHttpError) {
        if (err.status === 401) {
          setError(isMock ? 'Invalid passphrase. Demo passphrase: vantage-admin' : 'Invalid operator passphrase.');
        } else if (err.status === 429) {
          setError('Too many failed attempts. Please wait 60 seconds and try again.');
        } else if (err.status === 503) {
          setError('Operator authentication is not configured on the backend.');
        } else {
          setError(err.detail || `Verification failed (HTTP ${err.status}).`);
        }
      } else {
        setError('Unable to reach backend to verify credentials.');
      }
    } finally {
      setIsVerifying(false);
    }
  };

  return (
    <dialog
      ref={dialogRef}
      className="v-unlock-dialog"
      aria-labelledby="v-unlock-title"
      onCancel={(e) => {
        e.preventDefault();
        handleClose();
      }}
      onClick={(e) => {
        if (cardRef.current && !cardRef.current.contains(e.target as Node)) {
          handleClose();
        }
      }}
    >
      <div ref={cardRef} className="v-unlock-card">
        <div className="v-unlock-head">
          <span className="v-unlock-icon">
            <Icon name="lock" size={16} />
          </span>
          <div>
            <h3 id="v-unlock-title" className="v-unlock-title">
              Unlock Operator Controls
            </h3>
            <p className="v-unlock-sub">
              Read-only mode is active. Enter your admin passphrase to enable orders, strategy edits, and gateway controls.
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="v-unlock-form">
          <input
            type="text"
            name="username"
            autoComplete="username"
            value="operator"
            readOnly
            hidden
            aria-hidden="true"
          />
          <input
            ref={inputRef}
            type="password"
            className="v-unlock-input"
            placeholder={isMock ? 'Operator passphrase (demo: vantage-admin)' : 'Operator admin passphrase'}
            value={passphrase}
            onChange={(e) => {
              setPassphrase(e.target.value);
              if (error) setError(null);
            }}
            autoComplete="current-password"
          />

          {error && <div className="v-unlock-error">{error}</div>}

          <div className="v-unlock-actions">
            <button type="button" className="v-unlock-btn-cancel" onClick={handleClose} disabled={isVerifying}>
              Stay Read-Only
            </button>
            <button type="submit" className="v-unlock-btn-submit" disabled={isVerifying}>
              {isVerifying ? 'Verifying…' : 'Unlock'}
            </button>
          </div>
        </form>
      </div>
    </dialog>
  );
}
