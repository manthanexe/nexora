import { useEffect, useState } from 'react';
import { apiClient } from '../api/client';
import { ConfirmModal } from '../components/ConfirmModal';
import {
  CheckIcon,
  CloseIcon,
  EditIcon,
  HistoryIcon,
  LockIcon,
  PlayIcon,
  PlusIcon,
  ShieldIcon,
  TrashIcon,
} from '../components/Icons';
import { StatusBadge } from '../components/StatusBadge';

const INITIAL_FORM = {
  target: 'aws_ec2',
  name: '',
  protocol: 'tcp',
  port: '8000',
  source_cidr: '203.0.113.10/32',
  description: '',
  enabled: true,
};

export function SecurityRules() {
  const [rules, setRules] = useState([]);
  const [auditLogs, setAuditLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [form, setForm] = useState(INITIAL_FORM);
  const [editingId, setEditingId] = useState(null);
  const [saving, setSaving] = useState(false);
  const [applyingId, setApplyingId] = useState(null);
  const [confirmRule, setConfirmRule] = useState(null);

  async function loadAll() {
    setLoading(true);
    setError('');
    try {
      const [rulesData, auditData] = await Promise.all([
        apiClient.listSecurityRules(),
        apiClient.listSecurityAuditLogs(),
      ]);
      setRules(rulesData || []);
      setAuditLogs(auditData || []);
    } catch (err) {
      setError(err.message || 'Failed to load security rules.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  const isPublicSshRisk =
    Number(form.port) === 22 &&
    form.protocol === 'tcp' &&
    (form.source_cidr.trim() === '0.0.0.0/0' || form.source_cidr.trim() === '::/0');

  async function handleSave(event) {
    event.preventDefault();
    setSaving(true);
    setError('');
    setNotice('');

    const payload = {
      target: form.target,
      name: form.name.trim(),
      protocol: form.protocol,
      port: Number(form.port),
      source_cidr: form.source_cidr.trim(),
      description: form.description.trim() || null,
      enabled: Boolean(form.enabled),
    };

    try {
      if (editingId) {
        await apiClient.updateSecurityRule(editingId, payload);
        setNotice('Saved locally. Click Apply to sync infrastructure.');
      } else {
        await apiClient.createSecurityRule(payload);
        setNotice('Rule saved. Click Apply to push to AWS SG / UFW.');
      }
      setForm(INITIAL_FORM);
      setEditingId(null);
      await loadAll();
    } catch (err) {
      setError(err.message || 'Failed to save rule.');
    } finally {
      setSaving(false);
    }
  }

  function startEdit(rule) {
    setEditingId(rule.id);
    setForm({
      target: rule.target,
      name: rule.name,
      protocol: rule.protocol,
      port: String(rule.port),
      source_cidr: rule.source_cidr,
      description: rule.description || '',
      enabled: Boolean(rule.enabled),
    });
    setNotice('');
    setError('');
  }

  async function handleDelete(ruleId) {
    setError('');
    setNotice('');
    try {
      await apiClient.deleteSecurityRule(ruleId);
      setNotice('Rule deleted.');
      if (editingId === ruleId) {
        setEditingId(null);
        setForm(INITIAL_FORM);
      }
      await loadAll();
    } catch (err) {
      setError(err.message || 'Failed to delete rule.');
    }
  }

  async function executeApply(rule, confirmPublicExposure) {
    setApplyingId(rule.id);
    setError('');
    setNotice('');
    try {
      const res = await apiClient.applySecurityRule(rule.id, { confirmPublicExposure });
      if (res.applied) {
        setNotice(res.message);
      } else {
        setError(res.message);
      }
      await loadAll();
    } catch (err) {
      setError(err.message || 'Failed to apply security rule.');
    } finally {
      setApplyingId(null);
      setConfirmRule(null);
    }
  }

  function handleApplyClick(rule) {
    if (rule.enabled && rule.is_broad_public) {
      setConfirmRule(rule);
      return;
    }
    executeApply(rule, false);
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.9rem' }}>
      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-success">{notice}</div>}

      <form className="card" onSubmit={handleSave} style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
        <div className="section-header" style={{ marginBottom: 0 }}>
          <h2>
            <ShieldIcon size={15} />
            <span>{editingId ? 'Edit Rule' : 'New Firewall Rule'}</span>
          </h2>
          {editingId && (
            <button
              type="button"
              className="icon-btn"
              title="Cancel edit"
              aria-label="Cancel edit"
              onClick={() => {
                setEditingId(null);
                setForm(INITIAL_FORM);
              }}
            >
              <CloseIcon size={14} />
            </button>
          )}
        </div>

        <div className="form-grid">
          <div className="field">
            <label htmlFor="ruleTarget">Target</label>
            <select
              id="ruleTarget"
              value={form.target}
              onChange={(e) => setForm((f) => ({ ...f, target: e.target.value }))}
            >
              <option value="aws_ec2">AWS EC2 SG</option>
              <option value="virtualbox">VirtualBox UFW</option>
            </select>
          </div>

          <div className="field">
            <label htmlFor="ruleName">Name</label>
            <input
              id="ruleName"
              value={form.name}
              onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
              placeholder="Sample App HTTP"
              required
            />
          </div>

          <div className="field">
            <label htmlFor="ruleProto">Protocol</label>
            <select
              id="ruleProto"
              value={form.protocol}
              onChange={(e) => setForm((f) => ({ ...f, protocol: e.target.value }))}
            >
              <option value="tcp">TCP</option>
              <option value="udp">UDP</option>
            </select>
          </div>

          <div className="field">
            <label htmlFor="rulePort">Port</label>
            <input
              id="rulePort"
              type="number"
              min="1"
              max="65535"
              value={form.port}
              onChange={(e) => setForm((f) => ({ ...f, port: e.target.value }))}
              required
            />
          </div>

          <div className="field">
            <label htmlFor="ruleCidr">Source CIDR</label>
            <input
              id="ruleCidr"
              value={form.source_cidr}
              onChange={(e) => setForm((f) => ({ ...f, source_cidr: e.target.value }))}
              placeholder="203.0.113.10/32"
              required
            />
          </div>

          <div className="field">
            <label htmlFor="ruleDesc">Note</label>
            <input
              id="ruleDesc"
              value={form.description}
              onChange={(e) => setForm((f) => ({ ...f, description: e.target.value }))}
              placeholder="Optional"
            />
          </div>
        </div>

        <div className="actions-row" style={{ justifyContent: 'space-between' }}>
          <label className="actions-row" style={{ cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={form.enabled}
              onChange={(e) => setForm((f) => ({ ...f, enabled: e.target.checked }))}
            />
            <span className="muted">Enabled</span>
          </label>

          <button type="submit" className="btn btn-primary btn-sm" disabled={saving}>
            {editingId ? <CheckIcon size={14} /> : <PlusIcon size={14} />}
            <span>{saving ? 'Saving...' : editingId ? 'Update' : 'Save'}</span>
          </button>
        </div>

        {isPublicSshRisk && (
          <div className="alert alert-warning">
            <LockIcon size={14} />
            <span>TCP 22 from 0.0.0.0/0 or ::/0 is blocked by Safe SSH Policy.</span>
          </div>
        )}
      </form>

      <section className="card">
        <div className="section-header">
          <h2>
            <ShieldIcon size={15} />
            <span>Firewall Rules</span>
          </h2>
        </div>

        {loading ? (
          <p className="muted">Loading...</p>
        ) : rules.length === 0 ? (
          <div className="alert alert-info">No saved rules yet.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Target</th>
                  <th>Proto</th>
                  <th>Port</th>
                  <th>CIDR</th>
                  <th>State</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {rules.map((rule) => (
                  <tr key={rule.id}>
                    <td>
                      <strong>{rule.name}</strong>
                      {rule.description && <div className="muted">{rule.description}</div>}
                    </td>
                    <td className="mono">{rule.target}</td>
                    <td className="mono">{rule.protocol.toUpperCase()}</td>
                    <td className="mono">{rule.port}</td>
                    <td className="mono">{rule.source_cidr}</td>
                    <td>
                      <StatusBadge value={rule.apply_status} />
                      {rule.last_apply_message && (
                        <div className="muted" style={{ fontSize: '0.76rem', marginTop: '0.15rem' }}>
                          {rule.last_apply_message}
                        </div>
                      )}
                    </td>
                    <td>
                      <div className="actions-row">
                        <button
                          type="button"
                          className="icon-btn icon-btn-primary"
                          disabled={applyingId === rule.id}
                          onClick={() => handleApplyClick(rule)}
                          title={rule.enabled ? 'Apply to infrastructure' : 'Revoke from infrastructure'}
                          aria-label={rule.enabled ? 'Apply' : 'Revoke'}
                        >
                          <PlayIcon size={13} />
                        </button>
                        <button
                          type="button"
                          className="icon-btn"
                          onClick={() => startEdit(rule)}
                          title="Edit"
                          aria-label="Edit"
                        >
                          <EditIcon size={13} />
                        </button>
                        <button
                          type="button"
                          className="icon-btn icon-btn-danger"
                          onClick={() => handleDelete(rule.id)}
                          title="Delete"
                          aria-label="Delete"
                        >
                          <TrashIcon size={13} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card">
        <div className="section-header">
          <h2>
            <HistoryIcon size={15} />
            <span>Audit Log</span>
          </h2>
        </div>

        {auditLogs.length === 0 ? (
          <p className="muted">No audit entries yet.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Rule</th>
                  <th>Target</th>
                  <th>Action</th>
                  <th>Status</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {auditLogs.slice(0, 20).map((entry) => (
                  <tr key={entry.id}>
                    <td className="mono muted">{new Date(entry.created_at).toLocaleString()}</td>
                    <td>{entry.rule_name}</td>
                    <td className="mono">{entry.target}</td>
                    <td className="mono">{entry.action}</td>
                    <td><StatusBadge value={entry.status} /></td>
                    <td className="muted">{entry.details}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <ConfirmModal
        open={Boolean(confirmRule)}
        title="Confirm Public Exposure"
        message={
          confirmRule
            ? `Open ${confirmRule.protocol.toUpperCase()} ${confirmRule.port} from ${confirmRule.source_cidr} on ${confirmRule.target}?`
            : ''
        }
        confirmLabel="Apply"
        requireCheckboxLabel="Confirm public network exposure."
        busy={Boolean(confirmRule && applyingId === confirmRule.id)}
        onCancel={() => setConfirmRule(null)}
        onConfirm={() => confirmRule && executeApply(confirmRule, true)}
      />
    </div>
  );
}
