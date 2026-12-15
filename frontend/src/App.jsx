import { useEffect, useState } from 'react';
import { apiClient } from './api/client';
import { Layout } from './components/Layout';
import { Deployments } from './pages/Deployments';
import { NewDeployment } from './pages/NewDeployment';
import { Overview } from './pages/Overview';
import { SecurityRules } from './pages/SecurityRules';
import { Settings } from './pages/Settings';

export function App() {
  const [activePage, setActivePage] = useState('overview');
  const [apiHealth, setApiHealth] = useState(null);

  useEffect(() => {
    apiClient
      .getHealth()
      .then((res) => setApiHealth(res))
      .catch(() => setApiHealth({ status: 'unavailable' }));
  }, [activePage]);

  let content = null;
  if (activePage === 'overview') {
    content = <Overview onNavigate={setActivePage} />;
  } else if (activePage === 'new-deployment') {
    content = <NewDeployment onNavigate={setActivePage} />;
  } else if (activePage === 'deployments') {
    content = <Deployments onNavigate={setActivePage} />;
  } else if (activePage === 'security') {
    content = <SecurityRules />;
  } else {
    content = <Settings />;
  }

  return (
    <Layout activePage={activePage} onNavigate={setActivePage} apiHealth={apiHealth}>
      {content}
    </Layout>
  );
}

export default App;
