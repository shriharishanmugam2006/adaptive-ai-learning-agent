import React, { useEffect, useState } from 'react';
import { FileText, Trash2, Upload } from 'lucide-react';
import { api } from '../lib/api';

interface DocItem {
  id: string;
  filename: string;
  file_type: string;
  word_count: number;
  created_at: string;
}

export function DocumentsPage() {
  const [docs, setDocs] = useState<DocItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [status, setStatus] = useState('');
  const [done, setDone] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [adding, setAdding] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const loadDocs = async () => {
    try {
      const res = await api.get<{ documents: DocItem[] }>('/documents');
      setDocs(res.documents || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not fetch documents.');
    } finally {
      setLoaded(true);
    }
  };

  useEffect(() => {
    loadDocs();
  }, []);

  const handleFile = async (file: File) => {
    const ext = file.name.split('.').pop()?.toLowerCase() || '';
    if (!['txt', 'pdf', 'docx', 'pptx'].includes(ext)) {
      setError('Only .pdf, .txt, .docx, and .pptx files are supported.');
      return;
    }
    setBusy(true);
    setDone(false);
    setError('');
    setStatus(`Uploading ${file.name}…`);
    try {
      const formData = new FormData();
      formData.append('file', file);
      await api.upload('/documents/upload', formData);
      setDone(true);
      setAdding(false);
      setStatus(`Uploaded and extracted ${file.name}.`);
      await loadDocs();
    } catch (err) {
      setStatus('');
      setError(err instanceof Error ? err.message : 'Upload failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await api.delete(`/documents/${id}`);
      setConfirmDeleteId(null);
      await loadDocs();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delete failed.');
    }
  };

  return (
    <div className="space-y-5">
      {!loaded && (
        <p role="status" className="text-sm text-center py-8 animate-pulse" style={{ color: 'var(--text-muted)' }}>
          Loading your documents… The first load can take up to a minute.
        </p>
      )}

      {loaded && docs.length > 0 && !adding && (
        <button type="button" onClick={() => { setAdding(true); setDone(false); setStatus(''); }} className="w-full px-4 py-3 rounded-xl text-sm font-semibold btn-accent">
          Upload another file
        </button>
      )}

      {loaded && (docs.length === 0 || adding) && (
      <div
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          const f = e.dataTransfer.files[0];
          if (f) handleFile(f);
        }}
        className="card-surface p-5 text-center border-dashed border-2"
        style={{ borderColor: 'var(--border-color)' }}
      >
        <Upload className="w-8 h-8 mx-auto mb-3" style={{ color: 'var(--accent-color)' }} />
        <p className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>
          Add a PDF, TXT, DOCX, or PPTX study document
        </p>
        <p className="text-xs mt-1 mb-4" style={{ color: 'var(--text-muted)' }}>
          Your files are private to your account.
        </p>
        <label className="inline-block px-4 py-2 rounded-xl text-sm font-semibold btn-accent cursor-pointer">
          Choose File
          <input
            type="file"
            accept=".pdf,.txt,.docx,.pptx"
            className="hidden"
            disabled={busy}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) handleFile(f);
            }}
          />
        </label>
      </div>
      )}

      <div className="text-center">
        {done && (
          <svg viewBox="0 0 52 52" className="upload-tick w-16 h-16 mx-auto mt-3" aria-hidden="true">
            <circle cx="26" cy="26" r="23" pathLength="1" />
            <path d="M15 27l8 8 15-17" pathLength="1" />
          </svg>
        )}
        {status && <p className="text-xs mt-3 break-all" style={{ color: 'var(--accent-color)' }}>{status}</p>}
        {error && <p className="text-xs mt-3 text-red-400 break-all">{error}</p>}
      </div>

      {docs.length > 0 && (
      <div className="card-surface p-5">
        <h2 className="text-base font-bold mb-3" style={{ color: 'var(--text-primary)' }}>
          My Documents ({docs.length})
        </h2>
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
      )}
    </div>
  );
}
