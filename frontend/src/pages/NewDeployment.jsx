import { useEffect, useState } from 'react';
import { apiClient } from '../api/client';
import { DeploymentDetailModal } from '../components/DeploymentDetailModal';
import {
  BranchIcon,
  CloudIcon,
  HistoryIcon,
  LayersIcon,
  RocketIcon,
  ServerIcon,
  ShieldIcon,
  ZapIcon,
} from '../components/Icons';
import { StatusBadge } from '../components/StatusBadge';

const DEPLOYMENT_TYPES = [
  { id: 'public', title: 'Public Cloud', tag: 'AWS', Icon: CloudIcon },
  { id: 'private', title: 'Private Cloud', tag: 'Hypervisor', Icon: ServerIcon },
  { id: 'hybrid', title: 'Hybrid', tag: 'Public + Private', Icon: LayersIcon },
];

const FALLBACK_PROVIDERS = [
  { id: 'aws', name: 'AWS', implemented: true, status: 'unconfigured', services: [] },
  { id: 'azure', name: 'Azure', implemented: false, status: 'not_configured', services: [] },
  { id: 'gcp', name: 'GCP', implemented: false, status: 'not_configured', services: [] },
  { id: 'oracle', name: 'Oracle', implemented: false, status: 'not_configured', services: [] },
];

const FALLBACK_HYPERVISORS = [
  { id: 'virtualbox', name: 'VirtualBox', implemented: true, status: 'unconfigured' },
  { id: 'vmware', name: 'VMware', implemented: false, status: 'not_configured' },
  { id: 'kvm', name: 'KVM', implemented: false, status: 'not_configured' },
  { id: 'hyperv', name: 'Hyper-V', implemented: false, status: 'not_configured' },
];

