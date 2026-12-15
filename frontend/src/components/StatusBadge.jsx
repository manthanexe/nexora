import { AlertIcon, CheckIcon, ClockIcon, XCircleIcon } from './Icons';

const VARIANT_MAP = {
  success: { cls: 'badge-success', Icon: CheckIcon },
  connected: { cls: 'badge-success', Icon: CheckIcon },
  applied: { cls: 'badge-success', Icon: CheckIcon },
  ok: { cls: 'badge-success', Icon: CheckIcon },
  running: { cls: 'badge-info', Icon: ClockIcon },
  queued: { cls: 'badge-warning', Icon: ClockIcon },
  partially_failed: { cls: 'badge-warning', Icon: AlertIcon },
  drift_pending_apply: { cls: 'badge-warning', Icon: AlertIcon },
  stopped: { cls: 'badge-warning', Icon: AlertIcon },
  failed: { cls: 'badge-danger', Icon: XCircleIcon },
  unavailable: { cls: 'badge-danger', Icon: XCircleIcon },
  cancelled: { cls: 'badge-muted', Icon: XCircleIcon },
  unconfigured: { cls: 'badge-muted', Icon: AlertIcon },
  not_configured: { cls: 'badge-muted', Icon: AlertIcon },
  not_applied: { cls: 'badge-muted', Icon: ClockIcon },
  revoked: { cls: 'badge-muted', Icon: XCircleIcon },
};

export function StatusBadge({ value }) {
  const normalized = String(value || 'unknown').toLowerCase();
  const entry = VARIANT_MAP[normalized] || { cls: 'badge-muted', Icon: null };
  const IconComp = entry.Icon;
  return (
    <span className={`badge ${entry.cls}`}>
      {IconComp ? <IconComp size={11} /> : null}
      {normalized.replace(/_/g, ' ')}
    </span>
  );
}
