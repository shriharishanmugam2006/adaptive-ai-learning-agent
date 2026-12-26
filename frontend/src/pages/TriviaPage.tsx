import { useEffect, useState } from 'react';
import { CheckCircle2, Clock, RotateCcw, Trophy, XCircle } from 'lucide-react';
import { api } from '../lib/api';
import {
  evaluateAssessmentAuthoritative,
  isMcqSelectionCorrect,
  resolveCorrectAnswerText,
} from '../lib/answerEval';

interface DocOption {
  id: string;
  filename: string;
}

interface TriviaQuestion {
  question: string;
  options: string[];
  correct_index?: number;
  correct_answer?: string;
  answer?: string;
  explanation?: string;
}

interface TriviaSession {
  id: string;
  title: string;
  mode: string;
  progress_pct: number;
  last_accessed_at?: string;
  state_json?: {
    difficulty?: string;
    category?: string;
    score?: number;
    total_questions?: number;
    elapsed_seconds?: number;
  };
}

const CATEGORIES = [
  'General',
  'Science',
  'Computer Science',
  'Mathematics',
  'History',
  'Literature',
  'Key Definitions',
  'Applications',
];

function resolveCorrectOption(q: TriviaQuestion): string {
  return resolveCorrectAnswerText(q);
}

export function TriviaPage() {
  const [docs, setDocs] = useState<DocOption[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [mode, setMode] = useState<'quick' | 'challenge'>('quick');
  const [difficulty, setDifficulty] = useState<'easy' | 'medium' | 'hard'>('easy');
  const [category, setCategory] = useState('General');
  const [numQuestions, setNumQuestions] = useState(5);
  const [timerPerQuestion, setTimerPerQuestion] = useState(30);

  const [questions, setQuestions] = useState<TriviaQuestion[]>([]);
  const [currentIdx, setCurrentIdx] = useState(0);
  const [selectedOption, setSelectedOption] = useState<string | null>(null);
  const [answers, setAnswers] = useState<Array<{ question: string; selected: string; correct: string; isCorrect: boolean; explanation: string }>>([]);
  const [timeLeft, setTimeLeft] = useState(30);
  const [elapsedTotal, setElapsedTotal] = useState(0);
  const [phase, setPhase] = useState<'setup' | 'playing' | 'results'>('setup');

  const [history, setHistory] = useState<TriviaSession[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveNotice, setSaveNotice] = useState('');
  const [error, setError] = useState('');

  const loadHistory = async () => {
    try {
      const res = await api.get<{ sessions: TriviaSession[] }>('/trivia/history');
      setHistory(res.sessions || []);
    } catch {
      // Keep UI usable if history is unavailable
    }
  };

  useEffect(() => {
    api
      .get<{ documents: DocOption[] }>('/documents')
      .then((res) => setDocs(res.documents || []))
      .catch(() => setDocs([]));
    loadHistory();
  }, []);

  // Countdown timer per question during active play
  useEffect(() => {
    if (phase !== 'playing' || selectedOption !== null || timerPerQuestion <= 0) return;
    const id = window.setInterval(() => {
      setElapsedTotal((e) => e + 1);
      setTimeLeft((prev) => {
        if (prev <= 1) {
          const q = questions[currentIdx];
          if (q) {
            const correct = resolveCorrectOption(q);
            setSelectedOption('__timeout__');
            setAnswers((a) => [
              ...a,
              {
                question: q.question,
                selected: 'Time expired',
                correct,
                isCorrect: false,
                explanation: q.explanation || 'No explanation provided.',
              },
            ]);
          }
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [phase, selectedOption, timerPerQuestion, currentIdx, questions]);

  const startTrivia = async () => {
    if (selectedIds.length === 0) {
      setError('Select at least one uploaded document to generate Trivia Time questions.');
      return;
    }
    setLoading(true);
    setError('');
    setSaveNotice('');
    try {
      const count = mode === 'quick' ? Math.min(numQuestions, 5) : numQuestions;
      const res = await api.post<{ questions?: TriviaQuestion[]; content?: { questions?: TriviaQuestion[] } }>(
        '/trivia/start',
        {
          mode,
          document_ids: selectedIds,
          num_questions: count,
          difficulty,
          category: category === 'General' ? '' : category,
        }
      );
      const list = res.questions || res.content?.questions || [];
      if (list.length === 0) {
        throw new Error('No trivia questions were returned by the AI provider.');
      }
      setQuestions(list);
      setCurrentIdx(0);
      setSelectedOption(null);
      setAnswers([]);
      setTimeLeft(timerPerQuestion);
      setElapsedTotal(0);
      setPhase('playing');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to start Trivia Time.');
    } finally {
      setLoading(false);
    }
  };

  const handleSelectOption = async (option: string, optionIndex: number) => {
    if (selectedOption !== null) return;
    const q = questions[currentIdx];
    setSelectedOption(option);
    const evaluation = await evaluateAssessmentAuthoritative(api.post, [
      {
        question: q,
        selected_index: optionIndex,
        selected_text: option,
        question_type: 'mcq',
      },
    ]);
    const item = evaluation.results[0];
    const correct = item?.correct_answer || resolveCorrectOption(q);
    const isCorrect = item ? item.is_correct : isMcqSelectionCorrect(q, optionIndex, option);
    setAnswers((prev) => [
      ...prev,
      {
        question: q.question,
        selected: option,
        correct,
        isCorrect,
        explanation: item?.explanation || q.explanation || 'No explanation provided.',
      },
    ]);
  };

  const handleNext = async () => {
    if (currentIdx + 1 < questions.length) {
      setCurrentIdx((i) => i + 1);
      setSelectedOption(null);
      setTimeLeft(timerPerQuestion);
      return;
    }
    setPhase('results');
    const score = answers.filter((a) => a.isCorrect).length;
    const total = questions.length;
    const percentage = total > 0 ? Math.round((score / total) * 1000) / 10 : 0;
    setSaving(true);
    try {
      await api.post('/trivia/complete', {
        title: `${category} Trivia (${difficulty})`,
        mode,
        difficulty,
        category,
        score,
        total_questions: total,
        percentage,
        elapsed_seconds: elapsedTotal,
      });
      setSaveNotice('Trivia session saved to your history.');
      await loadHistory();
    } catch {
      setSaveNotice('Completed locally (unable to persist session right now).');
    } finally {
      setSaving(false);
    }
  };

  const currentQuestion = questions[currentIdx];
  const score = answers.filter((a) => a.isCorrect).length;
  const pct = questions.length > 0 ? Math.round((score / questions.length) * 100) : 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold flex items-center gap-2" style={{ color: 'var(--text-primary)' }}>
            <Trophy className="w-5 h-5" style={{ color: 'var(--accent-color)' }} />
            Trivia Time
          </h1>
          <p className="text-xs mt-0.5" style={{ color: 'var(--text-muted)' }}>
            Fast, timed AI trivia challenges built from your uploaded study materials.
          </p>
        </div>
        {phase !== 'setup' && (
          <button
            type="button"
            onClick={() => setPhase('setup')}
            className="px-3 py-1.5 rounded-xl text-xs font-semibold btn-outline flex items-center gap-1.5 w-fit"
          >
            <RotateCcw className="w-3.5 h-3.5" /> New Trivia
          </button>
        )}
      </div>

      {error && (
        <div className="p-3 rounded-xl text-xs text-red-400 bg-red-500/10 border border-red-500/30">
          {error}
        </div>
      )}

      {phase === 'setup' && (
        <div className="grid lg:grid-cols-3 gap-5">
          <div className="lg:col-span-2 card-surface p-6 space-y-5">
            <div className="grid sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-semibold mb-1.5" style={{ color: 'var(--text-secondary)' }}>
                  Mode
                </label>
                <div className="grid grid-cols-2 gap-2">
                  {(['quick', 'challenge'] as const).map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => {
                        setMode(m);
                        setNumQuestions(m === 'quick' ? 5 : 10);
                      }}
                      className="py-2 rounded-xl text-xs font-semibold capitalize border transition"
                      style={
                        mode === m
                          ? { background: 'var(--btn-primary)', color: '#fff', borderColor: 'var(--btn-primary)' }
                          : { borderColor: 'var(--border-color)', color: 'var(--text-primary)' }
                      }
                    >
                      {m === 'quick' ? 'Quick (3–5)' : 'Challenge (5–15)'}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold mb-1.5" style={{ color: 'var(--text-secondary)' }}>
                  Difficulty
                </label>
                <div className="grid grid-cols-3 gap-2">
                  {(['easy', 'medium', 'hard'] as const).map((d) => (
                    <button
                      key={d}
                      type="button"
                      onClick={() => setDifficulty(d)}
                      className="py-2 rounded-xl text-xs font-semibold capitalize border transition"
                      style={
                        difficulty === d
                          ? { background: 'var(--btn-primary)', color: '#fff', borderColor: 'var(--btn-primary)' }
                          : { borderColor: 'var(--border-color)', color: 'var(--text-primary)' }
                      }
                    >
                      {d}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold mb-1.5" style={{ color: 'var(--text-secondary)' }}>
                  Subject Category
                </label>
                <select
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl text-sm input-surface"
                >
                  {CATEGORIES.map((c) => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold mb-1.5" style={{ color: 'var(--text-secondary)' }}>
                    Questions
                  </label>
                  <input
                    type="number"
                    min={3}
                    max={mode === 'quick' ? 5 : 15}
                    value={numQuestions}
                    onChange={(e) => setNumQuestions(Math.max(3, Math.min(mode === 'quick' ? 5 : 15, Number(e.target.value) || 5)))}
                    className="w-full px-3 py-2 rounded-xl text-sm input-surface"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold mb-1.5" style={{ color: 'var(--text-secondary)' }}>
                    Timer / Question
                  </label>
                  <select
                    value={timerPerQuestion}
                    onChange={(e) => setTimerPerQuestion(Number(e.target.value))}
                    className="w-full px-3 py-2 rounded-xl text-sm input-surface"
                  >
                    <option value={0}>Off</option>
                    <option value={15}>15 sec</option>
                    <option value={30}>30 sec</option>
                    <option value={45}>45 sec</option>
                  </select>
                </div>
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold mb-2" style={{ color: 'var(--text-secondary)' }}>
                Select Study Sources ({selectedIds.length})
              </label>
              {docs.length === 0 ? (
                <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
                  No uploaded documents found. Upload a file in Upload Documents first.
                </p>
              ) : (
                <div className="grid sm:grid-cols-2 gap-2">
                  {docs.map((d) => (
                    <label
                      key={d.id}
                      className="panel-surface px-3 py-2 flex items-center gap-2 text-xs cursor-pointer"
                    >
                      <input
                        type="checkbox"
                        checked={selectedIds.includes(d.id)}
                        onChange={() =>
                          setSelectedIds((prev) =>
                            prev.includes(d.id) ? prev.filter((x) => x !== d.id) : [...prev, d.id]
                          )
                        }
                      />
                      <span className="truncate">{d.filename}</span>
                    </label>
                  ))}
                </div>
              )}
            </div>

            <button
              type="button"
              disabled={loading || selectedIds.length === 0}
              onClick={startTrivia}
              className="w-full py-2.5 rounded-xl text-sm font-semibold btn-accent"
            >
              {loading ? 'Generating Trivia Questions…' : 'Start Trivia Time'}
            </button>
          </div>

          <div className="card-surface p-5 space-y-3">
            <h2 className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>Previous Sessions</h2>
            {history.length === 0 ? (
              <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
                Complete a Trivia Time session to track your progress here.
              </p>
            ) : (
              <div className="space-y-2 max-h-80 overflow-y-auto">
                {history.map((s) => (
                  <div key={s.id} className="panel-surface px-3 py-2.5 text-xs flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <div className="font-semibold truncate" style={{ color: 'var(--text-primary)' }}>
                        {s.title}
                      </div>
                      <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                        {s.state_json?.difficulty || s.mode}
                        {s.last_accessed_at ? ` · ${s.last_accessed_at.slice(0, 10)}` : ''}
                      </div>
                    </div>
                    <div className="font-bold shrink-0" style={{ color: 'var(--accent-color)' }}>
                      {Math.round(s.progress_pct)}%
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {phase === 'playing' && currentQuestion && (
        <div className="max-w-2xl mx-auto card-surface p-6 space-y-5">
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold" style={{ color: 'var(--accent-color)' }}>
              Question {currentIdx + 1} / {questions.length}
            </span>
            {timerPerQuestion > 0 && (
              <span
                className="flex items-center gap-1 font-bold"
                style={{ color: timeLeft <= 5 ? '#EF4444' : 'var(--text-primary)' }}
              >
                <Clock className="w-3.5 h-3.5" /> {timeLeft}s
              </span>
            )}
          </div>

          <h2 className="text-lg font-bold leading-snug" style={{ color: 'var(--text-primary)' }}>
            {currentQuestion.question}
          </h2>

          <div className="space-y-2.5">
            {currentQuestion.options.map((opt, oi) => {
              const isSelected = selectedOption === opt;
              const isCorrectOpt = isMcqSelectionCorrect(currentQuestion, oi, opt);
              let borderColor = 'var(--border-color)';
              let background = 'var(--bg-panel)';
              if (selectedOption !== null) {
                if (isCorrectOpt) {
                  borderColor = '#10B981';
                  background = 'rgba(16, 185, 129, 0.14)';
                } else if (isSelected) {
                  borderColor = '#EF4444';
                  background = 'rgba(239, 68, 68, 0.14)';
                }
              }
              return (
                <button
                  key={oi}
                  type="button"
                  disabled={selectedOption !== null}
                  onClick={() => handleSelectOption(opt, oi)}
                  className="w-full text-left px-4 py-3 rounded-xl text-sm border transition flex items-center justify-between"
                  style={{ borderColor, background, color: 'var(--text-primary)' }}
                >
                  <span>{opt}</span>
                  {selectedOption !== null && isCorrectOpt && <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />}
                  {selectedOption !== null && isSelected && !isCorrectOpt && <XCircle className="w-4 h-4 text-red-500 shrink-0" />}
                </button>
              );
            })}
          </div>

          {selectedOption !== null && (
            <div className="panel-surface p-4 space-y-2 text-xs">
              <div className="font-bold" style={{ color: 'var(--accent-color)' }}>
                Correct answer: {resolveCorrectOption(currentQuestion)}
              </div>
              <p style={{ color: 'var(--text-secondary)' }}>
                {currentQuestion.explanation || 'Review this concept in your source document for more context.'}
              </p>
              <button
                type="button"
                onClick={handleNext}
                className="mt-2 px-4 py-2 rounded-xl text-xs font-semibold btn-accent"
              >
                {currentIdx + 1 < questions.length ? 'Next Question →' : 'View Results'}
              </button>
            </div>
          )}
        </div>
      )}

      {phase === 'results' && (
        <div className="max-w-2xl mx-auto card-surface p-6 space-y-5">
          <div className="text-center space-y-2">
            <Trophy className="w-10 h-10 mx-auto" style={{ color: 'var(--accent-color)' }} />
            <h2 className="text-2xl font-extrabold" style={{ color: 'var(--text-primary)' }}>
              {score} / {questions.length} ({pct}%)
            </h2>
            <p className="text-xs font-medium" style={{ color: 'var(--text-secondary)' }}>
              Correct: {score} · Incorrect: {answers.filter((a) => !a.isCorrect && a.selected !== 'Time expired').length} · Unanswered: {answers.filter((a) => a.selected === 'Time expired').length}
            </p>
            <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
              {saving ? 'Saving session…' : saveNotice}
            </p>
          </div>

          <div className="space-y-2.5 max-h-96 overflow-y-auto">
            {answers.map((a, i) => (
              <div key={i} className="panel-surface p-3.5 text-xs space-y-1">
                <div className="font-semibold flex items-start justify-between gap-2" style={{ color: 'var(--text-primary)' }}>
                  <span>{i + 1}. {a.question}</span>
                  {a.isCorrect ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />
                  ) : (
                    <XCircle className="w-4 h-4 text-red-500 shrink-0" />
                  )}
                </div>
                <div style={{ color: 'var(--text-secondary)' }}>
                  Your answer: <strong>{a.selected}</strong> · Correct: <strong>{a.correct}</strong>
                </div>
                <div style={{ color: 'var(--text-muted)' }}>{a.explanation}</div>
              </div>
            ))}
          </div>

          <div className="flex gap-2 justify-center">
            <button type="button" onClick={startTrivia} className="px-4 py-2 rounded-xl text-sm font-semibold btn-accent">
              Play Again
            </button>
            <button type="button" onClick={() => setPhase('setup')} className="px-4 py-2 rounded-xl text-sm font-semibold btn-outline">
              Change Settings
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
