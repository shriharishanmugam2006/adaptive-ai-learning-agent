import React, { useEffect, useState } from 'react';
import { Send } from 'lucide-react';
import { api } from '../lib/api';

interface ChatMsg {
  role: 'user' | 'assistant';
  content: string;
  references?: Array<{ filename: string; excerpt: string }>;
}

export function ChatPage() {
  const [docs, setDocs] = useState<Array<{ id: string; filename: string }>>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    api
      .get<{ documents: Array<{ id: string; filename: string }> }>('/documents')
      .then((res) => setDocs(res.documents || []))
      .catch((err) => setError(err instanceof Error ? err.message : 'Could not load documents.'));
  }, []);

  const toggleDoc = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || selectedIds.length === 0) return;
    const question = input.trim();
    setInput('');
    setError('');
    setMessages((prev) => [...prev, { role: 'user', content: question }]);
    setLoading(true);
    try {
      const res = await api.post<{ answer: string; references?: Array<{ filename: string; excerpt: string }> }>('/chat', {
        question,
        document_ids: selectedIds,
        history: messages.slice(-6),
      });
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', content: res.answer, references: res.references },
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Chat request failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="grid lg:grid-cols-4 gap-5">
      <div className="card-surface p-4 space-y-2 h-fit">
        <h2 className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>
          Document Context ({selectedIds.length})
        </h2>
        {docs.length === 0 ? (
          <p className="text-xs" style={{ color: 'var(--text-muted)' }}>No uploaded documents found.</p>
        ) : (
          docs.map((d) => (
            <label key={d.id} className="flex items-center gap-2 text-xs cursor-pointer py-1" style={{ color: 'var(--text-secondary)' }}>
              <input type="checkbox" checked={selectedIds.includes(d.id)} onChange={() => toggleDoc(d.id)} />
              <span className="truncate">{d.filename}</span>
            </label>
          ))
        )}
      </div>

      <div className="lg:col-span-3 card-surface p-5 flex flex-col min-h-[520px]">
        <div className="flex-1 space-y-4 overflow-y-auto mb-4">
          {messages.length === 0 && (
            <div className="text-center py-12 text-sm" style={{ color: 'var(--text-muted)' }}>
              Select one or more documents on the left to start a source-grounded conversation.
            </div>
          )}
          {messages.map((m, i) => (
            <div
              key={i}
              className={`p-3.5 rounded-xl text-sm whitespace-pre-wrap ${m.role === 'user' ? 'ml-auto max-w-[80%]' : 'max-w-[90%]'}`}
              style={{
                background: m.role === 'user' ? 'var(--accent-soft)' : 'var(--bg-panel)',
                color: 'var(--text-primary)',
              }}
            >
              {m.content}
              {m.references && m.references.length > 0 && (
                <div className="mt-2 pt-2 border-t text-[11px]" style={{ borderColor: 'var(--border-color)', color: 'var(--text-muted)' }}>
                  Sources: {Array.from(new Set(m.references.map((r) => r.filename))).join(', ')}
                </div>
              )}
            </div>
          ))}
          {loading && <div className="text-xs animate-pulse" style={{ color: 'var(--text-muted)' }}>Generating response…</div>}
        </div>

        {error && <div className="mb-3 p-2.5 rounded-lg text-xs text-red-400 bg-red-500/10 border border-red-500/30">{error}</div>}

        <form onSubmit={handleSend} className="flex gap-2">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={selectedIds.length === 0 || loading}
            placeholder={selectedIds.length === 0 ? 'Select a document first…' : 'Ask a question about your selected sources…'}
            className="flex-1 px-3.5 py-2.5 rounded-xl text-sm border outline-none"
            style={{ background: 'var(--bg-panel)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
          />
          <button type="submit" disabled={selectedIds.length === 0 || loading || !input.trim()} className="px-4 py-2.5 rounded-xl btn-accent flex items-center gap-1.5 text-sm font-semibold">
            <Send className="w-4 h-4" />
            Send
          </button>
        </form>
      </div>
    </div>
  );
}
