import type { GraphNodeData } from '../../services/api';

export function graphNodeLabel(node: GraphNodeData): string {
  return node.type === 'Commit' && node.description.trim()
    ? node.description.trim().split(/\r?\n/)[0]
    : node.type==='Commit' && /^[a-f0-9]{10,64}$/i.test(node.name) ? 'Commit '+node.name.slice(0,8) : node.name;
}
