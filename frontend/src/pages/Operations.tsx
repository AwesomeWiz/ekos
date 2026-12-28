import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { AppShell } from '../components/layout/AppShell';
import { useAuth } from '../hooks/useAuth';
import { useConnectors } from '../hooks/useConnectors';
import { api, type Inspection } from '../services/api';
import { syncLabel, stateLabel } from '../components/chat/ConnectedSources';
import { useLimits, validateFiles } from '../components/chat/uploadLimits';

export function Operations({ library = false }: { library?: boolean }) {
  const { token, profile, loading } = useAuth();
  const { connectors, error: sourceError, loading: fetching } = useConnectors();
  const [status, setStatus] = useState<Awaited<ReturnType<typeof api.operations>>>();
  const [error, setError] = useState('');
  const [results, setResults] = useState<Inspection[]>([]);
  const [query, setQuery] = useState('');
  const [busy, setBusy] = useState(false);
  const { policy, label, accept, failed, retry } = useLimits(
    library && status?.controlled ? token : null,
    true,
  );
  const admin = profile?.role === 'Administrator';
  useEffect(() => {
    const ac = new AbortController();
    if (token && admin)
      void api
        .operations(token, ac.signal)
        .then((data) => {
          if (!ac.signal.aborted) setStatus(data);
        })
        .catch(() => {
          if (!ac.signal.aborted) setError('Operations information unavailable. Reload to retry.');
        });
    return () => ac.abort();
  }, [token, admin]);
  return (
    <AppShell>
      <section className="ops">
        <h1>{library ? 'Knowledge library' : 'Administration'}</h1>
        {loading ? (
          <p role="status">Checking session…</p>
        ) : !admin || !token ? (
          <p role="alert">
            Administrator access required. <Link to="/">Return to chat</Link>
          </p>
        ) : (
          <>
            {error && (
              <p className="inline-error" role="alert">
                {error}
              </p>
            )}
            {library ? (
              <>
                <h2>Inspect documents</h2>
                <p>
                  Check extraction before publication. Files are discarded after inspection. Sharing, revision
                  storage and access assignments are unavailable.
                </p>
                {status?.controlled ? (
                  <>
                    <label className="upload">
                      {failed ? (
                        <button type="button" onClick={retry}>
                          Retry loading limits
                        </button>
                      ) : (
                        label
                      )}
                      <input
                        type="file"
                        multiple
                        disabled={busy || !policy}
                        accept={accept}
                        onChange={async (e) => {
                          const files = Array.from(e.target.files || []);
                          e.target.value = '';
                          if (!files.length) return;
                          setBusy(true);
                          setError('');
                          try {
                            const result = await api.inspect(
                              token,
                              crypto.randomUUID(),
                              'inspect',
                              validateFiles(files, policy),
                              new AbortController().signal,
                              true,
                            );
                            setResults((old) => [...result.inventory, ...old].slice(0, 50));
                          } catch (e) {
                            setError(e instanceof Error ? e.message : 'Check the files and try again.');
                          } finally {
                            setBusy(false);
                          }
                        }}
                      />
                    </label>
                    {busy && <p role="status">Validating documents…</p>}
                    {!!results.length && (
                      <input
                        type="search"
                        className="filter"
                        aria-label="Filter inspection results"
                        placeholder="Filter filenames"
                        onChange={(e) => setQuery(e.target.value)}
                      />
                    )}
                    {results
                      .filter((r) => r.name.toLowerCase().includes(query.toLowerCase()))
                      .map((r, i) => (
                        <details key={i}>
                          <summary>
                            {r.name} · {r.units} text units · Unpublished
                          </summary>
                          {r.bytes} bytes · SHA-256 {r.sha256}
                          <br />
                          Revision {r.revision}
                        </details>
                      ))}
                  </>
                ) : (
                  <p>Controlled inspection is unavailable in this configuration.</p>
                )}
              </>
            ) : (
              <>
                <h2>{profile.organization || 'Workspace'}</h2>
                <nav>
                  <Link to="/admin/users">Users and roles</Link>
                  <Link to="/connectors">Connected sources</Link>
                  <Link to="/library">Knowledge library</Link>
                </nav>
                <h2>My application permissions</h2>
                <ul className="permissions">
                  {[...new Set(profile.permissions.map((p) => p.resource))].map((resource) => (
                    <li key={resource}>
                      <strong>{resource}</strong>{' '}
                      {profile.permissions
                        .filter((p) => p.resource === resource)
                        .map((p) => p.action)
                        .join(', ')}
                    </li>
                  ))}
                </ul>
                {!profile.permissions.length && <p>No permissions assigned</p>}
                <p>Source and document access require separate authorization.</p>
                <h2>Synchronization</h2>
                {fetching
                  ? 'Checking sources…'
                  : sourceError ||
                    (!connectors.length ? (
                      'No visible sources.'
                    ) : (
                      <div className="table-wrap" tabIndex={0}>
                        <table aria-label="Synchronization">
                          <thead>
                            <tr>
                              <th>Source</th>
                              <th>Recorded status</th>
                              <th>Last synchronization</th>
                            </tr>
                          </thead>
                          <tbody>
                            {connectors.map((c) => (
                              <tr key={c.id}>
                                <th scope="row">{c.name}</th>
                                <td>{stateLabel(c.status)}</td>
                                <td>
                                  <time title={c.configuration?.last_sync || undefined}>
                                    {syncLabel(c.configuration?.last_sync).replace(/^Last synced /, '')}
                                  </time>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ))}
                <p>Job history and audit events are unavailable.</p>
                <h2>System health</h2>
                {status && (
                  <>
                    <dl>
                      {Object.entries({
                        Backend: status.backend,
                        Database: status.database,
                        Environment: status.environment,
                        'GitHub access for this account': status.github_scope ?? 'Unverified',
                        'Chat route': status.chat_path ?? 'Unverified',
                        'Configured language model': status.model,
                        'Configured embeddings': status.embeddings,
                        'PDF package': status.pdf_package ? 'Detected' : 'Unavailable',
                      }).map(([k, v]) => (
                        <div className="op-row" key={k}>
                          <dt>{k}</dt>
                          <dd>{v}</dd>
                        </div>
                      ))}
                    </dl>
                    <p>A source grant does not verify indexing. Model, graph and vector readiness are unverified. Remote workers are unavailable.</p>
                  </>
                )}
              </>
            )}
          </>
        )}
      </section>
    </AppShell>
  );
}
