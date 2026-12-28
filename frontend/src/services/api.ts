// These contracts mirror backend/schemas and the routes registered in backend/main.py.
export interface TokenResponse { access_token: string; token_type: string }
export interface UserProfile { id: string; full_name: string; email: string; role: string | null; organization: string | null; organization_id?:string|null; permissions: { resource: string; action: string }[] }
export interface Connector {
  id: string; name: string; type: string; status: string;
  organization_id: string | null; created_at: string;
  configuration: { id: string; connector_id: string; api_url: string | null; sync_interval: string | null; last_sync: string | null } | null;
}
export interface ConnectorTestResult { status: string; connector: string; account?: string | null; details?: string | null }
export interface IndexingSummary { status: 'indexed' | 'error'; documents_indexed: number; chroma_total: number | null; error: string | null }
export interface ConnectorSyncResult { status: string; connector: string; repository?: string | null; default_branch?: string | null; branches?: number | null; commits?: number | null; issues?: number | null; synced_at?: string | null; records_processed?: number; documents_indexed?: number; graph_nodes_updated?: number; indexing?: IndexingSummary | null }
export interface SearchResult { document_id: string; text: string; metadata: Record<string, string | number | boolean>; distance: number }
export interface SearchResponse { query: string; results: SearchResult[]; document_count: number }
export interface SearchStatus { collection: string; document_count: number; embedding_model: string }
export interface ManagedUser { id: string; full_name: string; email: string; role_id: string | null; organization_id: string | null; status: boolean; created_at: string }
export interface UserRole { id: string; role_name: string }
export interface GraphNodeData { id: string; name: string; type: string; description: string }
export interface GraphEdgeData { source: string; target: string; relationship: string }
export interface GraphResponse { nodes: GraphNodeData[]; edges: GraphEdgeData[] }
interface GraphApiResponse { nodes: { id: string; label: string; type: 'User' | 'Commit' | 'Repository' | 'Issue' | 'PullRequest'; description?: string }[]; edges: GraphEdgeData[] }
const graphDisplayTypes = { User: 'Person', Commit: 'Commit', Repository: 'GitHub Repository', Issue: 'GitHub Issue', PullRequest: 'GitHub Pull Request' };

export interface NewUser { full_name: string; email: string; password: string; role_id: string }

export interface Mention { reviewEntity?:string; id:string; title:string; repository:string; kind:string }
export type Attachment = File;
export interface UploadLimits {
 types: Record<string,number>; count:number; total:number; pages:number; pixels:number;
 uploadSeconds:number; workSeconds:number;
}
export interface Inspection { name:string; revision:string; sha256:string; units:number; bytes:number }
export interface ChatSource { author?:string|null; authored_at?:string|null; committed_at?:string|null; state?:string|null; sha256?:string; revision?:string; locator?:string; title?: string | null; source?: string | null; connector?: string | null; entity_type?: string | null; type?: string | null; url?: string | null; repository?: string | null; snippet: string }
export interface GraphRelationship { source: string; relationship: string; target: string }
export interface ChatResponse { answer: string; sources: ChatSource[]; graph_context: GraphRelationship[]; cited_evidence?: boolean }
export function chatSourceUrl(source: ChatSource): string | undefined {
  return sourceUrl({ document_id: '', text: '', distance: 0, metadata: { url: source.url || '' } });
}

export function sourceUrl(result: SearchResult): string | undefined {
  const value = result.metadata.url;
  if (typeof value !== 'string') return undefined;
  try { const url = new URL(value); return ['https:', 'http:'].includes(url.protocol) ? url.href : undefined; } catch { return undefined; }
}

export class ApiError extends Error {
  constructor(message: string, public status = 0) { super(message); this.name = 'ApiError'; }
}

const baseUrl = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');
const prefix = (import.meta.env.VITE_API_PREFIX || '/api').replace(/\/$/, '');
export const SESSION_EXPIRED_EVENT = 'ekos:session-expired';

