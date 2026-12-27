import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  BookOpen,
  Clock,
  FileText,
  GitBranch,
  Layers,
  LayoutGrid,
  Presentation,
  Sparkles,
  Trophy,
  Upload,
} from 'lucide-react';
import { api } from '../lib/api';
import { useAuth } from '../context/AuthContext';

interface Summary {
  completed_quizzes: number;
  average_score: number;
  best_score: number;
  documents_count: number;
}

interface ActivityItem {
  id: string;
  kind: 'quiz' | 'trivia';
  title: string;
  scoreLabel: string;
  timestamp: string;
}

const STUDIO_SHORTCUTS = [
  { key: 'flashcards', title: 'Flashcards', desc: 'Flip cards & review', icon: Layers },
  { key: 'study_guides', title: 'Study Guides', desc: 'Structured notes', icon: BookOpen },
  { key: 'infographics', title: 'Infographics', desc: 'Visual diagrams', icon: LayoutGrid },
  { key: 'mindmaps', title: 'Mind Maps', desc: 'Interactive trees', icon: GitBranch },
  { key: 'quizzes', title: 'Practice Quizzes', desc: 'Timed MCQs', icon: Sparkles },
  { key: 'presentations', title: 'Presentations', desc: 'Slide studio', icon: Presentation },
];

