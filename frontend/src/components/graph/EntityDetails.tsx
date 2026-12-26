import { useState } from 'react';
import { BrandMark } from '../Brand';
import type { GraphEdgeData, GraphNodeData } from '../../services/api';
import { useChat } from '../../hooks/useChat';
import { EntityIcon } from '../EntityIcon';
import { PanelCard, RightPanel } from '../layout/RightPanel';
import { graphNodeLabel } from './graphLabels';

export function EntityDetails({
  selected,
  nodes,
  edges,
  onSelect,
}: {
  selected: string;
  nodes: GraphNodeData[];
  edges: GraphEdgeData[];
  onSelect: (id: string) => void;
}) {
  const [message, setMessage] = useState('');
  const { startChat } = useChat();
  const entity = nodes.find((node) => node.id === selected);
  const entityRelationships = edges.filter((edge) => edge.source === selected || edge.target === selected);
  const connectedIds = new Set(
    entityRelationships.map((edge) => (edge.source === selected ? edge.target : edge.source)),
  );
  const connected = nodes.filter((node) => connectedIds.has(node.id));
  const repo = connected.find(
    (n) =>
      n.type === 'GitHub Repository' &&
      entityRelationships.some(
        (e) => e.source === selected && e.target === n.id && e.relationship === 'BELONGS_TO',
      ),
  );
  const sha =
    entity?.type === 'Commit'
      ? entity.id.match(/(?:^Commit:|:commit:)([a-f0-9]{3,64})$/i)?.[1] ||
        (/^[a-f0-9]{40}$/i.test(entity.name) ? entity.name : null)
      : null;
  const original =
    entity?.type === 'Commit' &&
    /^[0-9a-f]{40}$/i.test(entity.name) &&
    repo &&
    /^[a-z0-9_.-]+\/[a-z0-9_.-]+$/i.test(repo.name) &&
    !repo.name.split('/').some((s) => ['.', '..'].includes(s))
      ? 'https://github.com/' + repo.name + '/commit/' + entity.name
      : null;
  return (
    <RightPanel label="Selected entity details">
      <PanelCard key={selected} className="entity-details">
        {!entity ? (
          <p className="state-message">Select an entity to view its details.</p>
        ) : (
          <>
            <div className="entity-detail-heading">
              <span className={`detail-icon type-${entity.type.toLowerCase().replaceAll(' ', '-')}`}>
                <EntityIcon type={entity.type} size={23} />
              </span>
              <div>
                <h2>{graphNodeLabel(entity)}</h2>
                <p className="item-meta">{entity.type}</p>
              </div>
            </div>
            {sha && <p className="item-meta">Commit SHA: {sha}</p>}
            {sha && (
              <button
                className="text-link"
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(sha);
                    setMessage('Copied');
                  } catch {
                    setMessage('Select the SHA above to copy it.');
                  }
                }}
              >
                Copy identifier
              </button>
            )}
            <small role="status">{message}</small>
            {original && (
              <a className="text-link block" href={original} target="_blank" rel="noopener noreferrer">
                Open on GitHub
              </a>
            )}
            {entity.description && <p className="entity-description">{entity.description}</p>}
            <div className="detail-section">
              <h3 className="section-label">
                Connected Entities <span className="count-badge">{connected.length}</span>
              </h3>
              <div className="entity-list">
                {connected.map((node) => (
                  <button className="entity-row" key={node.id} onClick={() => onSelect(node.id)}>
                    <span className="entity-small-icon">
                      <EntityIcon type={node.type} />
                    </span>
                    <span>
                      <span className="item-name block" title={graphNodeLabel(node)}>
                        {graphNodeLabel(node)}
                      </span>
                      <span className="item-meta block">{node.type}</span>
                    </span>
                  </button>
                ))}
              </div>
            </div>
            <div className="detail-section">
              <h3 className="section-label">Relationships</h3>
              <dl className="relationship-list">
                {entityRelationships.map((edge, index) => (
                  <div key={index}>
                    <dt>
                      {edge.source === selected ? '→ ' : '← '}
                      {edge.relationship.replaceAll('_', ' ').toLowerCase()}
                    </dt>
                    <dd>
                      {nodes
                        .filter((node) => node.id === (edge.source === selected ? edge.target : edge.source))
                        .map(graphNodeLabel)
                        .join('')}
                    </dd>
                  </div>
                ))}
              </dl>
            </div>
            <button
              className="primary-button"
              onClick={() =>
                startChat(
                  `Tell me about ${entity.name}.`,
                  undefined,
                  import.meta.env.VITE_LOCAL_V3_REVIEW === 'true'
                    ? {
                        reviewEntity: entity.id,
                        id: entity.id,
                        title: entity.name,
                        kind: entity.type,
                        repository: repo?.name || entity.name,
                      }
                    : undefined,
                )
              }
            >
              <BrandMark />
              Ask EKOS about this
            </button>
          </>
        )}
      </PanelCard>
    </RightPanel>
  );
}
