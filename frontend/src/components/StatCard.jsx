export default function StatCard({ title, value }) {
  return (
    <div className="card">
      {title}
      <h2>{value}</h2>
    </div>
  );
}
