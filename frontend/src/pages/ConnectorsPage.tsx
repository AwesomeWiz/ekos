import { AppShell } from '../components/layout/AppShell';
import { ConnectedSources } from '../components/chat/ConnectedSources';

import { useState } from 'react';
import { useAuth } from '../hooks/useAuth';
import { useConnectors } from '../hooks/useConnectors';
import { api } from '../services/api';
export function ConnectorsPage() {
  const { profile, token } = useAuth();
  const { connectors, refresh } = useConnectors();
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [id, setId] = useState('');
  return (
    <AppShell>
      <div className="connectors-page">
        <h1>Connectors</h1>
        {import.meta.env.VITE_LOCAL_V3_REVIEW!=="true" && token && profile?.permissions.some((p) => p.resource === 'connectors' && p.action === 'manage') && (
          <details className="manager">
            <summary>Register or rename a source</summary>
            <form
              key={id}
              onSubmit={async (e) => {
                e.preventDefault();
                const data = new FormData(e.currentTarget);
                const name = String(data.get('name')).trim();
                if (!name) return;
                setBusy(true);
                try {
                  if (id) await api.rename(token, id, name);
                  else await api.register(token, name, String(data.get('type')));
                  refresh();
                  setNotice(
                    id ? 'Name updated.' : 'Registered. Configure credentials on the backend before testing.',
                  );
                } catch {
                  setNotice('Could not save this source. Check permissions and retry.');
                } finally {
                  setBusy(false);
                }
              }}
            >
              <select aria-label="Source to edit" value={id} onChange={(e) => setId(e.target.value)}>
                <option value="">New connection</option>
                {connectors.map((c) => (
                  <option key={c.id} value={c.id}>
                    Rename {c.name}
                  </option>
                ))}
              </select>
              {!id && (
                <select aria-label="Provider" name="type">
                  {['GitHub', 'Jira', 'Confluence', 'Slack'].map((t) => (
                    <option key={t}>{t}</option>
                  ))}
                </select>
              )}
              <input
                required
                name="name"
                maxLength={80}
                placeholder="Source name"
                aria-label="Source name"
                defaultValue={connectors.find((c) => c.id === id)?.name}
              />
              <button className="text-link" disabled={busy}>
                Save
              </button>
              {id && (
                <button
                  type="button"
                  className="text-link"
                  disabled={busy}
                  onClick={async () => {
                    if (
                      !window.confirm(
                        'Remove this registration and withdraw its source binding? This cannot be undone.',
                      )
                    )
                      return;
                    setBusy(true);
                    try {
                      await api.disconnect(token, id);
                      setId('');
                      refresh();
                      setNotice('Registration removed.');
                    } catch {
                      setNotice('Removal failed. Refresh sources before retrying.');
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  Remove registration
                </button>
              )}
            </form>
            <p role="status">{notice}</p>
          </details>
        )}
        <ConnectedSources full />
      </div>
    </AppShell>
  );
}
