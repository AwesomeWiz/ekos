import { useEffect, useState } from 'react';
import { api, type UploadLimits } from '../../services/api';

export const policies = new WeakMap<File, UploadLimits>();
export const imageTypes = ['png', 'jpeg', 'jpg', 'webp'];
export const extension = (file: File) => file.name.split('.').pop()!.toLowerCase();
export const displaySize = (size: number) =>
  size >= 1048576 ? Number((size / 1048576).toFixed(2)) + ' MiB' : Math.ceil(size / 1024) + ' KiB';
export function useLimits(token?: string | null, library = false) {
  const [policy, setPolicy] = useState<UploadLimits>();
  const [revision, retry] = useState(0);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    setPolicy(undefined);
    setFailed(false);
    if (token)
      void api
        .attachmentLimits(token, controller.signal)
        .then((value) => {
          if (!controller.signal.aborted && value?.types) {
            const types = Object.fromEntries(
              Object.entries(value.types).filter(([key]) => !library || !imageTypes.includes(key)),
            );
            setPolicy({ ...value, types });
          }
        })
        .catch(() => {
          if (!controller.signal.aborted) setFailed(true);
        });
    return () => controller.abort();
  }, [token, revision, library]);
  const types = Object.keys(policy?.types || {});
  const accept = types.map((k) => '.' + k).join(',');
  const groups = new Map<number, string[]>();
  for (const k of types) {
    const size = policy!.types[k];
    groups.set(size, [...(groups.get(size) || []), k.toUpperCase()]);
  }
  const label = policy
    ? Array.from(groups, ([size, list]) => list.join('/') + ' ' + displaySize(size)).join(' · ') +
      ' · Up to ' +
      policy.count +
      ' files, ' +
      displaySize(policy.total) +
      ' total'
    : 'Checking upload limits…';
  return { policy, accept, label, failed, retry: () => retry(revision + 1) };
}

export function validateFiles(files: File[], limits?: UploadLimits) {
  if (!limits) throw Error('Upload limits unavailable. Please retry.');
  if (files.length > limits.count) throw Error('Select at most ' + limits.count + ' files.');
  if (new Set(files.map((f) => f.name.toLowerCase())).size !== files.length)
    throw Error('Choose distinct filenames.');
  for (const file of files) {
    const ext = extension(file);
    const max = limits.types[ext];
    if (!file.size || !file.name.includes('.') || typeof max !== 'number' || file.name.length > 120)
      throw Error('Choose a nonempty supported file with a name up to 120 characters.');
    if (file.size > max) throw Error(file.name + ' exceeds the ' + displaySize(max) + ' limit.');
  }
  if (files.reduce((n, f) => n + f.size, 0) > limits.total)
    throw Error('Combined attachment limit is ' + displaySize(limits.total) + '.');
  files.forEach((file) => policies.set(file, limits));
  return files;
}
