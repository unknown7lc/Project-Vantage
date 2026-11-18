import { useState } from 'react';
import type { ConfigEntry } from '../../types/api';
import { Badge } from '../common/Badge';
import { Icon } from '../common/Icon';
import './SchemaField.css';

interface SchemaFieldProps {
  entry: ConfigEntry;
  onSave: (key: string, newValue: number | string | boolean, reason: string) => Promise<void> | void;
  disabled?: boolean;
}

export function SchemaField({ entry, onSave, disabled = false }: SchemaFieldProps) {
  const [val, setVal] = useState<number | string | boolean>(entry.value);
  const [reason, setReason] = useState<string>('');
  const [isEditing, setIsEditing] = useState<boolean>(false);
  const [isSaving, setIsSaving] = useState<boolean>(false);

  const hasChanged = val !== entry.value;

  const handleSave = async () => {
    if (isSaving) return;
    if (entry.level === 'sensitive' && !reason.trim()) {
      alert('Audit Requirement: Please provide a brief reason for changing sensitive configuration.');
      return;
    }
    setIsSaving(true);
    try {
      await onSave(entry.key, val, reason.trim() || 'Updated via Web Control Console');
      if (entry.level === 'sensitive') {
        // Sensitive keys return 202 PENDING_CONFIRMATION; revert displayed value until Telegram /confirm
        setVal(entry.value);
      }
      setIsEditing(false);
      setReason('');
    } catch {
      // Keep editing state open so operator can retry or discard
    } finally {
      setIsSaving(false);
    }
  };

  const handleReset = () => {
    setVal(entry.value);
    setIsEditing(false);
    setReason('');
  };

  return (
    <div className={`v-schema-field ${hasChanged ? 'is-modified' : ''}`}>
      <div className="v-schema-field__header">
        <div className="v-schema-field__title-row">
          <div className="v-schema-field__heading-group">
            <strong className="v-schema-field__label">{entry.label ?? entry.key}</strong>
            <code className="v-schema-field__key-badge tnum">{entry.key}</code>
          </div>
          <div className="v-schema-field__badges">
            <span className="v-schema-field__ver tnum">v{entry.version}</span>
            <Badge variant={entry.level === 'sensitive' ? 'warning' : 'neutral'}>
              {entry.level}
            </Badge>
            {entry.unit && (
              <span className="v-schema-field__unit tnum">{entry.unit}</span>
            )}
          </div>
        </div>
        <p className="v-schema-field__desc">{entry.description}</p>
      </div>

      <div className="v-schema-field__control-row">
        {/* Boolean Toggle */}
        {entry.type === 'boolean' && (
          <label className="v-toggle-switch">
            <input
              type="checkbox"
              checked={Boolean(val)}
              disabled={disabled}
              onChange={(e) => {
                setVal(e.target.checked);
                setIsEditing(true);
              }}
            />
            <span className="v-toggle-slider" />
            <span className="v-toggle-label tnum">
              {val ? 'ACTIVE / ENABLED' : 'DISABLED'}
            </span>
          </label>
        )}

        {/* Numeric Slider & Box */}
        {entry.type === 'number' && (
          <div className="v-number-control">
            <input
              type="range"
              min={entry.min ?? 0}
              max={entry.max ?? 100}
              step={entry.step ?? ((entry.max ?? 100) > 10 ? 1 : 0.05)}
              value={Number(val)}
              disabled={disabled}
              onChange={(e) => {
                const parsed = parseFloat(e.target.value);
                if (!Number.isNaN(parsed)) {
                  setVal(parsed);
                  setIsEditing(true);
                }
              }}
              className="v-range-slider"
            />
            <div className="v-number-input-wrap">
              <input
                type="number"
                min={entry.min ?? 0}
                max={entry.max ?? 100}
                step={entry.step ?? ((entry.max ?? 100) > 10 ? 1 : 0.05)}
                value={Number(val)}
                disabled={disabled}
                onChange={(e) => {
                  const parsed = parseFloat(e.target.value);
                  if (!Number.isNaN(parsed)) {
                    const min = entry.min ?? 0;
                    const max = entry.max ?? 100;
                    setVal(Math.min(max, Math.max(min, parsed)));
                    setIsEditing(true);
                  }
                }}
                className="v-number-box tnum"
              />
              {entry.unit && <span className="v-input-suffix tnum">{entry.unit}</span>}
            </div>
          </div>
        )}

        {/* String / Select Input */}
        {entry.type === 'string' && (
          <div className="v-string-control">
            <input
              type="text"
              value={String(val)}
              disabled={disabled}
              onChange={(e) => {
                setVal(e.target.value);
                setIsEditing(true);
              }}
              className="v-string-box tnum"
            />
          </div>
        )}

        {entry.type === 'select' && (
          <div className="v-string-control">
            <select
              value={String(val)}
              disabled={disabled}
              onChange={(e) => {
                setVal(e.target.value);
                setIsEditing(true);
              }}
              className="v-string-box tnum"
            >
              {(entry.options ?? [String(val)]).map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {/* Sensitive telegram warning & reason input when modified */}
      {isEditing && (
        <div className="v-schema-field__edit-actions">
          {entry.level === 'sensitive' && (
            <div className="v-schema-field__telegram-note flex items-center gap-1.5">
              <Icon name="alert" size={12} style={{ color: 'var(--accent)' }} />
              <span><strong>Sensitive Parameter:</strong> Saving will dispatch a Telegram confirmation code to the owner before applying.</span>
            </div>
          )}

          <input
            type="text"
            placeholder="Audit log reason (e.g. raised cap for low-volatility regime)..."
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            className="v-reason-input"
          />

          <div className="v-edit-btns">
            <button type="button" onClick={handleSave} className="v-btn-save" disabled={isSaving}>
              {isSaving ? 'SAVING…' : `SAVE & APPLY v${entry.version + 1}`}
            </button>
            <button type="button" onClick={handleReset} className="v-btn-reset" disabled={isSaving}>
              DISCARD
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

