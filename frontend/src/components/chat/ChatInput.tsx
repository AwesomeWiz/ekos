import { FileCard } from './FileCard';
import { useEffect, useRef, useState } from 'react';
import { ArrowUp, Paperclip } from 'lucide-react';
import { api, type Mention } from '../../services/api';
import type { Submit } from '../../hooks/useChat';
import { useAuth } from '../../hooks/useAuth';

import { useLimits, validateFiles } from './uploadLimits';

export function ChatInput({
  placeholder = 'Ask EKOS anything...',
  onSubmit,
  disabled = false,
}: {
  placeholder?: string;
  onSubmit: Submit;
  disabled?: boolean;
}) {
  const { token } = useAuth();
  const { policy, accept, label, failed, retry } = useLimits(token);
  const [question, setQuestion] = useState('');
  const [files, setFiles] = useState<File[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [items, setItems] = useState<Mention[]>([]);
  const [selection, setSelection] = useState<Mention>();
  const [active, setActive] = useState(0);
  const [notice, setNotice] = useState('');
  const [dismiss, setDismiss] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const term =
    token && !files.length && !dismiss && !selection
      ? question.match(/(?:^|\s)@([^@\n]{2,64})$/)?.[1]?.trim()
      : '';
  useEffect(() => {
    const el = input.current;
    if (el) {
      el.style.height = '28px';
      el.style.height = el.scrollHeight + 'px';
      el.style.overflowY = el.scrollHeight > el.clientHeight ? 'auto' : 'hidden';
    }
    setItems([]);
    setActive(0);
    setNotice('');
    if (!token || !term || term.length < 2) return;
    const controller = new AbortController();
    setNotice('Finding matches…');
    const timer = setTimeout(
      () =>
        void api
          .suggest(token, term, controller.signal)
          .then((rows) => {
            if (!controller.signal.aborted) {
              setItems(rows);
              setNotice(rows.length ? '' : 'No accessible matches');
            }
          })
          .catch(() => {
            if (!controller.signal.aborted)
              setNotice('Suggestions unavailable. You can still type a question.');
          }),
      250,
    );
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [question, term, token]);
  useEffect(() => {
    if (items.length) document.getElementById('option-' + active)?.scrollIntoView?.({ block: 'nearest' });
  }, [active, items]);
  function choose(item: Mention) {
    const next = question.slice(0, question.lastIndexOf('@')) + item.title + ' ';
    if (next.length > 2000) return;
    setQuestion(next);
    setSelection(item);
    setItems([]);
    input.current?.focus();
  }
  async function add(list: FileList | null) {
    if (!list?.length || disabled || busy || !token) return;
    const next = [...files, ...Array.from(list)];
    setBusy(true);
    try {
      validateFiles(next, policy);
      setFiles(next);
      setError('');
      setSelection(undefined);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to read this file.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <div
      className="composer"
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        void add(e.dataTransfer.files);
      }}
    >
      {failed && (
        <small>
          Upload limits unavailable.{' '}
          <button type="button" className="text-link" onClick={retry}>
            Retry
          </button>
        </small>
      )}
      {error && (
        <p role="alert" className="inline-error">
          {error}
        </p>
      )}
      {busy && <small role="status">Reading files…</small>}
      {files.length > 0 && (
        <div className="file-list">
          <small>{label} · Images are preview only. Files clear on reload.</small>
          <div className="preview-strip">
            {files.map((f) => (
              <FileCard
                key={f.name}
                name={f.name}
                file={f}
                policy={policy}
                size={f.size}
                remove={() => {
                  setFiles(files.filter((x) => x !== f));
                  setError('');
                }}
              />
            ))}
          </div>
        </div>
      )}
      {selection && (
        <small>
          Selected wording from {selection.repository} · {selection.kind}. Access is checked again on send.
        </small>
      )}
      {(notice || items.length > 0) && (
        <div className="matches" id="matches" role="listbox" aria-label="Accessible matches">
          {notice && <span role="status">{notice}</span>}
          {items.map((m, i) => (
            <button
              key={m.id}
              id={'option-' + i}
              role="option"
              aria-selected={i === active}
              onClick={() => choose(m)}
            >
              {m.title}
              <small>
                {m.repository} · {m.kind}
              </small>
            </button>
          ))}
        </div>
      )}
      <form
        className="chat-input"
        onSubmit={async (e) => {
          e.preventDefault();
          if (disabled || busy || !question.trim()) return;
          if (!files.length) {
            onSubmit(question.trim(), undefined, selection);
            setQuestion('');
            setSelection(undefined);
            return;
          }
          setBusy(true);
          try {
            onSubmit(question.trim(), validateFiles(files, policy));
            setQuestion('');
            setFiles([]);
            setError('');
          } catch {
            setError('Unable to read this file. Remove it and retry.');
          } finally {
            setBusy(false);
          }
        }}
      >
        <input
          type="file"
          hidden
          multiple
          ref={picker}
          accept={accept}
          onChange={(e) => {
            void add(e.target.files);
            e.target.value = '';
          }}
        />
        <button
          className="attachment-button"
          type="button"
          disabled={!token || !policy || disabled || busy}
          aria-label={token ? 'Attach files' : 'Sign in to attach files'}
          title={label}
          onClick={() => picker.current?.click()}
        >
          <Paperclip size={21} />
        </button>
        <textarea
          ref={input}
          rows={1}
          aria-label={placeholder}
          placeholder={placeholder}
          value={question}
          maxLength={2000}
          aria-autocomplete="list"
          aria-controls={items.length ? 'matches' : undefined}
          aria-activedescendant={items.length ? 'option-' + active : undefined}
          onPaste={(e) => {
            if (e.clipboardData.files.length) {
              e.preventDefault();
              void add(e.clipboardData.files);
            }
          }}
          onChange={(e) => {
            setQuestion(e.target.value);
            setDismiss(false);
            if (selection && !e.target.value.includes(selection.title)) setSelection(undefined);
          }}
          onKeyDown={(e) => {
            if (e.nativeEvent.isComposing || e.keyCode === 229) return;
            if (e.key === 'Escape') {
              setDismiss(true);
              return;
            }
            if (items.length && ['ArrowUp', 'ArrowDown'].includes(e.key)) {
              e.preventDefault();
              setActive((active + items.length + (e.key === 'ArrowDown' ? 1 : -1)) % items.length);
              return;
            }
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              if (items[active]) choose(items[active]);
              else e.currentTarget.form?.requestSubmit();
            }
          }}
          disabled={disabled || busy}
        />
        <button
          className="send-button"
          type="submit"
          aria-label="Send message"
          disabled={disabled || busy || !question.trim()}
        >
          <ArrowUp size={21} />
        </button>
      </form>
    </div>
  );
}
