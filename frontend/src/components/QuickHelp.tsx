import React, { useMemo, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { Activity, LifeBuoy, RefreshCw, RotateCcw, Send, X } from 'lucide-react';
import { api } from '../lib/api';

interface SupportMessage {
  role: 'user' | 'assistant';
  title?: string;
  content: string;
  steps?: string[];
  suggested_action?: string | null;
}

interface DiagnosticsResult {
  status: string;
  backend_reachable: boolean;
  supabase_configured?: boolean;
  jwt_configured?: boolean;
  jwt_mode?: string;
  cache_hit_rate_pct?: number;
  cached_sets?: number;
}

const ROUTE_LABELS: Record<string, string> = {
  '/dashboard': 'Dashboard',
  '/documents': 'Upload Documents',
  '/studio': 'Learning Studio',
  '/trivia': 'Trivia Time',
  '/chat': 'AI Chat',
  '/history': 'Quiz History',
  '/analytics': 'Analytics',
  '/settings': 'Settings',
};

const QUICK_ACTIONS = [
  'Explain this feature',
  'Diagnose this problem',
  'How do I fix this?',
];

const SUGGESTED_QUESTIONS = [
  'How do I upload a PDF or TXT file?',
  'Why is Flashcards or Quiz generation failing?',
  'How do I use Voice Input and Listen in AI Chat?',
  'Why was my answer marked wrong?',
];

function offlineSupportReply(question: string, pageLabel: string): SupportMessage {
  const q = question.toLowerCase();
  if (q.includes('cors') || q.includes('network') || q.includes('fetch') || q.includes('connect') || q.includes('diagnose')) {
    return {
      role: 'assistant',
      title: 'Backend Connection Check',
      content: `Quick Help could not reach the backend right now while you are on **${pageLabel}**.`,
      steps: [
        'On free-tier hosting, the backend may be waking up (~30–60 seconds).',
        'Wait a moment and click **Run Diagnostics** to retry safely.',
        'If it still fails, check your internet connection and verify CORS settings.',
      ],
      suggested_action: 'run_diagnostics',
    };
  }
  if (q.includes('upload') || q.includes('pdf') || q.includes('txt')) {
    return {
      role: 'assistant',
      title: 'Document Upload Help',
      content: 'Upload `.pdf`, `.txt`, `.docx`, or `.pptx` files with selectable text (80+ characters).',
      steps: [
        'Go to **Upload Documents** and drop your file.',
        'If a PDF is scanned/image-only, convert it to text/OCR first.',
      ],
    };
  }
  if (q.includes('mic') || q.includes('voice') || q.includes('speech')) {
    return {
      role: 'assistant',
      title: 'Voice Assistant Help',
      content: 'Voice Input uses your browser Speech Recognition (best in Chrome/Edge).',
      steps: [
        'Allow Microphone permission from the browser address bar.',
        'Edit recognized text before sending, and click **Listen** on AI replies.',
      ],
    };
  }
  return {
    role: 'assistant',
    title: `Quick Help — ${pageLabel}`,
    content: `You are viewing **${pageLabel}**. The backend is temporarily unreachable, so I provided offline help. Click **Run Diagnostics** to re-check connectivity.`,
    suggested_action: 'run_diagnostics',
  };
}

function renderBoldText(text: string): React.ReactNode {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith('`') && part.endsWith('`')) {
      return (
        <code key={idx} className="px-1 py-0.5 rounded text-[11px]" style={{ background: 'var(--bg-card)' }}>
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

export function QuickHelp({ open, onClose }: { open: boolean; onClose: () => void }) {
  const location = useLocation();
  const currentRoute = location.pathname || '/dashboard';
  const pageLabel = useMemo(() => {
    const key = Object.keys(ROUTE_LABELS).find((r) => currentRoute.startsWith(r));
    return key ? ROUTE_LABELS[key] : 'LUMINA AI';
  }, [currentRoute]);

  const initialMsg: SupportMessage = {
    role: 'assistant',
    title: `Quick Help · ${pageLabel}`,
    content: `Hi! I'm your LUMINA AI support assistant. You're on **${pageLabel}**. Ask a question, describe an error, or tap a quick action below.`,
  };

  const [messages, setMessages] = useState<SupportMessage[]>([initialMsg]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [diagBusy, setDiagBusy] = useState(false);

  if (!open) return null;

  const resetChat = () => {
    setMessages([
      {
        role: 'assistant',
        title: `New Support Session · ${pageLabel}`,
        content: `Fresh session started on **${pageLabel}**. How can I help?`,
      },
    ]);
    setInput('');
  };

  const runDiagnostics = async () => {
    setDiagBusy(true);
    try {
      let data: DiagnosticsResult | null = null;
      let lastErr = '';
      // Safe bounded retry (max 2 attempts)
      for (let attempt = 0; attempt < 2; attempt += 1) {
        try {
          data = await api.get<DiagnosticsResult>('/support/diagnostics');
          break;
        } catch (err) {
          lastErr = err instanceof Error ? err.message : 'Unable to reach backend.';
        }
      }
      if (!data) {
        setMessages((prev) => [
          ...prev,
          {
            role: 'assistant',
            title: 'Diagnostic Result: Backend Unreachable',
            content: `Could not confirm backend health: ${lastErr}`,
            steps: [
              'If hosted on Render free tier, wait 30–60 seconds and click **Run Diagnostics** again.',
              'Check your internet connection and browser console for CORS errors.',
            ],
            suggested_action: 'run_diagnostics',
          },
        ]);
        return;
      }
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          title: 'Diagnostic Result: Backend Healthy',
          content: 'Safe read-only diagnostics completed (no secrets or user data accessed):',
          steps: [
            `Backend reachable: **Yes**`,
            `Supabase configured: **${data.supabase_configured ? 'Yes' : 'No'}**`,
            `JWT verification: **${data.jwt_configured ? `Ready (${data.jwt_mode || 'jwks'})` : 'Not configured'}**`,
            `Question cache hit rate: **${data.cache_hit_rate_pct ?? 0}%** (${data.cached_sets ?? 0} cached sets)`,
          ],
        },
      ]);
    } finally {
      setDiagBusy(false);
    }
  };

  const sendQuestion = async (rawText: string) => {
    const text = rawText.trim();
    if (!text || busy) return;
    setInput('');
    setMessages((prev) => [...prev, { role: 'user', content: text }]);
    setBusy(true);
    try {
      const res = await api.post<{
        title?: string;
        answer: string;
        steps?: string[];
        suggested_action?: string | null;
      }>('/support/ask', {
        question: text,
        current_route: currentRoute,
        history: messages.slice(-6).map((m) => ({ role: m.role, content: m.content })),
      });
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          title: res.title,
          content: res.answer,
          steps: res.steps,
          suggested_action: res.suggested_action,
        },
      ]);
    } catch {
      setMessages((prev) => [...prev, offlineSupportReply(text, pageLabel)]);
    } finally {
      setBusy(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    sendQuestion(input);
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/45">
      <div
        className="w-full max-w-md h-full flex flex-col border-l shadow-2xl"
        style={{ background: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
      >
        <div
          className="px-4 py-3.5 border-b flex items-center justify-between gap-2"
          style={{ borderColor: 'var(--border-color)' }}
        >
          <div className="min-w-0">
            <div className="text-sm font-bold flex items-center gap-2" style={{ color: 'var(--text-primary)' }}>
              <LifeBuoy className="w-4 h-4 shrink-0" style={{ color: 'var(--accent-color)' }} />
              Quick Help
            </div>
            <div className="text-[11px] truncate" style={{ color: 'var(--text-muted)' }}>
              Context: {pageLabel} · Safe support (no secrets accessed)
            </div>
          </div>
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={resetChat}
              title="Start new support conversation"
              className="p-1.5 rounded-lg btn-outline"
            >
              <RotateCcw className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close Quick Help"
              className="p-1.5 rounded-lg btn-outline"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="px-4 py-2.5 border-b flex flex-wrap gap-1.5" style={{ borderColor: 'var(--border-color)' }}>
          {QUICK_ACTIONS.map((label) => (
            <button
              key={label}
              type="button"
              onClick={() => sendQuestion(label)}
              className="px-2.5 py-1 rounded-full text-[11px] font-semibold btn-outline"
            >
              {label}
            </button>
          ))}
          <button
            type="button"
            disabled={diagBusy}
            onClick={runDiagnostics}
            className="px-2.5 py-1 rounded-full text-[11px] font-semibold btn-accent flex items-center gap-1"
          >
            <Activity className="w-3 h-3" />
            {diagBusy ? 'Checking…' : 'Run Diagnostics'}
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-3">
          {messages.map((m, i) => (
            <div
              key={i}
              className={`p-3 rounded-xl text-xs space-y-1.5 ${m.role === 'user' ? 'ml-auto max-w-[85%]' : 'max-w-[95%]'}`}
              style={{
                background: m.role === 'user' ? 'var(--accent-soft)' : 'var(--bg-panel)',
                color: 'var(--text-primary)',
              }}
            >
              {m.title && (
                <div className="font-bold text-[11px]" style={{ color: 'var(--accent-color)' }}>
                  {m.title}
                </div>
              )}
              <div className="leading-relaxed">{renderBoldText(m.content)}</div>
              {m.steps && m.steps.length > 0 && (
                <ul className="space-y-1 pl-3 list-disc pt-1" style={{ color: 'var(--text-secondary)' }}>
                  {m.steps.map((s, si) => (
                    <li key={si}>{renderBoldText(s)}</li>
                  ))}
                </ul>
              )}
              {m.suggested_action === 'run_diagnostics' && (
                <button
                  type="button"
                  disabled={diagBusy}
                  onClick={runDiagnostics}
                  className="mt-1.5 px-2.5 py-1 rounded-lg text-[11px] font-semibold btn-outline inline-flex items-center gap-1"
                >
                  <Activity className="w-3 h-3" /> Run Diagnostics
                </button>
              )}
              {m.suggested_action === 'refresh_page' && (
                <button
                  type="button"
                  onClick={() => window.location.reload()}
                  className="mt-1.5 px-2.5 py-1 rounded-lg text-[11px] font-semibold btn-outline inline-flex items-center gap-1"
                >
                  <RefreshCw className="w-3 h-3" /> Refresh Page
                </button>
              )}
            </div>
          ))}

          {messages.length <= 1 && (
            <div className="space-y-1.5 pt-2">
              <div className="text-[11px] font-semibold" style={{ color: 'var(--text-muted)' }}>
                Suggested questions
              </div>
              {SUGGESTED_QUESTIONS.map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => sendQuestion(q)}
                  className="w-full text-left px-3 py-2 rounded-lg text-xs btn-outline"
                >
                  {q}
                </button>
              ))}
            </div>
          )}
          {busy && (
            <div className="text-xs animate-pulse" style={{ color: 'var(--text-muted)' }}>
              Checking…
            </div>
          )}
        </div>

        <form
          onSubmit={handleSubmit}
          className="p-3 border-t flex gap-2"
          style={{ borderColor: 'var(--border-color)' }}
        >
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Describe a doubt or error…"
            className="flex-1 px-3 py-2 rounded-xl text-xs input-surface"
          />
          <button
            type="submit"
            disabled={busy || !input.trim()}
            className="px-3 py-2 rounded-xl btn-accent flex items-center gap-1 text-xs font-semibold shrink-0"
          >
            <Send className="w-3.5 h-3.5" />
          </button>
        </form>
      </div>
    </div>
  );
}
