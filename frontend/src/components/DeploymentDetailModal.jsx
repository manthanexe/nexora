import { useEffect, useRef, useState } from 'react';
import { apiClient, isSafeHttpUrl } from '../api/client';
import { CloseIcon, ExternalLinkIcon, RefreshIcon } from './Icons';
import { StatusBadge } from './StatusBadge';

const POLLABLE_STATES = new Set(['queued', 'running']);

export function DeploymentDetailModal({ deploymentId, initialData = null, onClose, onUpdated }) {
  const [deployment, setDeployment] = useState(initialData);
  const [loading, setLoading] = useState(!initialData);
  const [error, setError] = useState('');
  const [retrying, setRetrying] = useState(false);
  const [pollNonce, setPollNonce] = useState(0);
  const onUpdatedRef = useRef(onUpdated);

  useEffect(() => {
    onUpdatedRef.current = onUpdated;
  }, [onUpdated]);

  useEffect(() => {
    if (!deploymentId) return undefined;
    let active = true;
    let timerId = null;

    async function fetchDetail() {
      try {
        const fresh = await apiClient.getDeployment(deploymentId);
        if (!active) return;
        setDeployment(fresh);
        setError('');
        setLoading(false);
        if (onUpdatedRef.current) onUpdatedRef.current(fresh);

        if (POLLABLE_STATES.has(fresh.status)) {
          timerId = window.setTimeout(fetchDetail, 4000);
        }
      } catch (err) {
        if (!active) return;
        setError(err.message || 'Failed to load deployment details.');
        setLoading(false);
      }
    }

    fetchDetail();
    return () => {
      active = false;
      if (timerId) window.clearTimeout(timerId);
    };
  }, [deploymentId, pollNonce]);

  if (!deploymentId) return null;

  async function handleRetry() {
    setRetrying(true);
    setError('');
    try {
      const resp = await apiClient.triggerDeployment(deploymentId, { retry: true });
      setDeployment(resp.deployment);
      if (onUpdatedRef.current) onUpdatedRef.current(resp.deployment);
      setPollNonce((n) => n + 1);
    } catch (err) {
      setError(err.message || 'Retry trigger failed.');
    } finally {
      setRetrying(false);
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true">
      <div className="modal">
        <div className="modal-header">
          <div>
            <h2 style={{ margin: 0 }}>{deployment?.project_name || 'Deployment'}</h2>
            <div className="mono muted">{deploymentId}</div>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} title="Close" aria-label="Close">
            <CloseIcon size={15} />
          </button>
        </div>

        {loading && <p className="muted">Loading...</p>}
        {error && <div className="alert alert-error">{error}</div>}

        {deployment && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
            <div className="actions-row">
              <StatusBadge value={deployment.status} />
              <span className="badge badge-muted">{deployment.deployment_mode}</span>
              <span className="badge badge-muted">{deployment.target}</span>
              {isSafeHttpUrl(deployment.jenkins_build_url) && (
                <a
                  href={deployment.jenkins_build_url}
                  target="_blank"
                  rel="noreferrer noopener"
                  className="icon-btn"
                  title="Open Jenkins Build"
                  aria-label="Open Jenkins Build"
                >
                  <ExternalLinkIcon size={14} />
                </a>
              )}
              {POLLABLE_STATES.has(deployment.status) && (
                <span className="muted">Live polling (4s)...</span>
              )}
            </div>

            <div className="table-wrap">
              <table>
                <tbody>
                  <tr>
                    <th>Repository</th>
                    <td className="mono">{deployment.repository_url} ({deployment.branch})</td>
                  </tr>
                  <tr>
                    <th>Tag</th>
                    <td className="mono">{deployment.image_tag}</td>
                  </tr>
                  <tr>
                    <th>Jenkins</th>
                    <td className="mono">queue={deployment.jenkins_queue_id || '—'} / #{deployment.jenkins_build_number || '—'}</td>
                  </tr>
                  <tr>
                    <th>Timestamps</th>
                    <td className="mono">
                      {new Date(deployment.created_at).toLocaleString()}
                      {deployment.completed_at ? ` -> ${new Date(deployment.completed_at).toLocaleString()}` : ''}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            {deployment.error_message && (
              <div className="alert alert-error">{deployment.error_message}</div>
            )}

            {deployment.target_result && (
              <div>
                <div className="muted" style={{ marginBottom: '0.25rem', fontWeight: 600 }}>Target Result</div>
                <div className="code-block">{JSON.stringify(deployment.target_result, null, 2)}</div>
              </div>
            )}

            {deployment.log_excerpt && (
              <div>
                <div className="muted" style={{ marginBottom: '0.25rem', fontWeight: 600 }}>Log Excerpt</div>
                <div className="code-block">{deployment.log_excerpt}</div>
              </div>
            )}

            {deployment.status === 'failed' && (
              <div className="actions-row" style={{ justifyContent: 'flex-end' }}>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={retrying}
                  onClick={handleRetry}
                >
                  <RefreshIcon size={13} />
                  <span>{retrying ? 'Retrying...' : 'Retry'}</span>
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
