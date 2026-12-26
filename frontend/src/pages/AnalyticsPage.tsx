import { useEffect, useState } from 'react';
import { api } from '../lib/api';

interface Summary {
  completed_quizzes: number;
  average_score: number;
  best_score: number;
  documents_count: number;
}

export function AnalyticsPage() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [attempts, setAttempts] = useState<Array<{ id: string; percentage: number }>>([]);
  const [error, setError] = useState('');

  useEffect(() => {
    Promise.all([
      api.get<Summary>('/analytics/summary'),
      api.get<{ attempts: Array<{ id: string; percentage: number }> }>('/history'),
    ])
      .then(([s, h]) => {
        setSummary(s);
        setAttempts((h.attempts || []).slice(0, 12).reverse());
      })
      .catch((err) => setError(err instanceof Error ? err.message : 'Unable to load analytics.'));
  }, []);

  return (
    <div className="space-y-5">
      <h1 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>Analytics</h1>
      {error && <div className="p-3 rounded-xl text-xs border border-amber-500/30 bg-amber-500/10" style={{ color: 'var(--text-primary)' }}>{error}</div>}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          ['Completed Quizzes', summary ? summary.completed_quizzes : '—'],
          ['Average Score', summary ? `${summary.average_score}%` : '—'],
          ['Best Score', summary ? `${summary.best_score}%` : '—'],
          ['Documents', summary ? summary.documents_count : '—'],
        ].map(([label, val]) => (
          <div key={String(label)} className="card-surface p-5">
            <div className="text-xs" style={{ color: 'var(--text-muted)' }}>{label}</div>
            <div className="text-2xl font-extrabold mt-1" style={{ color: 'var(--text-primary)' }}>{val}</div>
          </div>
        ))}
      </div>

      <div className="card-surface p-5">
        <h2 className="text-sm font-bold mb-4" style={{ color: 'var(--text-primary)' }}>Score Progression</h2>
        {attempts.length === 0 ? (
          <p className="text-sm" style={{ color: 'var(--text-muted)' }}>Complete quizzes to see your performance chart.</p>
        ) : (
          <div className="flex items-end gap-2 h-44 pt-4">
            {attempts.map((a, i) => (
              <div key={a.id} className="flex-1 flex flex-col items-center gap-1 h-full justify-end">
                <span className="text-[10px]" style={{ color: 'var(--text-muted)' }}>{Math.round(a.percentage)}%</span>
                <div
                  className="w-full rounded-t-md transition-all"
                  style={{ height: `${Math.max(6, a.percentage)}%`, background: 'var(--accent-color)' }}
                />
                <span className="text-[10px]" style={{ color: 'var(--text-muted)' }}>#{i + 1}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