interface RequestOptions { method?: 'DELETE' | 'GET' | 'POST' | 'PUT'; body?: unknown; token?: string; signal?: AbortSignal; timeoutMs?: number }
async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const controller = new AbortController();
  let timedOut = false;
  const abort = () => controller.abort();
  options.signal?.addEventListener('abort', abort, { once: true });
  if (options.signal?.aborted) controller.abort();
  const timeout = setTimeout(() => { timedOut = true; controller.abort(); }, options.timeoutMs ?? 10000);
  try {
    const response = await fetch(`${baseUrl}${prefix}${path}`, {
      method: options.method || 'GET', signal: controller.signal,
      headers: { Accept: 'application/json', ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...(options.token ? { Authorization: `Bearer ${options.token}` } : {}) },
      ...(options.body ? { body: JSON.stringify(options.body) } : {}),
    });
    if (!response.ok) {
      const detail = (await response.json().catch(() => null) as { detail?: unknown } | null)?.detail;
      if (response.status === 401 && options.token) window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT, { detail: options.token }));
      if (response.status === 401) throw new ApiError(options.token ? 'Your session has expired. Please sign in again.' : 'Incorrect email or password.', 401);
      if (response.status === 403) throw new ApiError('Your account does not have access to this resource.', 403);
      if (path.startsWith('/workspace/')) throw new ApiError(({408:'Processing timed out. Try a smaller file.',413:'Upload too large.',422:'Check the file format, size and duplicate content. Use an unencrypted document.',429:'Processing is busy. Try again shortly.'} as Record<number,string>)[response.status] || 'This workspace operation is unavailable. Check your configuration.', response.status);
      if (response.status === 422) throw new ApiError('Please check the information you entered.', 422);
      throw new ApiError(typeof detail === 'string' && detail.length<200 && !/traceback|sqlalchemy|password|token|secret|https?:|\n|exception/i.test(detail) ? detail : `The EKOS backend could not complete this request (${response.status}). Please try again.`, response.status);
    }
    if(response.status===204)return undefined as T;
    return await response.json() as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (options.signal?.aborted) throw error;
    if (timedOut) throw new ApiError('The EKOS backend took too long to respond. Please try again.');
    throw new ApiError('Unable to reach the EKOS backend.');
  } finally {
    clearTimeout(timeout);
    options.signal?.removeEventListener('abort', abort);
  }
}

