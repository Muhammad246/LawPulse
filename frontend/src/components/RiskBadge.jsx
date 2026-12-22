export function RiskBadge({ level }) {
  return level ? (
    <span className="badge" data-risk={level.toLowerCase()}>
      {level} risk
    </span>
  ) : (
    <span>Unrated</span>
  );
}
export function StatusBadge({ status }) {
  return status ? <span className="badge">{status}</span> : null;
}
