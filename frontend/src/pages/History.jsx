import { Link } from 'react-router-dom';
import DashboardLayout from '../layouts/DashboardLayout';
import { useRecords, formatDate } from '../services/records';
import { RiskBadge } from '../components/RiskBadge';
export default function History() {
  const { state, analyses, names } = useRecords();
  return (
    <DashboardLayout title="History">
      {state || (
        <div className="card">
          {analyses.length ? (
            analyses.map((a) => (
              <div className="entry" key={a.id}>
                <div>
                  <strong>{names[a.contract_id] || a.contract_id}</strong>
                  <p>
                    {a.contract_type} · {formatDate(a.analysis_date)}
                  </p>
                </div>
                <RiskBadge level={a.overall_risk_level} />
                <Link to={'/analysis/' + a.contract_id + '?analysisId=' + a.id}>
                  View analysis
                </Link>
              </div>
            ))
          ) : (
            <>
              No analyses yet. <Link to="/analysis">Choose a contract</Link>
            </>
          )}
        </div>
      )}
    </DashboardLayout>
  );
}
