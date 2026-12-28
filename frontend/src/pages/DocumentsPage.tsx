import React, { useEffect, useState } from 'react';
import { Check, FileText, Trash2, Upload } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { api } from '../lib/api';
import { useAuth } from '../context/AuthContext';

const ACTIONS = [
  { label: 'Ask AI', path: '/chat' },
  { label: 'Flashcards', path: '/studio?tab=flashcards' },
  { label: 'Quiz', path: '/studio?tab=quizzes' },
  { label: 'Study guide', path: '/studio?tab=study_guides' },
  { label: 'Mind map', path: '/studio?tab=mindmaps' },
  { label: 'Infographic', path: '/studio?tab=infographics' },
  { label: 'Slides', path: '/studio?tab=presentations' },
];

interface DocItem {
  id: string;
  filename: string;
  file_type: string;
  word_count: number;
  created_at: string;
}

// Last list seen on this device, saved per account so it can show instantly.
function readCache(key: string): DocItem[] | null {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(key) || 'null');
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

  const [picked, setPicked] = useState<string[]>([]);
  const navigate = useNavigate();
  const pickedIds = picked.filter((id) => docs.some((d) => d.id === id));
  const togglePick = (id: string) =>
    setPicked((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  const loadDocs = async () => {
    try {
      const res = await api.get<{ documents: DocItem[] }>('/documents?limit=200');
      setDocs(res.documents || []);
      try {
        localStorage.setItem(cacheKey, JSON.stringify(res.documents || []));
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
        {docs.length > 0 && (
          <p className="text-xs mb-3" style={{ color: 'var(--text-muted)' }}>Tap files to select them, then choose what to do.</p>
        )}
        <div className="space-y-2">
          {docs.map((d) => (
              <div key={d.id} className="panel-surface px-4 py-3 flex items-center justify-between gap-3 border-2 transition" style={{ borderColor: pickedIds.includes(d.id) ? 'var(--accent-color)' : 'transparent' }}>
                <button type="button" aria-pressed={pickedIds.includes(d.id)} onClick={() => togglePick(d.id)} className="min-w-0 flex-1 flex items-center gap-3 text-left active:scale-[0.98] transition">
                  {pickedIds.includes(d.id) ? (
                    <Check className="w-4 h-4 shrink-0" style={{ color: 'var(--accent-color)' }} />
                  ) : (
                    <FileText className="w-4 h-4 shrink-0" style={{ color: 'var(--accent-color)' }} />
                  )}
                  <div className="min-w-0">
                    <div title={d.filename} className="text-sm font-semibold break-words line-clamp-2" style={{ color: 'var(--text-primary)' }}>{d.filename}</div>
                    <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                      {d.file_type.toUpperCase()} · {d.word_count.toLocaleString()} words
                    </div>
                  </div>
                </button>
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

      {pickedIds.length > 0 && (
        <div className="sticky bottom-2 z-20 card-surface p-3 space-y-2 shadow-xl">
          <div className="flex justify-between items-center text-xs font-bold" style={{ color: 'var(--text-primary)' }}>
            <span>{pickedIds.length} selected. What next?</span>
            <button type="button" onClick={() => setPicked([])} className="underline">Clear</button>
          </div>
          <div className="flex flex-wrap gap-2">
            {ACTIONS.map((a) => (
              <button key={a.label} type="button" onClick={() => navigate(a.path, { state: { docIds: pickedIds } })} className="px-3 py-2 rounded-full text-xs font-semibold btn-outline active:scale-95">
                {a.label}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
