import { sourceLabel } from './sourceLabel';
import { ConnectorLogo } from '../ConnectorLogo';
import { PanelCard } from '../layout/RightPanel';
import { chatSourceUrl, type ChatSource } from '../../services/api';

export function ContextSources({
  sources,
  cited,
  selected,
  loading = false,
}: {
  sources: ChatSource[];
  cited?: boolean;
  selected?: number;
  loading?: boolean;
}) {
  const unique = cited
    ? sources
    : [
        ...new Map(
          sources.map((source) => [
            JSON.stringify([
              source.url,
              source.repository,
              source.title,
              source.locator,
              source.revision,
              source.entity_type,
              source.source,
            ]),
            source,
          ]),
        ).values(),
      ];
  return (
    <PanelCard className="context-card">
      <h2 className="card-heading">Context</h2>
      <div className="section-label">
        {cited ? 'Cited sources' : 'Retrieved sources'} <span className="count-badge">{unique.length}</span>
      </div>
      {unique.length ? (
        <div className="entity-list">
          {unique.map((source, index) => {
            const kind = (source.source || source.connector || '').trim().toLowerCase();
            const content = (
              <>
                <span className="entity-small-icon" role="img" aria-label={`${kind || 'Unknown'} source`}>
                  <ConnectorLogo type={kind} />
                </span>
                <span>
                  <span className="item-name block">{sourceLabel(source).title}</span>
                  <span className="item-meta block">
                    {[source.source || source.connector, sourceLabel(source).description]
                      .filter(Boolean)
                      .join(' · ')}
                  </span>
                  <span className="excerpt">Excerpt · {source.snippet}</span>
                </span>
              </>
            );
            const url = chatSourceUrl(source);
            const number = cited ? index + 1 : sources.indexOf(source) + 1;
            return (
              <section
                key={index}
                tabIndex={-1}
                data-citation={number}
                className={selected === number ? 'selected-source' : ''}
              >
                {cited && <small>Source {number}</small>}
                {url ? (
                  <a className="entity-row" key={index} href={url} target="_blank" rel="noopener noreferrer">
                    {content}
                  </a>
                ) : (
                  <div className="entity-row" key={index}>
                    {content}
                  </div>
                )}
                {(source.locator || source.authored_at || source.committed_at) && (
                  <details>
                    <summary>Technical details</summary>
                    <p>{source.locator}</p>
                    {source.authored_at && <p>Authored {source.authored_at}</p>}
                    {source.committed_at && <p>Committed {source.committed_at}</p>}
                  </details>
                )}
              </section>
            );
          })}
        </div>
      ) : (
        <p className="state-message">{loading ? 'Waiting for context…' : 'No retrieved sources.'}</p>
      )}
    </PanelCard>
  );
}
