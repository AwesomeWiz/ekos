import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from './useAuth';
import { api, type Attachment, type Mention, type ChatSource, type GraphRelationship } from '../services/api';

export interface ChatTurn {
  id: string;
  question: string;
  answer: string | null;
  cleared?: boolean;
  files?: Attachment[];
  names?: string[];
  sizes?: number[];
  progress?: number;
  mention?: Mention;
  citedEvidence?: boolean;
  mode: 'chat' | 'error' | 'sign-in';
  sources: ChatSource[];
  graphContext: GraphRelationship[];
}
export interface Conversation {
  id: string;
  title: string;
  turns: ChatTurn[];
  example?: boolean;
}
export type Submit = (question: string, files?: Attachment[], mention?: Mention) => void;
interface ChatContextValue {
  rename: (id: string, title: string) => void;
  remove: (id: string) => void;
  stop: (turnId: string) => void;
  detail: string;
  setDetail: (s: string) => void;
  conversations: Conversation[];
  startChat: Submit;
  sendFollowUp: (id: string, question: string, files?: Attachment[], mention?: Mention) => void;
}
const ChatContext = createContext<ChatContextValue | null>(null);
function isTurn(value: unknown): value is ChatTurn {
  if (!value || typeof value !== 'object') return false;
  const turn = value as ChatTurn;
  return (
    !turn.files &&
    typeof turn.id === 'string' &&
    typeof turn.question === 'string' &&
    (typeof turn.answer === 'string' || turn.answer === null) &&
    ['chat', 'error', 'sign-in'].includes(turn.mode) &&
    Array.isArray(turn.sources) &&
    turn.sources.every((source) => source && typeof source.snippet === 'string') &&
    Array.isArray(turn.graphContext) &&
    turn.graphContext.every(
      (edge) =>
        edge && [edge.source, edge.relationship, edge.target].every((value) => typeof value === 'string'),
    )
  );
}
function readConversations(key: string): Conversation[] {
  try {
    const value: unknown = JSON.parse(sessionStorage.getItem(key) || 'null');
    if (Array.isArray(value))
      return value
        .filter(
          (item) =>
            item &&
            !item.example &&
            typeof item.id === 'string' &&
            typeof item.title === 'string' &&
            Array.isArray(item.turns) &&
            item.turns.every(isTurn),
        )
        .slice(0, 50);
  } catch {
    /* Unavailable or old sample history must not break chat. */
  }
  return [];
}

