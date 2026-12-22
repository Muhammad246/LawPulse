import { useState, useRef } from 'react';
import DeleteContract from '../components/DeleteContract';
import { flushSync } from 'react-dom';
import { Link } from 'react-router-dom';
import DashboardLayout from '../layouts/DashboardLayout';
import ContractTable, { Metadata } from '../components/ContractTable';
import { useRecords, nameOf } from '../services/records';
import { RiskBadge, StatusBadge } from '../components/RiskBadge';
export default function Contracts() {
  const { state, contracts, latest, reload } = useRecords();
  const [q, search] = useState(''),
    [days, filter] = useState(''),
    [selected, select] = useState();
  const dialog = useRef();
  const [now] = useState(Date.now);
  const list = contracts?.filter(
    (c) =>
      nameOf(c).toLowerCase().includes(q.trim().toLowerCase()) &&
      (!days || now - new Date(c.upload_date) <= days * 86400000),
  );
  return (
    <DashboardLayout title="Contracts">
      {state || (
        <>
          <div className="filters row">
            <input
              type="search"
              aria-label="Search contracts"
              placeholder="Search by file name"
              value={q}
              onChange={(e) => search(e.target.value)}
            />
            <select
              aria-label="Upload date"
              value={days}
              onChange={(e) => filter(e.target.value)}
            >
              <option value="">All upload dates</option>
              <option value="1">Last 24 hours</option>
              <option value="7">Last 7 days</option>
              <option value="30">Last 30 days</option>
            </select>
          </div>
          {!list.length && contracts.length ? (
            <p role="status">
              No matching contracts. Try another name or date range.
            </p>
          ) : (
            <ContractTable
              contracts={list}
              latest={latest}
              onDeleted={reload}
              onPreview={(contract) => {
                // Mount the controls before native focus placement. Keep them during the exit.
                flushSync(() => select(contract));
                dialog.current.showModal();
              }}
            />
          )}
          <dialog ref={dialog} aria-label="Contract preview">
            {selected && (
              <>
                <div className="bar">
                  <h2>{nameOf(selected)}</h2>
                  <button
                    className="btn secondary"
                    onClick={() => dialog.current.close()}
                  >
                    Close
                  </button>
                </div>
                <Metadata contract={selected} />
                <StatusBadge status={selected.status} />{' '}
                <RiskBadge level={latest[selected.id]?.overall_risk_level} />
                <pre>
                  {selected.text_content || 'No extracted text available.'}
                </pre>
                <div className="bar">
                  <DeleteContract
                    key={selected.id}
                    contract={selected}
                    onDeleted={() => {
                      dialog.current?.close();
                      reload();
                    }}
                  />
                  <Link to={'/analysis/' + selected.id}>Open review</Link>
                </div>
              </>
            )}
          </dialog>
        </>
      )}
    </DashboardLayout>
  );
}
