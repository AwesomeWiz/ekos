import type { UploadLimits } from '../../services/api';
import { extension } from './uploadLimits';

// Serialize decoding across the composer and submitted history.
let tail = Promise.resolve();
export function renderLocal(
  file: File,
  policy: UploadLimits,
  canvas: HTMLCanvasElement,
  page: number,
  large: boolean,
  signal: AbortSignal,
) {
  const task = tail.then(async () => {
    signal.throwIfAborted();
    if (extension(file) === 'pdf') {
      const pdf = await import('pdfjs-dist');
      const worker = await import('pdfjs-dist/build/pdf.worker.min.mjs?url');
      pdf.GlobalWorkerOptions.workerSrc = worker.default;
      signal.throwIfAborted();
      const data = await file.arrayBuffer();
      signal.throwIfAborted();
      const load = pdf.getDocument({
        data,
        maxImageSize: policy.pixels,
        canvasMaxAreaInBytes: 32 * 1024 ** 2,
        useWorkerFetch: false,
        useWasm: false,
        enableXfa: false,
        stopAtErrors: true,
      });
      load.onPassword = () => {
        void load.destroy();
      };
      const cancel = () => {
        void load.destroy();
      };
      const timer = setTimeout(cancel, 30000);
      signal.addEventListener('abort', cancel, { once: true });
      try {
        const doc = await load.promise;
        if (doc.numPages > policy.pages) throw Error('Page limit');
        const sheet = await doc.getPage(page);
        signal.throwIfAborted();
        const { width, height } = sheet.getViewport({ scale: 1 });
        const viewport = sheet.getViewport({ scale: (large ? 2200 : 320) / Math.max(width, height) });
        canvas.width = Math.ceil(viewport.width);
        canvas.height = Math.ceil(viewport.height);
        await sheet.render({ canvas, viewport, annotationMode: pdf.AnnotationMode.DISABLE }).promise;
        return doc.numPages;
      } finally {
        clearTimeout(timer);
        signal.removeEventListener('abort', cancel);
        await load.destroy();
      }
    }
    const [w, h] = await dimensions(file);
    if (!w || !h || w * h > policy.pixels || Math.max(w, h) > 16384) throw Error('Image dimensions');
    const scale = Math.min(1, (large ? 2400 : 360) / Math.max(w, h));
    const bitmap = await createImageBitmap(file, {
      resizeWidth: Math.max(1, Math.round(w * scale)),
      resizeHeight: Math.max(1, Math.round(h * scale)),
    });
    try {
      signal.throwIfAborted();
      canvas.width = bitmap.width;
      canvas.height = bitmap.height;
      canvas.getContext('2d')!.drawImage(bitmap, 0, 0);
      return 1;
    } finally {
      bitmap.close();
    }
  });
  tail = task.then(
    () => {},
    () => {},
  );
  return task;
}

async function dimensions(file: File) {
  const d = new DataView(await file.slice(0, 262144).arrayBuffer());
  const ext = extension(file);
  if (ext === 'png' && d.getUint32(0) === 0x89504e47 && d.getUint32(12) === 0x49484452)
    return [d.getUint32(16), d.getUint32(20)];
  if (ext === 'webp' && d.getUint32(0) === 0x52494646 && d.getUint32(8) === 0x57454250) {
    const type = d.getUint32(12);
    if (type === 0x56503858 && !(d.getUint8(20) & 2))
      return [1 + (d.getUint32(24, true) & 0xffffff), 1 + (d.getUint32(26, true) >>> 8)];
    if (type === 0x56503820) return [d.getUint16(26, true) & 16383, d.getUint16(28, true) & 16383];
    if (type === 0x5650384c)
      return [1 + (d.getUint32(21, true) & 16383), 1 + ((d.getUint32(21, true) >>> 14) & 16383)];
  }
  if (['jpg', 'jpeg'].includes(ext) && d.getUint16(0) === 0xffd8) {
    let i = 2;
    while (i + 9 < d.byteLength && d.getUint8(i) === 255) {
      const marker = d.getUint8(i + 1);
      if ([192, 193, 194].includes(marker)) return [d.getUint16(i + 7), d.getUint16(i + 5)];
      i += 2 + d.getUint16(i + 2);
    }
  }
  throw Error('Unsupported image header');
}
