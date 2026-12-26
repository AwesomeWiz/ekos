import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Minus, Plus, X } from 'lucide-react';
import { displaySize, extension, imageTypes, policies } from './uploadLimits';
import { renderLocal } from './previewRender';
import type { UploadLimits } from '../../services/api';

const Markdown = lazy(() => import('./AnswerMarkdown'));
function Content({
  file,
  large = false,
  page = 1,
  pages,
  policy,
}: {
  file: File;
  large?: boolean;
  page?: number;
  pages?: (count: number) => void;
  policy?: UploadLimits;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [text, setText] = useState('');
  const [rows, setRows] = useState<string[][]>([]);
  const [status, setStatus] = useState('Rendering…');
  const ext = extension(file);
  const graphic = ext === 'pdf' || imageTypes.includes(ext);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    async function read() {
      if (graphic) {
        if (!policy) throw Error();
        const count = await renderLocal(file, policy, canvas.current!, page, large, signal);
        if (!signal.aborted) pages?.(count);
      } else {
        const max = large ? 32768 : 1024;
        const raw = await file.slice(0, max).text();
        if (ext === 'csv') {
          const csv = await import('papaparse');
          const parsed = csv.default.parse<string[]>(raw, {
            preview: large ? 100 : 5,
            delimiter: ',',
            skipEmptyLines: true,
          });
          if (!signal.aborted) setRows(parsed.data.map((row) => row.slice(0, large ? 64 : 4)));
        } else if (!signal.aborted) setText(raw + (file.size > max ? '…' : ''));
      }
      if (!signal.aborted) setStatus('');
    }
    read().catch(() => {
      if (!signal.aborted) setStatus('Preview unavailable. Check file type, encryption and limits.');
    });
    return () => controller.abort();
  }, [file, graphic, ext, page, large, pages, policy]);
  return (
    <>
      {status && <span role="status">{status}</span>}
      {graphic ? (
        <canvas
          hidden={!!status}
          aria-label={ext === 'pdf' ? 'PDF page ' + page : 'Image preview'}
          ref={canvas}
        />
      ) : ext === 'csv' ? (
        <table>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i}>
                {row.map((cell, j) => (
                  <td key={j}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      ) : ext === 'md' ? (
        <Suspense fallback="Rendering…">
          <Markdown text={text} />
        </Suspense>
      ) : (
        <pre>{text}</pre>
      )}
      {large && !graphic && file.size > 32768 && <small>Showing a limited preview of this file.</small>}
    </>
  );
}

export function FileCard({
  name,
  size,
  file,
  remove,
  policy,
}: {
  name: string;
  size?: number;
  file?: File;
  remove?: () => void;
  policy?: UploadLimits;
}) {
  const modal = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(1);
  const [zoom, setZoom] = useState(100);
  const ext = name.split('.').pop()!.toLowerCase();
  const limits = policy || (file && policies.get(file));
  const label = (
    <span className="file-caption">
      <strong title={name}>{name}</strong>
      <small>
        {ext.toUpperCase()} · {size ? displaySize(size) : ''}
      </small>
    </span>
  );
  if (!file) return <div className="file-card">{label}Preview unavailable</div>;
  return (
    <div className="file-card">
      <button
        className="file-open"
        type="button"
        aria-label={'Preview ' + name}
        onClick={() => {
          setOpen(true);
          modal.current?.showModal();
        }}
      >
        <div className={'miniature miniature-' + ext}>
          <Content file={file} policy={limits} pages={setPages} />
        </div>
        {label}
      </button>
      {remove && (
        <button className="remove" type="button" aria-label={'Remove ' + name} onClick={remove}>
          <X size={14} />
        </button>
      )}
      <dialog
        ref={modal}
        aria-label={name}
        onClose={() => {
          setOpen(false);
          setZoom(100);
          setPage(1);
        }}
      >
        <header>
          <strong title={name}>{name}</strong>
          <button type="button" aria-label="Close preview" onClick={() => modal.current?.close()}>
            <X size={19} />
          </button>
        </header>
        <div className="preview-controls">
          {ext === 'pdf' && (
            <>
              <button
                title="Previous page"
                aria-label="Previous page"
                disabled={page <= 1}
                onClick={() => setPage(page - 1)}
              >
                <ChevronLeft size={17} />
              </button>
              <span aria-live="polite">
                {page} / {pages}
              </span>
              <button
                title="Next page"
                aria-label="Next page"
                disabled={page >= pages}
                onClick={() => setPage(page + 1)}
              >
                <ChevronRight size={17} />
              </button>
            </>
          )}
          <button
            title="Zoom out"
            aria-label="Zoom out"
            disabled={zoom <= 50}
            onClick={() => setZoom(zoom - 25)}
          >
            <Minus size={16} />
          </button>
          <span>{zoom}%</span>
          <button
            title="Zoom in"
            aria-label="Zoom in"
            disabled={zoom >= 250}
            onClick={() => setZoom(zoom + 25)}
          >
            <Plus size={16} />
          </button>
        </div>
        <div className="preview-body" key={page}>
          {open && (
            <div
              className={'preview-page ' + (ext === 'pdf' ? 'pdf-sheet' : '')}
              style={{
                width: zoom + '%',
                fontSize: zoom + '%',
                ...(ext === 'pdf' ? { maxWidth: zoom * 0.49 + 'dvh' } : {}),
              }}
            >
              <Content large file={file} page={page} pages={setPages} policy={limits} />
            </div>
          )}
        </div>
      </dialog>
    </div>
  );
}
