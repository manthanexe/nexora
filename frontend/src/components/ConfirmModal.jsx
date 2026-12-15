import { useState } from 'react';
import { AlertIcon, CheckIcon, CloseIcon } from './Icons';

export function ConfirmModal({
  open,
  title,
  message,
  confirmLabel = 'Confirm',
  requireCheckboxLabel = '',
  busy = false,
  onCancel,
  onConfirm,
}) {
  const [checked, setChecked] = useState(false);

  if (!open) return null;

  const canConfirm = !requireCheckboxLabel || checked;

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true">
      <div className="modal" style={{ maxWidth: 460 }}>
        <div className="modal-header">
          <h2 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
            <AlertIcon size={16} />
            <span>{title}</span>
          </h2>
          <button type="button" className="icon-btn" onClick={onCancel} disabled={busy} title="Close" aria-label="Close">
            <CloseIcon size={14} />
          </button>
        </div>
        <p style={{ marginTop: 0 }}>{message}</p>
        {requireCheckboxLabel ? (
          <label className="actions-row" style={{ marginBottom: '0.85rem', cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={checked}
              onChange={(e) => setChecked(e.target.checked)}
            />
            <span>{requireCheckboxLabel}</span>
          </label>
        ) : null}
        <div className="actions-row" style={{ justifyContent: 'flex-end' }}>
          <button type="button" className="btn btn-sm" onClick={onCancel} disabled={busy}>
            Cancel
          </button>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            disabled={!canConfirm || busy}
            onClick={() => {
              setChecked(false);
              onConfirm();
            }}
          >
            <CheckIcon size={13} />
            <span>{busy ? 'Applying...' : confirmLabel}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
