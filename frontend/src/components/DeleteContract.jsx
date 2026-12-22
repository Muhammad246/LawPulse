import { useState } from 'react';
import { Trash2 } from 'lucide-react';
import api, { extractErrorMessage } from '../services/api';
import { nameOf } from '../services/records';

export default function DeleteContract({ contract, onDeleted, onBusy, disabled, compact }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const name = nameOf(contract);

  async function remove() {
    if (busy || disabled) return;
    if (!window.confirm(
      `Permanently delete “${name}” and all its saved analyses? This cannot be undone.`,
    )) return;
    setError('');
    setBusy(true);
    onBusy?.(true);
    try {
      await api.delete('/contracts/' + encodeURIComponent(contract.id));
      onDeleted();
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setBusy(false);
      onBusy?.(false);
    }
  }

  return (
    <>
      <button
        type="button"
        className="btn secondary delete-contract"
        aria-label={`Delete contract ${name}`}
        disabled={busy || disabled}
        onClick={remove}
      >
        <Trash2 size={16} aria-hidden="true" />
        {busy ? 'Deleting…' : compact ? 'Delete' : 'Delete contract'}
      </button>
      {error && <div role="alert">{error}</div>}
    </>
  );
}
