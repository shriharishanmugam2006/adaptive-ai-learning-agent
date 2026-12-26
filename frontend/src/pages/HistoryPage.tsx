import { useEffect, useState } from 'react';
import { api } from '../lib/api';

interface AttemptRow {
  id: string;
  quiz_id: string;
  score: number;
  total_questions: number;
  percentage: number;
  completed_at: string;
}

export function HistoryPage() {
  const [attempts, setAttempts] = useState<AttemptRow[]>([]);
  const [error, setError] = useState('');

  useEffect(() => {
    api
      .get<{ attempts: AttemptRow[] }>('/history')
      .then((res) => setAttempts(res.attempts || []))
      .catch((err) => setError(err instanceof Error ? err.message : 'Unable to load quiz history.'));
  }, []);

  return (
    <div className="card-surface p-5 space-y-4">
      <h1 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>Quiz History</h1>
      {error && <div className="p-3 rounded-xl text-xs border border-amber-500/30 bg-amber-500/10" style={{ color: 'var(--text-primary)' }}>{error}</div>}
      {attempts.length === 0 ? (
        <p className="text-sm" style={{ color: 'var(--text-muted)' }}>No completed quiz attempts yet.</p>
      ) : (
        <div className="space-y-2">
          {attempts.map((a) => (
            <div key={a.id} className="panel-surface px-4 py-3 flex items-center justify-between text-sm">
              <div>
                <div className="font-semibold" style={{ color: 'var(--text-primary)' }}>Attempt #{a.id.slice(0, 8)}</div>
                <div className="text-xs" style={{ color: 'var(--text-muted)' }}>{a.completed_at.slice(0, 16).replace('T', ' ')}</div>
              </div>
              <div className="text-right">
                <div className="font-bold" style={{ color: 'var(--accent-color)' }}>{a.percentage}%</div>
                <div className="text-xs" style={{ color: 'var(--text-muted)' }}>{a.score}/{a.total_questions}</div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
