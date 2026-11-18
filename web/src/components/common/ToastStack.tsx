import { Icon } from './Icon';
import './ToastStack.css';

export interface ToastItem {
  id: string;
  message: string;
  tone?: 'info' | 'success' | 'danger';
}

interface ToastStackProps {
  toasts: ToastItem[];
  onDismiss: (id: string) => void;
}

export function ToastStack({ toasts, onDismiss }: ToastStackProps) {
  if (toasts.length === 0) return null;

  return (
    <div className="v-toast-stack" role="status" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={`v-toast tone-${t.tone ?? 'info'}`}>
          <span className="v-toast__icon">
            <Icon
              name={t.tone === 'success' ? 'check' : t.tone === 'danger' ? 'alert' : 'info'}
              size={14}
            />
          </span>
          <span className="v-toast__msg">{t.message}</span>
          <button
            type="button"
            className="v-toast__close"
            onClick={() => onDismiss(t.id)}
            aria-label="Dismiss notification"
          >
            <Icon name="cross" size={12} />
          </button>
        </div>
      ))}
    </div>
  );
}
