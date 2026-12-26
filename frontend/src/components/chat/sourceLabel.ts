import type { ChatSource } from '../../services/api';

export function sourceLabel(s: ChatSource) {
  const kind = (s.entity_type || s.type || 'document').replaceAll('_', ' ');
  const instant = s.authored_at && new Date(s.authored_at);
  const date =
    instant && !isNaN(instant.valueOf())
      ? instant.toLocaleDateString(undefined, { dateStyle: 'medium' })
      : undefined;
  const sha = s.url?.match(/\/commit\/([0-9a-f]{7,64})(?:$|[/?#])/i)?.[1];
  const title = s.title?.trim();
  return {
    title:
      kind === 'commit' && sha && (!title || title === sha)
        ? 'Commit ' + sha.slice(0, 8)
        : title || s.repository || 'Knowledge source',
    description: [s.repository, kind, s.state, s.author, date].filter(Boolean).join(' · '),
  };
}
