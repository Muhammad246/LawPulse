import { useState, useEffect } from 'react';
import DashboardLayout from '../layouts/DashboardLayout';
import { API_BASE_URL, getApiInfo, extractErrorMessage } from '../services/api';

export default function Settings() {
  const [info, set] = useState(),
    [error, fail] = useState('');
  useEffect(() => {
    getApiInfo()
      .then(set)
      .catch((e) => fail(extractErrorMessage(e)));
  }, []);
  return (
    <DashboardLayout title="Settings" actions={false}>
      <div className="card bar">
        Use the sun or moon in the header to switch themes on this device.
      </div>
      <div className="card">
        <h2>API connection</h2>
        <p>{API_BASE_URL}</p>
        {error ? (
          <div role="alert">{error}</div>
        ) : (
          <div role="status">
            {info
              ? 'Connected · ' + info.App + ' · ' + info.version
              : 'Checking connection…'}
          </div>
        )}
      </div>
    </DashboardLayout>
  );
}
