import {
  GridIcon,
  HistoryIcon,
  LayersIcon,
  PlusIcon,
  RocketIcon,
  SettingsIcon,
  ShieldIcon,
} from './Icons';
import { StatusBadge } from './StatusBadge';

const NAV_ITEMS = [
  { id: 'overview', label: 'Overview', Icon: GridIcon },
  { id: 'new-deployment', label: 'Deploy', Icon: RocketIcon },
  { id: 'deployments', label: 'History', Icon: HistoryIcon },
  { id: 'security', label: 'Firewall', Icon: ShieldIcon },
  { id: 'settings', label: 'Settings', Icon: SettingsIcon },
];

export function Layout({ activePage, onNavigate, apiHealth, children }) {
  const current = NAV_ITEMS.find((item) => item.id === activePage) || NAV_ITEMS[0];
  const HeaderIcon = current.Icon;

  return (
    <div className="app-shell">
      <header className="nx-header">
        <div className="nx-header-inner">
          <button
            type="button"
            className="brand"
            onClick={() => onNavigate('overview')}
            aria-label="Nexora home"
          >
            <span className="brand-mark">
              <LayersIcon size={16} />
            </span>
            <span className="brand-copy">
              <span className="brand-title">NEXORA</span>
              <span className="brand-sub">HYBRID CLOUD</span>
            </span>
          </button>

          <nav className="nx-nav-pills" aria-label="Primary navigation">
            {NAV_ITEMS.map((item) => {
              const NavIcon = item.Icon;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`nav-btn ${activePage === item.id ? 'active' : ''}`}
                  onClick={() => onNavigate(item.id)}
                >
                  <NavIcon size={14} />
                  <span>{item.label}</span>
                </button>
              );
            })}
          </nav>

          <div className="actions-row">
            <StatusBadge value={apiHealth?.status || 'unavailable'} />
            {activePage !== 'new-deployment' && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => onNavigate('new-deployment')}
              >
                <PlusIcon size={14} />
                <span>Deploy</span>
              </button>
            )}
          </div>
        </div>
      </header>

      <main className="content">
        <div className="nx-page-bar">
          <h1>
            <span className="nx-page-icon">
              <HeaderIcon size={16} />
            </span>
            <span>{current.label}</span>
          </h1>
          <span className="nx-console-tag mono">COMMAND DECK // {current.id.toUpperCase()}</span>
        </div>
        {children}
      </main>
    </div>
  );
}
