import { FileCard } from '../components/chat/FileCard';
import { WaitingStatus } from '../components/chat/WaitingStatus';
import { sourceLabel } from '../components/chat/sourceLabel';
import { BookOpen, Copy, RotateCcw, Pencil, Trash2 } from 'lucide-react';
import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { ArrowUpRight } from 'lucide-react';
import { Link, useParams } from 'react-router-dom';
import { AppShell } from '../components/layout/AppShell';
import { RightPanel } from '../components/layout/RightPanel';
import { ContextSources } from '../components/chat/ContextSources';
import { ChatInput } from '../components/chat/ChatInput';
import { useChat } from '../hooks/useChat';
import { useAuth } from '../hooks/useAuth';
import { chatSourceUrl } from '../services/api';

const AnswerMarkdown = lazy(() => import('../components/chat/AnswerMarkdown'));

function citedParagraph(
  paragraph: string,
  sources: Parameters<typeof chatSourceUrl>[0][],
  inspect: (n: number) => void,
) {
  if (/^## (Summary|Relationships|Documentation|Page|Diagram|Table)$/.test(paragraph))
    return <strong>{paragraph.slice(3)}</strong>;
  if (paragraph.startsWith('Coverage is limited to ')) return <em>{paragraph}</em>;
  if (paragraph === '## Documentation excerpts (partial)') return <strong>{paragraph.slice(3)}</strong>;
  const multiple = /^(The recorded .+?\.)((?: \[S[1-9]\d*\]){2,32})$/u.exec(paragraph);
  if (multiple)
    return (
      <>
        {multiple[1]}
        {multiple[2]
          .trim()
          .split(' ')
          .map((label, i) => {
            const source = sources[Number(label.slice(2, -1)) - 1];
            const url = source && chatSourceUrl(source);
            return (
              <span key={i}>
                {' '}
                {url ? (
                  <a href={url} target="_blank" rel="noopener noreferrer">
                    {label}
                  </a>
                ) : (
                  <button className="citation" onClick={() => inspect(Number(label.slice(2, -1)))}>
                    {label}
                  </button>
                )}
              </span>
            );
          })}
      </>
    );
  if (paragraph === 'Documentation excerpts') return <strong>{paragraph}</strong>;
  const excerpt = /^\[S([1-9]\d*)\] (.+)$/u.exec(paragraph);
  const fact = /^(The recorded .+) \[S([1-9]\d*)\]$/u.exec(paragraph);
  const sourceNumber = Number(excerpt?.[1] ?? fact?.[2]);
  const source = sources[sourceNumber - 1];
  if (!source)
    return paragraph.split(/(\[S[1-9]\d*\])/).map((part, i) => {
      const n = Number(part.slice(2, -1));
      return i % 2 && sources[n - 1] ? (
        <button className="citation" key={i} onClick={() => inspect(n)}>
          {part}
        </button>
      ) : (
        part
      );
    });
  const url = chatSourceUrl(source);
  const ref = url ? (
    <a href={url} target="_blank" rel="noopener noreferrer">
      [S{sourceNumber}]
    </a>
  ) : (
    <button className="citation" onClick={() => inspect(sourceNumber)}>
      [S{sourceNumber}]
    </button>
  );
  return excerpt ? (
    <>
      {ref} {excerpt[2]}
    </>
  ) : (
    <>
      {fact?.[1]} {ref}
    </>
  );
}

export function ChatPage() {
  const { conversationId } = useParams();
  const { error: authError } = useAuth();
  const { conversations, sendFollowUp, rename, remove, stop } = useChat();
  const chat = conversations.find((conversation) => conversation.id === conversationId);
  const initialTurns = useRef(
    new Set(chat?.turns.filter((turn) => turn.answer !== null).map((turn) => turn.id)),
  );
  const initialConversation = useRef(chat?.id);
  if (initialConversation.current !== chat?.id) {
    initialConversation.current = chat?.id;
    initialTurns.current = new Set(chat?.turns.filter((turn) => turn.answer !== null).map((turn) => turn.id));
  }
  const viewport = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const [citation, setCitation] = useState(0);
  const [picked, pick] = useState('');
  const [copy, feedback] = useState('');
  const [failed, fail] = useState('');
  const last = chat?.turns.at(-1);
  const context = chat?.turns.find((t) => t.id === picked) || last;
  useEffect(() => pick(''), [last?.id]);
  function inspect(id: string, number = 0) {
    setCitation(number);
    pick(id);
    document.querySelector<HTMLButtonElement>('.right-toggle[aria-expanded="false"]')?.click();
    requestAnimationFrame(() =>
      document
        .querySelector<HTMLElement>(number ? '[data-citation="' + number + '"]' : '.context-card')
        ?.focus(),
    );
  }
  useEffect(() => {
    follow.current = true;
  }, [chat?.id, last?.id]);
  useEffect(() => {
    const el = viewport.current;
    if (!el) return;
    function pin() {
      if (el && follow.current) el.scrollTop = el.scrollHeight;
    }
    pin();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(pin);
    observer.observe(el);
    observer.observe(el.firstElementChild!);
    return () => observer.disconnect();
  }, [chat?.id, last?.id, last?.answer]);
  if (!chat)
    return (
      <AppShell>
        <div className="empty-page">
          <h1>Conversation not found</h1>
          {authError ? (
            <>
              <p className="inline-error" role="alert">
                {authError}
              </p>
              <Link to="/login" className="text-link">
                Sign in
              </Link>
            </>
          ) : (
            <p className="state-message">This conversation is not saved in this browser session.</p>
          )}
          <Link to="/" className="text-link">
            Start a new chat →
          </Link>
        </div>
      </AppShell>
    );
  return (
    <AppShell
      className="chat-page"
      rightPanel={
        <RightPanel label="Conversation context">
          <ContextSources
            key={context?.id}
            selected={picked === context?.id ? citation : 0}
            sources={context?.sources || []}
            loading={context?.answer === null}
            cited={context?.citedEvidence}
          />
        </RightPanel>
      }
    >
      <header className="thread-head">
        <strong>{chat.title}</strong>
        <button
          aria-label="Rename conversation"
          title="Rename conversation"
          onClick={() => rename(chat.id, window.prompt('Conversation title', chat.title) || '')}
        >
          <Pencil size={16} />
        </button>
        <button
          aria-label="Delete conversation"
          title="Delete conversation"
          onClick={() => {
            if (window.confirm('Delete this conversation from this tab?')) remove(chat.id);
          }}
        >
          <Trash2 size={16} />
        </button>
      </header>
      <div
        className="conversation"
        aria-label="Conversation"
        tabIndex={0}
        ref={viewport}
        onScroll={(e) => {
          const el = e.currentTarget;
          follow.current = el.scrollHeight - el.clientHeight - el.scrollTop < 40;
        }}
      >
        <div className="reading-column">
          {chat.turns.map((turn) => (
            <div className={`chat-turn ${initialTurns.current.has(turn.id) ? '' : 'new-turn'}`} key={turn.id}>
              <div className="user-message">
                {turn.question}
                {turn.names?.length ? (
                  <div className="sent-files">
                    {turn.names.map((name, i) => (
                      <FileCard key={name} name={name} size={turn.sizes?.[i]} file={turn.files?.[i]} />
                    ))}
                  </div>
                ) : null}
              </div>
              <div
                className="assistant-message"
                onClick={(e) => {
                  const link = (e.target as HTMLElement).closest('.answer-copy a');
                  if (link) inspect(turn.id, Number(link.textContent?.match(/\d+/)?.[0] || 0));
                }}
              >
                <div>
                  {turn.answer === null ? (
                    <div className="tools">
                      {turn.names?.length ? (
                        <span role="status">
                          {turn.progress === 100 ? 'Inspecting files…' : `Uploading · ${turn.progress ?? 0}%`}
                        </span>
                      ) : (
                        <WaitingStatus />
                      )}
                      <button onClick={() => stop(turn.id)}>Stop waiting</button>
                    </div>
                  ) : (
                    <>
                      <div
                        className={turn.mode === 'error' ? 'inline-error' : 'answer-copy'}
                        role={turn.mode === 'error' ? 'alert' : undefined}
                      >
                        {!turn.citedEvidence && turn.mode === 'chat' ? (
                          <Suspense fallback={<p>{turn.answer}</p>}>
                            <AnswerMarkdown text={turn.answer} />
                          </Suspense>
                        ) : (
                          turn.answer
                            .split('\n\n')
                            .map((paragraph, index) => (
                              <p key={index}>
                                {turn.citedEvidence
                                  ? citedParagraph(paragraph, turn.sources, (n) => inspect(turn.id, n))
                                  : paragraph}
                              </p>
                            ))
                        )}
                      </div>
                      {turn.mode !== 'sign-in' && (
                        <div className="tools">
                          {turn.mode === 'chat' && (
                            <button
                              onClick={async () => {
                                try {
                                  await navigator.clipboard.writeText(
                                    turn.answer!.replace(
                                      /^## (Documentation excerpts \(partial\)|Summary|Relationships|Documentation|Table|Diagram|Page)$/gm,
                                      '$1',
                                    ),
                                  );
                                  feedback(turn.id);
                                  fail('');
                                  setTimeout(() => feedback(''), 1800);
                                } catch {
                                  fail(turn.id);
                                }
                              }}
                            >
                              <Copy size={15} />
                              {copy === turn.id ? 'Copied' : 'Copy'}
                            </button>
                          )}
                          {failed === turn.id && (
                            <span role="alert">Select the text to copy it manually.</span>
                          )}
                          {!turn.cleared && (!turn.names?.length || turn.files) && (
                            <button
                              disabled={last?.answer === null}
                              onClick={() => sendFollowUp(chat.id, turn.question, turn.files, turn.mention)}
                            >
                              <RotateCcw size={15} />
                              {turn.mode === 'error' ? 'Retry' : 'Ask again'}
                            </button>
                          )}
                          {!!turn.sources.length && (
                            <button onClick={() => inspect(turn.id)}>
                              <BookOpen size={15} />
                              Inspect sources
                            </button>
                          )}
                        </div>
                      )}
                      {turn.mode === 'sign-in' && (
                        <Link className="text-link" to="/login">
                          Sign in →
                        </Link>
                      )}
                      {!!turn.sources.length && (
                        <section className="retrieved-knowledge" aria-label="Sources">
                          <h2>Sources</h2>
                          {turn.sources.map((source, index) => {
                            const url = chatSourceUrl(source);
                            return (
                              <article className="retrieval-result" key={index}>
                                <h3>{sourceLabel(source).title}</h3>
                                <p className="item-meta">{sourceLabel(source).description}</p>
                                <p className="retrieved-text">{source.snippet}</p>
                                {(source.locator || source.revision || url?.includes('/commit/')) && (
                                  <details>
                                    <summary>Technical details</summary>
                                    {source.locator && !source.revision && (
                                      <p>Evidence reference {source.locator}</p>
                                    )}
                                    {source.authored_at && <p>Authored {source.authored_at}</p>}
                                    {source.committed_at && <p>Committed {source.committed_at}</p>}
                                    {source.revision && (
                                      <p>
                                        Revision {source.revision} · {source.locator} · SHA-256{' '}
                                        {source.sha256}
                                      </p>
                                    )}
                                    {url?.includes('/commit/') && (
                                      <p>Commit SHA {url.split('/commit/')[1]}</p>
                                    )}
                                  </details>
                                )}
                                {url && (
                                  <a
                                    className="text-link"
                                    href={url}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                  >
                                    View source <ArrowUpRight size={14} />
                                  </a>
                                )}
                              </article>
                            );
                          })}
                        </section>
                      )}
                    </>
                  )}
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
      <div className="follow-up-composer">
        <ChatInput
          key={chat.id}
          placeholder="Ask a follow-up..."
          disabled={last?.answer === null}
          onSubmit={(question, files, mention) => sendFollowUp(chat.id, question, files, mention)}
        />
      </div>
    </AppShell>
  );
}
