import { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import {
  getContracts,
  getAllAnalyses,
  extractErrorMessage,
} from '../services/api';

export function useRecords() {
  const [records, set] = useState({});
  const [revision, update] = useState(0);
  useEffect(() => {
    let current = true;

    Promise.all([getContracts(), getAllAnalyses()])
      .then(([contracts, analyses]) => {
        const latest = {},
          names = {};
        for (const a of analyses) latest[a.contract_id] ??= a;
        for (const c of contracts) names[c.id] = nameOf(c);
        if (current) set({ contracts, analyses, latest, names });
      })
      .catch((e) => {
        if (current) set({ error: extractErrorMessage(e) });
      });
    return () => {
      current = false;
    };
  }, [revision]);
  const reload = () => {
    set({});
    update((n) => n + 1);
  };
  const refresh = (
    <button
      className="secondary btn"
      onClick={reload}
    >
      <RefreshCw />
      Refresh
    </button>
  );
  return {
    ...records,
    reload,
    refresh,
    state: records.error ? (
      <div role="alert">
        {records.error} {refresh}
      </div>
    ) : !records.contracts ? (
      <p className="skeleton" role="status">
        Loading workspace…
      </p>
    ) : null,
  };
}
export const nameOf = (c) => c.original_name || c.filename;
export const formatDate = (s) =>
  s
    ? new Date(s).toLocaleString('en-GB', {
        dateStyle: 'medium',
        timeStyle: 'short',
      })
    : '—';
