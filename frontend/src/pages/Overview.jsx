import { useEffect, useState } from 'react';
import { apiClient } from '../api/client';
import { DeploymentDetailModal } from '../components/DeploymentDetailModal';
import {
  ActivityIcon,
  CheckIcon,
  ClockIcon,
  CloudIcon,
  EyeIcon,
  HistoryIcon,
  PlusIcon,
  RefreshIcon,
  RocketIcon,
  ServerIcon,
  XCircleIcon,
  ZapIcon,
} from '../components/Icons';
import { StatusBadge } from '../components/StatusBadge';

function targetIcon(targetId) {
  if (targetId === 'aws_ec2') return <CloudIcon size={15} />;
  if (targetId === 'virtualbox') return <ServerIcon size={15} />;
  if (targetId === 'aws_lambda') return <ZapIcon size={15} />;
  return <RocketIcon size={15} />;
}

export function Overview({ onNavigate }) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [config, setConfig] = useState(null);
  const [targets, setTargets] = useState([]);
  const [deployments, setDeployments] = useState([]);
  const [selectedId, setSelectedId] = useState(null);

  async function loadOverview() {
    setLoading(true);
    setError('');
    try {
      const [cfg, tgs, deps] = await Promise.all([
        apiClient.getConfig(),
        apiClient.getTargets(),
        apiClient.listDeployments(10, 0),
      ]);
      setConfig(cfg);
      setTargets(tgs || []);
      setDeployments(deps?.items || []);
    } catch (err) {
      setError(err.message || 'Failed to load overview.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadOverview();
  }, []);

  const counts = deployments.reduce(
    (acc, item) => {
      acc.total += 1;
      if (item.status === 'success') acc.success += 1;
      else if (item.status === 'queued' || item.status === 'running') acc.active += 1;
      else if (item.status === 'failed' || item.status === 'partially_failed') acc.failed += 1;
      return acc;
    },
    { total: 0, success: 0, active: 0, failed: 0 }
  );

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.9rem' }}>
      {error && <div className="alert alert-error">{error}</div>}

      <div className="grid-cards">
        <div className="card stat-card">
          <div>
            <div className="muted">Total</div>
            <div className="stat-value">{loading ? '—' : counts.total}</div>
          </div>
          <span className="stat-icon"><HistoryIcon size={16} /></span>
        </div>
        <div className="card stat-card">
          <div>
            <div className="muted">Success</div>
            <div className="stat-value" style={{ color: 'var(--success)' }}>
              {loading ? '—' : counts.success}
            </div>
          </div>
          <span className="stat-icon"><CheckIcon size={16} /></span>
        </div>
        <div className="card stat-card">
          <div>
            <div className="muted">Active</div>
            <div className="stat-value" style={{ color: 'var(--primary)' }}>
              {loading ? '—' : counts.active}
            </div>
          </div>
          <span className="stat-icon"><ClockIcon size={16} /></span>
        </div>
        <div className="card stat-card">
          <div>
            <div className="muted">Failed</div>
            <div className="stat-value" style={{ color: 'var(--danger)' }}>
              {loading ? '—' : counts.failed}
            </div>
          </div>
          <span className="stat-icon stat-icon-danger">
            <XCircleIcon size={16} />
          </span>
        </div>
      </div>

      <section className="card">
        <div className="section-header">
          <h2>
            <ActivityIcon size={16} />
            <span>Infrastructure Matrix</span>
          </h2>
          <div className="actions-row">
            <button
              type="button"
              className="icon-btn"
              onClick={loadOverview}
              disabled={loading}
              title="Refresh"
              aria-label="Refresh"
            >
              <RefreshIcon size={14} />
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => onNavigate('new-deployment')}
            >
              <PlusIcon size={14} />
              <span>Deploy</span>
            </button>
          </div>
        </div>

        <div className="target-grid">
          <div className="target-tile">
            <div className="target-tile-top">
              <span className="target-tile-title">
                <span className="target-tile-icon">
                  <RocketIcon size={15} />
                </span>
                <strong>Jenkins CI/CD</strong>
              </span>
              <span className="badge badge-muted">pipeline</span>
            </div>
            <div className="target-tile-meta">
              <StatusBadge
                value={
                  config?.jenkins?.health?.status ||
                  (config?.jenkins?.configured ? 'unavailable' : 'unconfigured')
                }
              />
            </div>
            <div className="muted target-tile-msg">{config?.jenkins?.health?.message || '—'}</div>
          </div>

          {targets.map((target) => (
            <div key={target.target_id} className="target-tile">
              <div className="target-tile-top">
                <span className="target-tile-title">
                  <span className="target-tile-icon">
                    {targetIcon(target.target_id)}
                  </span>
                  <strong>{target.display_name}</strong>
                </span>
                <span className="badge badge-muted">{target.mode}</span>
              </div>
              <div className="target-tile-meta">
                <StatusBadge value={target.status} />
              </div>
              <div className="muted target-tile-msg">{target.message}</div>
            </div>
          ))}
        </div>
      </section>

      <section className="card">
        <div className="section-header">
          <h2>
            <HistoryIcon size={16} />
            <span>Recent Deployments</span>
          </h2>
          <button type="button" className="btn btn-sm" onClick={() => onNavigate('deployments')}>
            All
          </button>
        </div>

        {loading ? (
          <p className="muted">Loading...</p>
        ) : deployments.length === 0 ? (
          <div className="alert alert-info">No deployments yet.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Project</th>
                  <th>Branch</th>
                  <th>Mode</th>
                  <th>Target</th>
                  <th>Status</th>
                  <th>Tag</th>
                  <th>Created</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {deployments.slice(0, 6).map((item) => (
                  <tr key={item.id}>
                    <td><strong>{item.project_name}</strong></td>
                    <td className="mono muted">{item.branch}</td>
                    <td><span className="badge badge-muted">{item.deployment_mode}</span></td>
                    <td className="mono">{item.target}</td>
                    <td><StatusBadge value={item.status} /></td>
                    <td className="mono">{item.image_tag}</td>
                    <td className="mono muted">{new Date(item.created_at).toLocaleString()}</td>
                    <td>
                      <button
                        type="button"
                        className="icon-btn"
                        onClick={() => setSelectedId(item.id)}
                        title="View details"
                        aria-label="View details"
                      >
                        <EyeIcon size={14} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {selectedId && (
        <DeploymentDetailModal
          deploymentId={selectedId}
          initialData={deployments.find((d) => d.id === selectedId) || null}
          onClose={() => setSelectedId(null)}
          onUpdated={(updated) => {
            setDeployments((prev) => prev.map((d) => (d.id === updated.id ? updated : d)));
          }}
        />
      )}
    </div>
  );
}
