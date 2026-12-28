import React, { useEffect, useState } from 'react';
import { FileText, Trash2, Upload } from 'lucide-react';
import { api } from '../lib/api';
import { useAuth } from '../context/AuthContext';

interface DocItem {
  id: string;
  filename: string;
  file_type: string;
  word_count: number;
  created_at: string;
}

// Last list seen in this tab, saved per account so it can show instantly.
function readCache(key: string): DocItem[] | null {
  try {
    const saved: unknown = JSON.parse(sessionStorage.getItem(key) || 'null');
    return Array.isArray(saved) ? (saved as DocItem[]) : null;
  } catch {
    return null;
  }
}

export function DocumentsPage() {
  const { user } = useAuth();
  const cacheKey = `lumina-docs:${user?.id ?? 'guest'}`;
  const [docs, setDocs] = useState<DocItem[]>(() => readCache(cacheKey) ?? []);
  const [loaded, setLoaded] = useState(() => readCache(cacheKey) !== null);
  const [loadError, setLoadError] = useState('');
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(0);
  const [status, setStatus] = useState('');
  const [errors, setErrors] = useState<string[]>([]);
  const [done, setDone] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const loadDocs = async () => {
    try {
      const res = await api.get<{ documents: DocItem[] }>('/documents?limit=200');
      setDocs(res.documents || []);
      try {
        sessionStorage.setItem(cacheKey, JSON.stringify(res.documents || []));
      } catch {
        // Storage can be unavailable; the page still works without it.
      }
      setLoadError('');
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : 'Could not fetch documents.');
    } finally {
      setLoaded(true);
    }
  };

  useEffect(() => {
    loadDocs();
  }, []);

  // Upload one at a time, and keep a message for every file that fails
  const handleFiles = async (files: File[]) => {
    if (busy || files.length === 0) return;
    setBusy(true);
    setDone(false);
    setErrors([]);
    const failed: string[] = [];
    for (const [i, file] of files.entries()) {
      const ext = file.name.split('.').pop()?.toLowerCase() || '';
      if (!['txt', 'pdf', 'docx', 'pptx'].includes(ext)) {
        failed.push(`${file.name}: only PDF, TXT, DOCX, and PPTX files are supported.`);
        continue;
      }
      setProgress(0);
      setStatus(`Uploading ${i + 1} of ${files.length}: ${file.name}`);
      try {
        const formData = new FormData();
        formData.append('file', file);
        await api.upload('/documents/upload', formData, setProgress);
        await loadDocs();
      } catch (err) {
        failed.push(`${file.name}: ${err instanceof Error ? err.message : 'Upload failed.'}`);
      }
    }
    const count = files.length - failed.length;
    setErrors(failed);
    setDone(count > 0 && failed.length === 0);
    setStatus(count > 0 ? `Uploaded ${count} of ${files.length} file${files.length === 1 ? '' : 's'}.` : '');
    setBusy(false);
  };

  const handleDelete = async (id: string) => {
    setErrors([]);
    setStatus('');
    setDone(false);
    try {
      await api.delete(`/documents/${id}`);
      setConfirmDeleteId(null);
      await loadDocs();
    } catch (err) {
      setErrors([err instanceof Error ? err.message : 'Delete failed.']);
    }
  };

  return (
    <div className="space-y-5">
      <div
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          handleFiles(Array.from(e.dataTransfer.files));
        }}
        className="card-surface p-6 text-center border-dashed border-2"
        style={{ borderColor: 'var(--border-color)' }}
      >
        <Upload className="w-8 h-8 mx-auto mb-3" style={{ color: 'var(--accent-color)' }} />
        <p className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>
          Add a PDF, TXT, DOCX, or PPTX study document
        </p>
        <p className="text-xs mt-1 mb-4" style={{ color: 'var(--text-muted)' }}>
          Your files are private to your account.
        </p>
        <label className={`inline-block px-4 py-2 rounded-xl text-sm font-semibold btn-accent cursor-pointer ${busy ? 'opacity-50' : ''}`}>
          Choose Files
          <input
            type="file"
            multiple
            accept=".pdf,.txt,.docx,.pptx"
            className="sr-only"
            disabled={busy}
            onChange={(e) => {
              const files = Array.from(e.target.files ?? []);
              e.target.value = '';
              handleFiles(files);
            }}
          />
        </label>
        <p className="text-xs mt-3" style={{ color: 'var(--text-muted)' }}>
          or drag files here
        </p>
        {busy && (
          <div className="mt-3">
            <progress className="w-full h-2" max={100} value={progress < 100 ? progress : undefined} aria-label="Upload progress" style={{ accentColor: 'var(--accent-color)' }} />
            <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
              {progress < 100 ? `${progress}%` : 'Reading your file…'}
            </p>
          </div>
        )}
        {done && (
          <svg viewBox="0 0 52 52" className="upload-tick w-16 h-16 mx-auto mt-3" aria-hidden="true">
            <circle cx="26" cy="26" r="23" pathLength="1" />
            <path d="M15 27l8 8 15-17" pathLength="1" />
          </svg>
        )}
        {status && <p role="status" className="text-xs mt-3 break-all" style={{ color: 'var(--accent-color)' }}>{status}</p>}
        {errors.map((message, i) => (
          <p key={i} role="alert" className="text-xs mt-2 text-red-400 break-words">{message}</p>
        ))}
      </div>

      <div className="card-surface p-5">
        <h2 className="text-base font-bold mb-3" style={{ color: 'var(--text-primary)' }}>
          My Documents{loaded && !loadError ? ` (${docs.length})` : ''}
        </h2>
        {!loaded && (
          <p className="text-sm animate-pulse" style={{ color: 'var(--text-muted)' }}>
            Loading your documents… The first load can take up to a minute.
          </p>
        )}
        {loadError && (
          <p role="alert" className="text-sm text-red-400">
            {loadError}{' '}
            <button type="button" onClick={loadDocs} className="underline">Retry</button>
          </p>
        )}
        {loaded && !loadError && docs.length === 0 && (
          <p className="text-sm" style={{ color: 'var(--text-muted)' }}>No documents yet.</p>
        )}
        <div className="space-y-2">
          {docs.map((d) => (
              <div key={d.id} className="panel-surface px-4 py-3 flex items-center justify-between gap-3">
                <div className="min-w-0 flex items-center gap-3">
                  <FileText className="w-4 h-4 shrink-0" style={{ color: 'var(--accent-color)' }} />
                  <div className="min-w-0">
                    <div title={d.filename} className="text-sm font-semibold break-words line-clamp-2" style={{ color: 'var(--text-primary)' }}>{d.filename}</div>
                    <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                      {d.file_type.toUpperCase()} · {d.word_count.toLocaleString()} words
                    </div>
                  </div>
                </div>
                {confirmDeleteId === d.id ? (
                  <div className="flex gap-1.5">
                    <button type="button" onClick={() => handleDelete(d.id)} className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-red-600 text-white">
                      Confirm
                    </button>
                    <button type="button" onClick={() => setConfirmDeleteId(null)} className="px-2.5 py-1 rounded-lg text-xs border" style={{ borderColor: 'var(--border-color)', color: 'var(--text-secondary)' }}>
                      Cancel
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => setConfirmDeleteId(d.id)}
                    className="p-2 rounded-lg border hover:opacity-80"
                    style={{ borderColor: 'var(--border-color)', color: 'var(--text-muted)' }}
                    aria-label="Delete document"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                )}
              </div>
          ))}
        </div>
      </div>
    </div>
  );
}