export function NewDeployment({ onNavigate }) {
  const [projectName, setProjectName] = useState('nexora-sample-app');
  const [repositoryUrl, setRepositoryUrl] = useState('https://github.com/manthanexe/nexora.git');
  const [branch, setBranch] = useState('main');

  const [deploymentType, setDeploymentType] = useState('public');
  const [selectedProvider, setSelectedProvider] = useState('aws');
  const [awsCompute, setAwsCompute] = useState('aws_ec2');
  const [selectedHypervisors, setSelectedHypervisors] = useState(['virtualbox']);

  const [catalog, setCatalog] = useState({
    providers: FALLBACK_PROVIDERS,
    hypervisors: FALLBACK_HYPERVISORS,
  });
  const [targets, setTargets] = useState([]);
  const [config, setConfig] = useState(null);
  const [rules, setRules] = useState([]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [createdDeployment, setCreatedDeployment] = useState(null);

  useEffect(() => {
    Promise.all([
      apiClient.getCatalog(),
      apiClient.getTargets(),
      apiClient.getConfig(),
      apiClient.listSecurityRules(),
    ])
      .then(([cat, tgs, cfg, ruleList]) => {
        if (cat?.providers && cat?.hypervisors) setCatalog(cat);
        setTargets(tgs || []);
        setConfig(cfg);
        setRules(ruleList || []);
      })
      .catch(() => {});
  }, []);

  const needsCloudProvider = deploymentType === 'public' || deploymentType === 'hybrid';
  const needsHypervisor = deploymentType === 'private' || deploymentType === 'hybrid';

  const resolvedPair = (() => {
    if (deploymentType === 'public') {
      return awsCompute === 'aws_lambda'
        ? { mode: 'lambda', target: 'aws_lambda' }
        : { mode: 'public', target: 'aws_ec2' };
    }
    if (deploymentType === 'private') {
      return { mode: 'private', target: 'virtualbox' };
    }
    return { mode: 'hybrid', target: 'both' };
  })();

  const awsProvider = catalog.providers.find((p) => p.id === 'aws') || FALLBACK_PROVIDERS[0];
  const awsServices =
    awsProvider.services && awsProvider.services.length > 0
      ? awsProvider.services
      : [
          { target_id: 'aws_ec2', name: 'AWS EC2', status: 'unconfigured' },
          { target_id: 'aws_lambda', name: 'AWS Lambda', status: 'unconfigured' },
        ];

  const relevantTargetIds =
    resolvedPair.target === 'both' ? ['aws_ec2', 'virtualbox'] : [resolvedPair.target];

  const relevantTargets = targets.filter((t) => relevantTargetIds.includes(t.target_id));
  const relevantRules = rules.filter((r) => relevantTargetIds.includes(r.target));
  const appliedRuleCount = relevantRules.filter((r) => r.apply_status === 'applied').length;

  function toggleHypervisor(hv) {
    if (!hv.implemented) return;
    setSelectedHypervisors((prev) =>
      prev.includes(hv.id) ? prev.filter((id) => id !== hv.id) : [...prev, hv.id]
    );
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (submitting) return;

    if (!projectName.trim() || !repositoryUrl.trim() || !branch.trim()) {
      setError('Project name, Git URL, and branch are required.');
      return;
    }
    if (needsHypervisor && selectedHypervisors.length === 0) {
      setError('Select at least one configured hypervisor.');
      return;
    }

    setSubmitting(true);
    setError('');

    let created = null;
    try {
      created = await apiClient.createDeployment({
        project_name: projectName.trim(),
        repository_url: repositoryUrl.trim(),
        branch: branch.trim(),
        deployment_mode: resolvedPair.mode,
        target: resolvedPair.target,
      });

      const triggered = await apiClient.triggerDeployment(created.id);
      setCreatedDeployment(triggered.deployment);
    } catch (err) {
      if (created) {
        setError(`Saved ${created.id}, trigger failed: ${err.message}`);
        setCreatedDeployment(created);
      } else {
        setError(err.message || 'Validation failed.');
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.9rem' }}>
      <form className="card" onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
        {error && <div className="alert alert-error">{error}</div>}

        <section className="wizard-section">
          <h3 className="wizard-step-title">
            <span className="step-num">01</span>
            <LayersIcon size={15} />
            <span>Deployment Type</span>
          </h3>
          <div className="mode-grid">
            {DEPLOYMENT_TYPES.map((item) => {
              const TypeIcon = item.Icon;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`mode-card ${deploymentType === item.id ? 'selected' : ''}`}
                  onClick={() => {
                    setDeploymentType(item.id);
                    if (item.id === 'hybrid') setAwsCompute('aws_ec2');
                  }}
                >
                  <div className="actions-row" style={{ justifyContent: 'space-between' }}>
                    <span className="actions-row">
                      <TypeIcon size={15} />
                      <strong>{item.title}</strong>
                    </span>
                    <span className="muted">{item.tag}</span>
                  </div>
                </button>
              );
            })}
          </div>
        </section>

        {needsCloudProvider && (
          <section className="wizard-section">
            <h3 className="wizard-step-title">
              <span className="step-num">02</span>
              <CloudIcon size={15} />
              <span>Cloud Provider</span>
            </h3>
            <div className="mode-grid">
              {catalog.providers.map((provider) => {
                const disabled = !provider.implemented;
                return (
                  <button
                    key={provider.id}
                    type="button"
                    disabled={disabled}
                    className={`mode-card ${selectedProvider === provider.id ? 'selected' : ''}`}
                    onClick={() => setSelectedProvider(provider.id)}
                  >
                    <div className="actions-row" style={{ justifyContent: 'space-between' }}>
                      <strong>{provider.name}</strong>
                      <StatusBadge value={provider.status} />
                    </div>
                  </button>
                );
              })}
            </div>
          </section>
        )}

        <section className="wizard-section">
          <h3 className="wizard-step-title">
            <span className="step-num">03</span>
            <ServerIcon size={15} />
            <span>Infrastructure &amp; Hypervisor(s)</span>
          </h3>

          {needsCloudProvider && (
            <div className="mode-grid">
              {awsServices.map((svc) => {
                const isDisabled = deploymentType === 'hybrid' && svc.target_id === 'aws_lambda';
                const isSelected = awsCompute === svc.target_id;
                const Icon = svc.target_id === 'aws_lambda' ? ZapIcon : CloudIcon;
                return (
                  <button
                    key={svc.target_id}
                    type="button"
                    disabled={isDisabled}
                    className={`mode-card ${isSelected ? 'selected' : ''}`}
                    onClick={() => setAwsCompute(svc.target_id)}
                  >
                    <div className="actions-row" style={{ justifyContent: 'space-between' }}>
                      <span className="actions-row">
                        <Icon size={14} />
                        <strong>{svc.name}</strong>
                      </span>
                      <StatusBadge value={svc.status} />
                    </div>
                  </button>
                );
              })}
            </div>
          )}

          {needsHypervisor && (
            <div className="mode-grid">
              {catalog.hypervisors.map((hv) => {
                const checked = selectedHypervisors.includes(hv.id);
                return (
                  <button
                    key={hv.id}
                    type="button"
                    disabled={!hv.implemented}
                    className={`mode-card ${checked ? 'selected' : ''}`}
                    onClick={() => toggleHypervisor(hv)}
                  >
                    <div className="actions-row" style={{ justifyContent: 'space-between' }}>
                      <span className="actions-row">
                        <input
                          type="checkbox"
                          readOnly
                          checked={checked}
                          disabled={!hv.implemented}
                        />
                        <strong>{hv.name}</strong>
                      </span>
                      <StatusBadge value={hv.status} />
                    </div>
                  </button>
                );
              })}
            </div>
          )}

          <div className="mono muted">
            target={resolvedPair.target} | mode={resolvedPair.mode}
          </div>
        </section>

        <section className="wizard-section">
          <h3 className="wizard-step-title">
            <span className="step-num">04</span>
            <BranchIcon size={15} />
            <span>Git Source</span>
          </h3>
          <div className="form-grid">
            <div className="field">
              <label htmlFor="projectName">Project</label>
              <input
                id="projectName"
                value={projectName}
                onChange={(e) => setProjectName(e.target.value)}
                required
              />
            </div>

            <div className="field">
              <label htmlFor="repoUrl">Repository URL</label>
              <input
                id="repoUrl"
                value={repositoryUrl}
                onChange={(e) => setRepositoryUrl(e.target.value)}
                required
              />
            </div>

            <div className="field">
              <label htmlFor="branch">Branch</label>
              <input
                id="branch"
                value={branch}
                onChange={(e) => setBranch(e.target.value)}
                required
              />
            </div>
          </div>
        </section>

        <section className="wizard-section">
          <div className="actions-row" style={{ justifyContent: 'space-between' }}>
            <h3 className="wizard-step-title">
              <span className="step-num">05</span>
              <ShieldIcon size={15} />
              <span>Security &amp; Pre-Flight</span>
            </h3>
            <button type="button" className="btn btn-sm" onClick={() => onNavigate('security')}>
              <ShieldIcon size={13} />
              <span>Firewall</span>
            </button>
          </div>

          <div className="actions-row" style={{ gap: '0.6rem' }}>
            <span className="actions-row">
              <span className="muted">Jenkins:</span>
              <StatusBadge value={config?.jenkins?.health?.status || (config?.jenkins?.configured ? 'unavailable' : 'unconfigured')} />
            </span>
            {relevantTargets.map((t) => (
              <span key={t.target_id} className="actions-row">
                <span className="muted">{t.target_id}:</span>
                <StatusBadge value={t.status} />
              </span>
            ))}
            <span className="mono muted">
              {resolvedPair.target === 'aws_lambda'
                ? 'IAM role (no host firewall)'
                : `rules=${appliedRuleCount}/${relevantRules.length} applied`}
            </span>
          </div>
        </section>

        <div className="actions-row" style={{ justifyContent: 'flex-end' }}>
          <button type="button" className="btn btn-sm" onClick={() => onNavigate('deployments')}>
            <HistoryIcon size={14} />
            <span>History</span>
          </button>
          <button type="submit" className="btn btn-primary" disabled={submitting}>
            <RocketIcon size={14} />
            <span>{submitting ? 'Deploying...' : 'Deploy'}</span>
          </button>
        </div>
      </form>

      {createdDeployment && (
        <DeploymentDetailModal
          deploymentId={createdDeployment.id}
          initialData={createdDeployment}
          onClose={() => setCreatedDeployment(null)}
        />
      )}
    </div>
  );
}