export function DashboardPage() {
  const { user } = useAuth();
  const [summary, setSummary] = useState<Summary | null>(null);
  const [docs, setDocs] = useState<Array<{ id: string; filename: string; word_count: number }>>([]);
  const [activity, setActivity] = useState<ActivityItem[]>([]);
  const [error, setError] = useState('');

  useEffect(() => {
    Promise.allSettled([
      api.get<Summary>('/analytics/summary'),
      api.get<{ documents: Array<{ id: string; filename: string; word_count: number }> }>('/documents'),
      api.get<{
        attempts: Array<{ id: string; score: number; total_questions: number; percentage: number; completed_at: string }>;
      }>('/history'),
      api.get<{
        sessions: Array<{
          id: string;
          title: string;
          progress_pct: number;
          last_accessed_at?: string;
          state_json?: { score?: number; total_questions?: number };
        }>;
      }>('/trivia/history'),
    ]).then(([sRes, dRes, hRes, tRes]) => {
      const errors: string[] = [];
      if (sRes.status === 'fulfilled') setSummary(sRes.value);
      else errors.push(sRes.reason instanceof Error ? sRes.reason.message : 'Unable to load analytics.');

      if (dRes.status === 'fulfilled') setDocs(dRes.value.documents || []);
      else errors.push(dRes.reason instanceof Error ? dRes.reason.message : 'Unable to load documents.');

      const items: ActivityItem[] = [];
      if (hRes.status === 'fulfilled') {
        for (const a of (hRes.value.attempts || []).slice(0, 5)) {
          items.push({
            id: `quiz-${a.id}`,
            kind: 'quiz',
            title: `Quiz Attempt #${a.id.slice(0, 8)}`,
            scoreLabel: `${Math.round(a.percentage)}% (${a.score}/${a.total_questions})`,
            timestamp: a.completed_at || '',
          });
        }
      }
      if (tRes.status === 'fulfilled') {
        for (const t of (tRes.value.sessions || []).slice(0, 5)) {
          const st = t.state_json;
          items.push({
            id: `trivia-${t.id}`,
            kind: 'trivia',
            title: t.title || 'Trivia Time Session',
            scoreLabel:
              st?.score !== undefined && st?.total_questions
                ? `${Math.round(t.progress_pct)}% (${st.score}/${st.total_questions})`
                : `${Math.round(t.progress_pct)}%`,
            timestamp: t.last_accessed_at || '',
          });
        }
      }
      items.sort((a, b) => (b.timestamp || '').localeCompare(a.timestamp || ''));
      setActivity(items.slice(0, 6));
      if (errors.length > 0) setError(errors[0]);
    });
  }, []);

  const displayName = (user?.user_metadata?.full_name as string) || user?.email?.split('@')[0] || 'Student';

  return (
    <div className="space-y-6">
      <div className="card-surface p-6 flex flex-col md:flex-row md:items-center md:justify-between gap-6" style={{ background: 'linear-gradient(120deg, var(--bg-card) 40%, var(--accent-soft))' }}>
        <div className="space-y-4">
        <div>
          <h1 className="text-base font-semibold break-words" style={{ color: 'var(--text-secondary)' }}>
            Welcome back, {displayName}
          </h1>
          <p className="text-3xl font-extrabold mt-2 max-w-md leading-tight tracking-tight">
            Turn your study materials into <span style={{ color: 'var(--accent-color)' }}>interactive quizzes</span>
          </p>
          <p className="text-sm mt-2 max-w-md" style={{ color: 'var(--text-secondary)' }}>
            Upload notes or PDFs, and let AI generate quizzes for you.
          </p>
        </div>
        <div className="grid grid-cols-2 gap-2 sm:flex sm:flex-wrap">
          <Link to="/documents" className="px-2 py-2 rounded-xl text-sm font-semibold whitespace-nowrap btn-outline flex items-center justify-center gap-1.5">
            <Upload className="w-4 h-4 shrink-0" />
            Upload Files
          </Link>
          <Link to="/trivia" className="px-2 py-2 rounded-xl text-sm font-semibold whitespace-nowrap btn-outline flex items-center justify-center gap-1.5">
            <Trophy className="w-4 h-4 shrink-0" style={{ color: 'var(--accent-color)' }} />
            Trivia Time
          </Link>
          <Link to="/studio" className="px-4 py-2 rounded-xl text-sm font-semibold btn-accent col-span-2 flex items-center justify-center gap-2">
            <Sparkles className="w-4 h-4" />
            Open Studio
          </Link>
        </div>
        </div>
        <svg viewBox="0 0 220 170" className="hidden md:block w-56 lg:w-72 shrink-0" aria-hidden="true">
          <rect x="30" y="18" width="70" height="92" rx="8" fill="#C7C9F7" transform="rotate(-8 65 64)" />
          <rect x="66" y="8" width="70" height="92" rx="8" fill="#FFFFFF" stroke="#C7C9F7" />
          <rect x="76" y="20" width="34" height="16" rx="3" fill="#F2766B" />
          <path d="M78 50h46M78 62h46M78 74h30" stroke="#C7C9F7" strokeWidth="5" strokeLinecap="round" />
          <rect x="104" y="62" width="92" height="80" rx="10" fill="#FFFFFF" stroke="#8B8FE8" strokeWidth="2" />
          <path d="M116 84l5 5 9-10M116 106l5 5 9-10M116 128l5 5 9-10" fill="none" stroke="#3FAF7A" strokeWidth="4" strokeLinecap="round" />
          <path d="M140 86h42M140 108h42M140 130h28" stroke="#C7C9F7" strokeWidth="5" strokeLinecap="round" />
          <rect x="8" y="138" width="70" height="12" rx="3" fill="#5558CF" />
          <rect x="14" y="125" width="60" height="12" rx="3" fill="#8B8FE8" />
          <path d="M200 160q-22-8-14-32 16 8 14 32zm0 0q18-10 16-30-18 6-16 30z" fill="#5DB894" />
        </svg>
      </div>

      {error && (
        <div className="p-3 rounded-xl text-sm border border-amber-500/30 bg-amber-500/10" style={{ color: 'var(--text-primary)' }}>
          {error}
        </div>
      )}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          { label: 'Completed Attempts', value: summary ? String(summary.completed_quizzes) : '—' },
          { label: 'Average Score', value: summary ? `${summary.average_score.toFixed(1)}%` : '—' },
          { label: 'Best Score', value: summary ? `${summary.best_score.toFixed(1)}%` : '—' },
          { label: 'Uploaded Documents', value: summary ? String(summary.documents_count) : '—' },
        ].map((k) => (
          <div key={k.label} className="card-surface p-5">
            <div className="text-xs font-medium" style={{ color: 'var(--text-muted)' }}>{k.label}</div>
            <div className="text-2xl font-extrabold mt-1" style={{ color: 'var(--text-primary)' }}>{k.value}</div>
          </div>
        ))}
      </div>

      <div>
        <h2 className="text-base font-bold mb-3" style={{ color: 'var(--text-primary)' }}>Learning Studio</h2>
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {STUDIO_SHORTCUTS.map(({ key, title, desc, icon: Icon }) => (
            <Link key={key} to={`/studio?tab=${key}`} className="card-surface p-5 transition hover:scale-[1.01]">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl flex items-center justify-center" style={{ background: 'var(--accent-soft)', color: 'var(--accent-color)' }}>
                  <Icon className="w-5 h-5" />
                </div>
                <div>
                  <div className="font-bold text-sm" style={{ color: 'var(--text-primary)' }}>{title}</div>
                  <div className="text-xs" style={{ color: 'var(--text-muted)' }}>{desc}</div>
                </div>
              </div>
            </Link>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="card-surface p-5">
          <h2 className="text-base font-bold mb-3" style={{ color: 'var(--text-primary)' }}>Recent Documents</h2>
          {docs.length === 0 ? (
            <p className="text-sm" style={{ color: 'var(--text-muted)' }}>
              No documents uploaded yet. Upload a PDF, TXT, DOCX, or PPTX file to get started.
            </p>
          ) : (
            <div className="space-y-2">
              {docs.slice(0, 5).map((d) => (
                <div key={d.id} className="panel-surface px-4 py-2.5 flex items-center justify-between text-sm">
                  <span className="min-w-0 flex items-center gap-2 font-medium truncate" style={{ color: 'var(--text-primary)' }}>
                    <FileText className="w-4 h-4 shrink-0" style={{ color: 'var(--accent-color)' }} />
                    <span className="truncate">{d.filename}</span>
                  </span>
                  <span className="text-xs shrink-0 ml-2" style={{ color: 'var(--text-muted)' }}>
                    {d.word_count.toLocaleString()} words
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="card-surface p-5">
          <h2 className="text-base font-bold mb-3" style={{ color: 'var(--text-primary)' }}>Recent Learning Activity</h2>
          {activity.length === 0 ? (
            <p className="text-sm" style={{ color: 'var(--text-muted)' }}>
              No recent quiz or trivia activity yet. Start a session in Learning Studio or Trivia Time.
            </p>
          ) : (
            <div className="space-y-2">
              {activity.map((item) => (
                <div key={item.id} className="panel-surface px-4 py-2.5 flex items-center justify-between text-sm gap-2">
                  <div className="min-w-0 flex items-center gap-2.5">
                    {item.kind === 'trivia' ? (
                      <Trophy className="w-4 h-4 shrink-0" style={{ color: 'var(--accent-color)' }} />
                    ) : (
                      <Clock className="w-4 h-4 shrink-0" style={{ color: 'var(--accent-color)' }} />
                    )}
                    <div className="min-w-0">
                      <div className="font-medium truncate" style={{ color: 'var(--text-primary)' }}>{item.title}</div>
                      {item.timestamp && (
                        <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                          {item.timestamp.slice(0, 16).replace('T', ' ')}
                        </div>
                      )}
                    </div>
                  </div>
                  <span className="text-xs font-bold shrink-0" style={{ color: 'var(--accent-color)' }}>
                    {item.scoreLabel}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
