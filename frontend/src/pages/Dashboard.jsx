import { Link } from 'react-router-dom';
import DashboardLayout from '../layouts/DashboardLayout';
import ContractTable from '../components/ContractTable';
import { useRecords, formatDate } from '../services/records';
import StatCard from '../components/StatCard';
export default function Dashboard() {
  const { state, refresh, reload, contracts, analyses, latest, names } = useRecords();
  const activity = state
    ? []
    : [
        ...contracts.map((c) => ({
          id: c.id,
          date: c.upload_date,
          label: 'Uploaded',
        })),
        ...analyses.map((a) => ({
          id: a.contract_id,
          date: a.analysis_date,
          label: 'Analyzed',
          version: a.id,
        })),
      ]
        .sort((a, b) => new Date(b.date) - new Date(a.date))
        .slice(0, 6);
  return (
    <DashboardLayout title="Dashboard">
      {state || (
        <>
          <div className="three">
            <StatCard title="Total contracts" value={contracts.length} />
            <StatCard
              title="Analyzed"
              value={
                contracts.filter((c) => latest[c.id] || c.status === 'analyzed')
                  .length
              }
            />
            <StatCard
              title="High or critical risk"
              value={
                Object.values(latest).filter((a) =>
                  ['high', 'critical'].includes(a.overall_risk_level),
                ).length
              }
            />
          </div>
          <div className="bar">
            <h2>Recent contracts</h2>
            <Link to="/contracts">All contracts</Link>
          </div>
          <ContractTable contracts={contracts.slice(0, 5)} latest={latest} onDeleted={reload} />
          <div className="bar">
            <h2>Recent activity</h2>
            {refresh}
          </div>
          <div className="card">
            {activity.length
              ? activity.map((a) => (
                  <div className="entry" key={a.version || a.id}>
                    <Link
                      to={
                        '/analysis/' +
                        a.id +
                        (a.version ? '?analysisId=' + a.version : '')
                      }
                    >
                      {names[a.id] || a.id}
                    </Link>
                    {a.label} · {formatDate(a.date)}
                  </div>
                ))
              : 'Uploads and reviews will appear here.'}
          </div>
          <Link to="/history">Review history</Link>
        </>
      )}
    </DashboardLayout>
  );
}