function SessionChats({ children, storageKey }: { children: ReactNode; storageKey: string }) {
  const [detail, setDetail] = useState('standard');
  const navigate = useNavigate();
  const { token } = useAuth();
  const [conversations, setConversations] = useState(() => readConversations(storageKey));
  const requests = useRef(new Map<string, AbortController>());
  useEffect(() => {
    try {
      sessionStorage.setItem(
        storageKey,
        JSON.stringify(
          conversations.map((c) => ({
            ...c,
            turns: c.turns.map((t) =>
              t.names?.length
                ? {
                    id: t.id,
                    question: 'Private attachment',
                    cleared: true,
                    mode: 'error',
                    answer: 'Files are cleared on reload. Attach them again.',
                    sources: [],
                    graphContext: [],
                  }
                : t.answer === null
                  ? { ...t, mode: 'error', answer: 'Request interrupted. Retry when ready.' }
                  : t,
            ),
          })),
        ),
      );
    } catch {
      /* React history remains usable. */
    }
  }, [conversations, storageKey]);
  useEffect(() => {
    const active = requests.current;
    return () => {
      active.forEach((controller) => controller.abort());
      active.clear();
    };
  }, [token]);
  useEffect(() => {
    for (const chat of conversations)
      for (const [index, turn] of chat.turns.entries()) {
        if (turn.answer !== null || requests.current.has(turn.id)) continue;
        const controller = new AbortController();
        requests.current.set(turn.id, controller);
        const finish = (update: Partial<ChatTurn>) => {
          if (!controller.signal.aborted)
            setConversations((chats) =>
              chats.map((item) => ({
                ...item,
                turns: item.turns.map((value) => (value.id === turn.id ? { ...value, ...update } : value)),
              })),
            );
        };
        if (!token) {
          finish({
            mode: 'sign-in',
            answer: 'Sign in to chat with your indexed knowledge.',
            sources: [],
            graphContext: [],
          });
          requests.current.delete(turn.id);
          continue;
        }
        const prior = chat.turns[index - 1];
        void (
          turn.files?.length
            ? api.inspect(token, chat.id, turn.question, turn.files, controller.signal, false, (progress) =>
                finish({ progress }),
              )
            : api.chat(
                token,
                turn.question,
                controller.signal,
                prior?.citedEvidence ? prior.question : undefined,
                detail,
                turn.mention?.reviewEntity,
              )
        )
          .then((response) => {
            finish({
              progress: undefined,
              mode: 'chat',
              answer: response.answer,
              citedEvidence: response.cited_evidence === true,
              sources: response.sources,
              graphContext: response.graph_context || [],
            });
          })
          .catch((reason) => {
            finish({
              mode: 'error',
              answer: reason instanceof Error ? reason.message : 'Chat could not be completed.',
              sources: [],
              graphContext: [],
            });
          })
          .finally(() => {
            if (requests.current.get(turn.id) === controller) requests.current.delete(turn.id);
          });
      }
  }, [conversations, token]);
  const pendingTurn = (question: string, files?: Attachment[], mention?: Mention): ChatTurn => ({
    files,
    sizes: files?.map((f) => f.size),
    names: files?.map((f) => f.name),
    mention,
    id: crypto.randomUUID(),
    question,
    answer: null,
    mode: 'chat',
    sources: [],
    graphContext: [],
  });
  const startChat: Submit = (question, files, mention) => {
    if (!question.trim()) return;
    const id = crypto.randomUUID();
    setConversations((chats) =>
      [
        {
          id,
          title: files?.length ? 'Private attachment' : question.trim().slice(0, 90),
          turns: [pendingTurn(question.trim(), files, mention)],
        },
        ...chats,
      ].slice(0, 50),
    );
    navigate(`/chat/${id}`);
  };
  const sendFollowUp = (id: string, question: string, files?: Attachment[], mention?: Mention) => {
    if (!question.trim()) return;
    setConversations((chats) =>
      chats.map((chat) =>
        chat.id !== id || chat.turns.some((turn) => turn.answer === null)
          ? chat
          : { ...chat, turns: [...chat.turns, pendingTurn(question.trim(), files, mention)] },
      ),
    );
  };
  function stop(turnId: string) {
    requests.current.get(turnId)?.abort();
    setConversations((cs) =>
      cs.map((c) => ({
        ...c,
        turns: c.turns.map((t) =>
          t.id === turnId
            ? { ...t, mode: 'error' as const, answer: 'Stopped waiting. Server processing may continue.' }
            : t,
        ),
      })),
    );
  }
  function remove(id: string) {
    conversations.find((c) => c.id === id)?.turns.forEach((t) => requests.current.get(t.id)?.abort());
    setConversations((cs) => cs.filter((c) => c.id !== id));
    navigate('/');
  }
  function rename(id: string, title: string) {
    if (title.trim())
      setConversations((cs) => cs.map((c) => (c.id === id ? { ...c, title: title.trim().slice(0, 90) } : c)));
  }
  return (
    <ChatContext.Provider
      value={{ conversations, rename, remove, stop, detail, setDetail, startChat, sendFollowUp }}
    >
      {children}
    </ChatContext.Provider>
  );
}
export function ChatProvider({ children }: { children: ReactNode }) {
  const { profile, loading } = useAuth();
  const key = `ekos.chats.${loading ? 'restoring' : profile ? JSON.stringify([profile.organization_id ?? profile.organization, profile.id]) : 'guest'}`;
  return (
    <SessionChats key={key} storageKey={key}>
      {children}
    </SessionChats>
  );
}
export function useChat() {
  const context = useContext(ChatContext);
  if (!context) throw new Error('useChat requires ChatProvider');
  return context;
}
