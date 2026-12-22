import { Link } from 'react-router-dom';
import DeleteContract from './DeleteContract';
import { FileText } from 'lucide-react';
import { RiskBadge, StatusBadge } from './RiskBadge';
import { formatDate, nameOf } from '../services/records';
export function Metadata({ contract: c }) {
  return (
    <p>
      {formatDate(c.upload_date)}{' '}
      {c.page_count > 0 &&
        ' · ' + c.page_count + (c.page_count === 1 ? ' page' : ' pages')}{' '}
      {c.word_count > 0 && ' · ' + c.word_count.toLocaleString() + ' words'}
    </p>
  );
}
export default function ContractTable({ contracts, latest, onPreview, onDeleted }) {
  if (!contracts.length)
    return (
      <p className="card">
        No contracts to show. <Link to="/upload">Upload a contract</Link>
      </p>
    );
  return (
    <div className="card">
      {contracts.map((c) => (
        <div className="entry" key={c.id}>
          <div>
            <strong>
              <FileText /> {nameOf(c)}
            </strong>
            <Metadata contract={c} />
          </div>
          <StatusBadge status={c.status} />
          <RiskBadge level={latest[c.id]?.overall_risk_level} />
          {onPreview && (
            <button className="secondary btn" onClick={() => onPreview(c)}>
              Preview
            </button>
          )}
          <Link to={'/analysis/' + c.id}>
            {latest[c.id] ? 'View analysis' : 'Review'}
          </Link>
          <DeleteContract contract={c} onDeleted={onDeleted} compact />
        </div>
      ))}
    </div>
  );
}