export const api = {
  operations: (token:string, signal:AbortSignal)=>request<{database:string;backend:string;model:string;embeddings:string;environment:string;pdf_package:boolean;controlled:boolean;github_scope?:string;chat_path?:string}>('/workspace/operations',{token,signal}),
  suggest: (token:string, query:string, signal:AbortSignal)=>request<Mention[]>('/workspace/suggest',{token,signal,method:'POST',body:{query}}),
  attachmentLimits:(token:string,signal?:AbortSignal)=>request<UploadLimits>('/workspace/attachment-limits',{token,signal}),
  inspect: async (token:string, conversation:string, question:string, files:Attachment[], signal:AbortSignal, library=false, progress?:(percent:number)=>void)=>{
    const limits=await api.attachmentLimits(token,signal)
    if(signal.aborted)throw new DOMException('Cancelled','AbortError')
    const body=new FormData()
    body.append('conversation',conversation)
    body.append('question',question)
    for(const file of files)body.append('files',file,file.name)
    return new Promise<ChatResponse & {inventory:Inspection[]}>((resolve,reject)=>{
      const xhr=new XMLHttpRequest()
      xhr.open('POST',baseUrl+prefix+'/workspace/'+(library?'validate':'attachments'))
      xhr.timeout=(limits.uploadSeconds+limits.workSeconds+10)*1000
      xhr.responseType='json'
      xhr.setRequestHeader('Authorization','Bearer '+token)
      const abort=()=>xhr.abort()
      signal.addEventListener('abort',abort,{once:true})
      xhr.onloadend=()=>signal.removeEventListener('abort',abort)
      xhr.upload.onprogress=e=>{if(e.lengthComputable)progress?.(Math.floor(e.loaded*100/e.total))}
      xhr.upload.onload=()=>progress?.(100)
      xhr.onerror=()=>reject(new ApiError('Upload interrupted. Check your connection and retry.'))
      xhr.ontimeout=()=>reject(new ApiError('Upload timed out. Try fewer files.'))
      xhr.onabort=()=>reject(new DOMException('Cancelled','AbortError'))
      xhr.onload=()=>{
        if(xhr.status===200 && xhr.response)return resolve(xhr.response)
        if(xhr.status===401)window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT,{detail:token}))
        const errors:Record<number,string>={401:'Sign in again.',403:'File inspection is unavailable for this session.',408:'Processing timed out. Try fewer pages.',413:'Upload exceeds current limits. Remove files and retry.',422:'Check file contents, duplicates, dimensions and extraction limits. PDFs must be unencrypted.',429:'File processing is busy. Retry shortly.'}
        reject(new ApiError(errors[xhr.status]||'Inspection unavailable. Check the workspace configuration.',xhr.status))
      }
    xhr.send(body)
    })
  },

  disconnect: (token:string,id:string)=>request<void>('/connectors/'+encodeURIComponent(id),{token,method:'DELETE'}),
  register: (token:string,name:string,type:string)=>request<Connector>('/connectors',{token,method:'POST',body:{name,type}}),
  rename: (token:string,id:string,name:string)=>request<Connector>('/connectors/'+encodeURIComponent(id),{token,method:'PUT',body:{name}}),
  getGraph: (token: string, signal?: AbortSignal) => request<GraphApiResponse>('/graph', { token, signal, timeoutMs: 15000 }).then(response => ({
    nodes: response.nodes.map(node => ({ id: node.id, name: node.label, type: graphDisplayTypes[node.type], description: node.description || '' })),
    edges: response.edges,
  })),
  getUsers: (token: string, signal?: AbortSignal) => request<ManagedUser[]>('/users', { token, signal }),
  getUserRoles: (token: string, signal?: AbortSignal) => request<UserRole[]>('/users/roles', { token, signal }),
  createUser: (token: string, body: NewUser, signal?: AbortSignal) => request<ManagedUser>('/users', { method: 'POST', token, body, signal }),
  updateUser: (token: string, id: string, body: { role_id?: string; status?: boolean }, signal?: AbortSignal) => request<ManagedUser>(`/users/${encodeURIComponent(id)}`, { method: 'PUT', token, body, signal }),
  chat: (token: string, message: string, signal?: AbortSignal, previousMessage?: string, detail='standard', reviewEntity?:string) => request<ChatResponse>('/chat', { method: 'POST', token, body: { message, ...(reviewEntity ? {review_entity:reviewEntity}:{}), ...(detail === "standard" ? {} : {detail}), ...(previousMessage ? { previous_message: previousMessage } : {}) }, signal, timeoutMs: 180000 }),
  login: (email: string, password: string) => request<TokenResponse>('/login', { method: 'POST', body: { email, password } }),
  logout: () => request<{ message: string; details: string }>('/logout', { method: 'POST' }),
  getProfile: (token: string, signal?: AbortSignal) => request<UserProfile>('/profile', { token, signal }),
  getConnectors: (token: string, signal?: AbortSignal) => request<Connector[]>('/connectors', { token, signal }),
  testConnector: (token: string, id: string) => request<ConnectorTestResult>(`/connectors/${encodeURIComponent(id)}/test`, { method: 'POST', token, timeoutMs: 20000 }),
  syncConnector: (token: string, id: string) => request<ConnectorSyncResult>(`/connectors/${encodeURIComponent(id)}/sync`, { method: 'POST', token, timeoutMs: 300000 }),
  semanticSearch: (token: string, query: string, topK = 5, signal?: AbortSignal) => request<SearchResponse>('/search', { method: 'POST', token, body: { query, top_k: topK }, signal, timeoutMs: 120000 }),
  getSearchStatus: (token: string, signal?: AbortSignal) => request<SearchStatus>('/search/status', { token, signal }),
};
