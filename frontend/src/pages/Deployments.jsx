import { useEffect, useState } from 'react';
import { apiClient, isSafeHttpUrl } from '../api/client';
import { DeploymentDetailModal } from '../components/DeploymentDetailModal';
import { ExternalLinkIcon, EyeIcon, PlusIcon, RefreshIcon } from '../components/Icons';
import { StatusBadge } from '../components/StatusBadge';

export function Deployments({ onNavigate }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [selectedId, setSelectedId] = useState(null);

  async function loadDeployments() {
    setLoading(true);
    setError('');
    try {
      const res = await apiClient.listDeployments(100, 0);
      setItems(res?.items || []);
    } catch (err) {
      setError(err.message || 'Failed to load deployments.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadDeployments();
  }, []);

  const filtered =
    statusFilter === 'all' ? items : items.filter((item) => item.status === statusFilter);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
      {error && <div className="alert alert-error">{error}</div>}

      <div className="card">
        <div className="section-header">
          <div className="actions-row">
            <select
              id="statusFilter"
              className="select-control"
              aria-label="Filter deployments by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="all">All Statuses</option>
              <option value="queued">Queued</option>
              <option value="running">Running</option>
              <option value="success">Success</option>
              <option value="partially_failed">Partially Failed</option>
              <option value="failed">Failed</option>
              <option value="cancelled">Cancelled</option>
            </select>
          </div>
          <div className="actions-row">
            <button
              type="button"
              className="icon-btn"
              onClick={loadDeployments}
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

        {loading ? (
          <p className="muted">Loading...</p>
        ) : filtered.length === 0 ? (
          <div className="alert alert-info">No deployments found.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Project</th>
                  <th>Repository</th>
                  <th>Mode</th>
                  <th>Target</th>
                  <th>Status</th>
                  <th>Tag</th>
                  <th>Created</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.project_name}</strong>
                      {item.error_message && (
                        <div style={{ color: 'var(--danger)', fontSize: '0.76rem' }}>
                          {item.error_message}
                        </div>
                      )}
                    </td>
                    <td className="mono muted">{item.repository_url} ({item.branch})</td>
                    <td><span className="badge badge-muted">{item.deployment_mode}</span></td>
                    <td className="mono">{item.target}</td>
                    <td><StatusBadge value={item.status} /></td>
                    <td className="mono">{item.image_tag}</td>
                    <td className="mono muted">{new Date(item.created_at).toLocaleString()}</td>
                    <td>
                      <div className="actions-row">
                        <button
                          type="button"
                          className="icon-btn"
                          onClick={() => setSelectedId(item.id)}
                          title="Details"
                          aria-label="Details"
                        >
                          <EyeIcon size={14} />
                        </button>
                        {isSafeHttpUrl(item.jenkins_build_url) && (
                          <a
                            href={item.jenkins_build_url}
                            target="_blank"
                            rel="noreferrer noopener"
                            className="icon-btn"
                            title="Open Jenkins Build"
                            aria-label="Open Jenkins Build"
                          >
                            <ExternalLinkIcon size={14} />
                          </a>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {selectedId && (
        <DeploymentDetailModal
          deploymentId={selectedId}
          initialData={items.find((d) => d.id === selectedId) || null}
          onClose={() => setSelectedId(null)}
          onUpdated={(updated) => {
            setItems((prev) => prev.map((d) => (d.id === updated.id ? updated : d)));
          }}
        />
      )}
    </div>
  );
}
