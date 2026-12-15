import { useEffect, useState } from 'react';
import { apiClient } from '../api/client';
import { CloudIcon, RefreshIcon, RocketIcon, ServerIcon, SettingsIcon } from '../components/Icons';
import { StatusBadge } from '../components/StatusBadge';

export function Settings() {
  const [config, setConfig] = useState(null);
  const [targets, setTargets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  async function loadSettings() {
    setLoading(true);
    setError('');
    try {
      const [cfg, tgs] = await Promise.all([apiClient.getConfig(), apiClient.getTargets()]);
      setConfig(cfg);
      setTargets(tgs || []);
    } catch (err) {
      setError(err.message || 'Failed to load settings.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadSettings();
  }, []);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.9rem' }}>
      {error && <div className="alert alert-error">{error}</div>}

      <div className="card">
        <div className="section-header">
          <h2>
            <SettingsIcon size={15} />
            <span>Runtime Configuration</span>
          </h2>
          <button
            type="button"
            className="icon-btn"
            onClick={loadSettings}
            disabled={loading}
            title="Re-check"
            aria-label="Re-check"
          >
            <RefreshIcon size={14} />
          </button>
        </div>

        {loading ? (
          <p className="muted">Checking...</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Provider</th>
                  <th>Status</th>
                  <th>Non-Secret Configuration</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>
                    <span className="actions-row">
                      <RocketIcon size={14} />
                      <strong>Jenkins</strong>
                    </span>
                  </td>
                  <td><StatusBadge value={config?.jenkins?.health?.status || 'unconfigured'} /></td>
                  <td className="mono muted">
                    url={config?.jenkins?.url || '—'} | job={config?.jenkins?.job || '—'} | callback_token={config?.jenkins?.callback_token_configured ? 'set' : 'missing'}
                  </td>
                </tr>
                <tr>
                  <td>
                    <span className="actions-row">
                      <CloudIcon size={14} />
                      <strong>AWS</strong>
                    </span>
                  </td>
                  <td>
                    <StatusBadge
                      value={
                        config?.aws?.ec2_configured || config?.aws?.lambda_configured
                          ? 'connected'
                          : 'unconfigured'
                      }
                    />
                  </td>
                  <td className="mono muted">
                    profile={config?.aws?.profile || 'default'} | region={config?.aws?.region || '—'} | ec2={config?.aws?.ec2_instance_id || '—'} | sg={config?.aws?.security_group_id || '—'} | lambda={config?.aws?.lambda_function_name || '—'}
                  </td>
                </tr>
                <tr>
                  <td>
                    <span className="actions-row">
                      <ServerIcon size={14} />
                      <strong>VirtualBox</strong>
                    </span>
                  </td>
                  <td><StatusBadge value={config?.virtualbox?.configured ? 'connected' : 'unconfigured'} /></td>
                  <td className="mono muted">
                    vm={config?.virtualbox?.vm_name || '—'} | auto_start={String(Boolean(config?.virtualbox?.auto_start))} | host={config?.virtualbox?.private_host_configured ? 'set' : 'missing'} | ssh_key={config?.virtualbox?.ssh_key_configured ? 'set' : 'missing'}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card">
        <div className="section-header">
          <h2>
            <ServerIcon size={15} />
            <span>Target Probes</span>
          </h2>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Target</th>
                <th>Mode</th>
                <th>Status</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {targets.map((target) => (
                <tr key={target.target_id}>
                  <td><strong>{target.display_name}</strong></td>
                  <td className="mono">{target.mode}</td>
                  <td><StatusBadge value={target.status} /></td>
                  <td>
                    <div>{target.message}</div>
                    {Object.keys(target.details || {}).length > 0 && (
                      <div className="code-block" style={{ marginTop: '0.35rem' }}>
                        {JSON.stringify(target.details, null, 2)}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
