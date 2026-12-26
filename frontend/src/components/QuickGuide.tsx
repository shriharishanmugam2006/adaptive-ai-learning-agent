import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { BookOpen, ChevronLeft, ChevronRight, HelpCircle, RotateCcw, Search, X } from 'lucide-react';

interface GuideTopic {
  key: string;
  title: string;
  route: string;
  summary: string;
  steps: string[];
  keywords: string;
}

const GUIDE_TOPICS: GuideTopic[] = [
  {
    key: 'dashboard',
    title: 'Dashboard',
    route: '/dashboard',
    summary: 'Your learning overview with completed attempts, average score, best score, recent documents, and recent activity.',
    steps: [
      'Check Completed Attempts, Average Score, and Best Score cards at the top.',
      'Jump straight into any Learning Studio module or Trivia Time.',
      'Review recent uploaded documents and quiz/trivia activity timelines.',
    ],
    keywords: 'overview progress stats scores recent activity home',
  },
  {
    key: 'documents',
    title: 'Upload Documents',
    route: '/documents',
    summary: 'Upload private PDF, TXT, DOCX, or PPTX study materials scoped to your account.',
    steps: [
      'Drag and drop a study file or click Choose File.',
      'Text is extracted automatically and stored privately under your account.',
      'Uploaded files stay in your library and are only used when you explicitly select them.',
    ],
    keywords: 'pdf txt docx pptx upload sources library delete private',
  },
  {
    key: 'studio',
    title: 'Learning Studio',
    route: '/studio',
    summary: 'Six interactive study tools powered by your selected documents: Flashcards, Study Guides, Infographics, Mind Maps, Practice Quizzes, and Presentations.',
    steps: [
      'Select one or more uploaded sources in the Sources bar.',
      'Choose Flashcards, Study Guides, Infographics, Mind Maps, Practice Quizzes, or Presentations.',
      'In Practice Quizzes, choose MCQ, True/False, Fill-in-the-blank, Short Answer, or Descriptive — untimed or timed.',
    ],
    keywords: 'flashcards study guides infographics mind maps practice quizzes presentations mcq true false',
  },
  {
    key: 'trivia',
    title: 'Trivia Time',
    route: '/trivia',
    summary: 'Quick or Challenge trivia sessions with optional timer, instant answer feedback, explanations, and saved history.',
    steps: [
      'Pick Quick (3–5) or Challenge (5–15), difficulty, category, and optional timer.',
      'Select your study sources and click Start Trivia Time.',
      'Each answer is evaluated by the backend with the correct answer and explanation.',
    ],
    keywords: 'trivia timer quick challenge score explanation history',
  },
  {
    key: 'chat',
    title: 'AI Chat & Voice Assistant',
    route: '/chat',
    summary: 'Ask academic, coding, exam prep, or document-grounded questions — by typing or using your voice.',
    steps: [
      'Optionally select uploaded documents for source-grounded answers, or ask general questions directly.',
      'Click the Microphone button to speak; edit the recognized text before sending.',
      'Click Listen on any AI reply to hear it read aloud with Pause, Resume, and Stop controls.',
    ],
    keywords: 'chat tutor voice microphone speech listen speaker code explain summary',
  },
  {
    key: 'history',
    title: 'Quiz History & Analytics',
    route: '/analytics',
    summary: 'Track previous attempts, scores, weak topics, and score progression over time.',
    steps: [
      'Open Quiz History to review completed attempts and percentages.',
      'Open Analytics to see your score progression chart and summary stats.',
      'Use weak topics to focus your next untimed practice session.',
    ],
    keywords: 'history analytics scores attempts weak topics progress chart',
  },
  {
    key: 'settings',
    title: 'Settings & Themes',
    route: '/settings',
    summary: 'Customize Dark/Light mode and color presets saved to your account.',
    steps: [
      'Toggle Dark or Light mode from Settings or the top header bar.',
      'Choose any of the 9 academic color presets.',
      'Preferences sync to your account and persist locally.',
    ],
    keywords: 'settings theme dark light preset ocean purple emerald account',
  },
];

export function QuickGuide({ open, onClose }: { open: boolean; onClose: () => void }) {
  const navigate = useNavigate();
  const [tab, setTab] = useState<'tour' | 'search'>('tour');
  const [stepIdx, setStepIdx] = useState(0);
  const [query, setQuery] = useState('');

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return GUIDE_TOPICS;
    return GUIDE_TOPICS.filter(
      (t) =>
        t.title.toLowerCase().includes(q) ||
        t.summary.toLowerCase().includes(q) ||
        t.keywords.toLowerCase().includes(q) ||
        t.steps.some((s) => s.toLowerCase().includes(q))
    );
  }, [query]);

  if (!open) return null;

  const current = GUIDE_TOPICS[stepIdx];

  const markDoneAndClose = () => {
    localStorage.setItem('lumina_ai_tour_completed', 'true');
    onClose();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55">
      <div className="card-surface w-full max-w-2xl p-6 space-y-5 shadow-2xl max-h-[85vh] overflow-y-auto">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-extrabold flex items-center gap-2" style={{ color: 'var(--text-primary)' }}>
              <HelpCircle className="w-5 h-5" style={{ color: 'var(--accent-color)' }} />
              LUMINA AI Quick Guide
            </h2>
            <p className="text-xs mt-0.5" style={{ color: 'var(--text-muted)' }}>
              Beginner-friendly walkthrough and searchable help for every platform feature.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close Quick Guide"
            className="p-1.5 rounded-lg btn-outline"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="grid grid-cols-2 gap-1 p-1 rounded-xl" style={{ background: 'var(--bg-panel)' }}>
          <button
            type="button"
            onClick={() => setTab('tour')}
            className="py-1.5 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition"
            style={tab === 'tour' ? { background: 'var(--btn-primary)', color: '#fff' } : { color: 'var(--text-secondary)' }}
          >
            <BookOpen className="w-3.5 h-3.5" /> Interactive Tour
          </button>
          <button
            type="button"
            onClick={() => setTab('search')}
            className="py-1.5 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition"
            style={tab === 'search' ? { background: 'var(--btn-primary)', color: '#fff' } : { color: 'var(--text-secondary)' }}
          >
            <Search className="w-3.5 h-3.5" /> Search Help
          </button>
        </div>

        {tab === 'tour' ? (
          <div className="space-y-4">
            <div className="flex items-center justify-between text-xs" style={{ color: 'var(--text-muted)' }}>
              <span>
                Step {stepIdx + 1} of {GUIDE_TOPICS.length}
              </span>
              <button
                type="button"
                onClick={() => setStepIdx(0)}
                className="flex items-center gap-1 hover:opacity-80"
                style={{ color: 'var(--accent-color)' }}
              >
                <RotateCcw className="w-3 h-3" /> Restart
              </button>
            </div>

            <div className="panel-surface p-5 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-base font-bold" style={{ color: 'var(--text-primary)' }}>
                  {current.title}
                </h3>
                <button
                  type="button"
                  onClick={() => {
                    navigate(current.route);
                    onClose();
                  }}
                  className="px-2.5 py-1 rounded-lg text-xs font-semibold btn-outline"
                >
                  Open Page →
                </button>
              </div>
              <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>
                {current.summary}
              </p>
              <ul className="list-disc pl-5 space-y-1.5 text-xs" style={{ color: 'var(--text-secondary)' }}>
                {current.steps.map((s, i) => (
                  <li key={i}>{s}</li>
                ))}
              </ul>
            </div>

            <div className="flex items-center justify-between">
              <button
                type="button"
                disabled={stepIdx === 0}
                onClick={() => setStepIdx((i) => Math.max(0, i - 1))}
                className="px-3 py-1.5 rounded-xl text-xs font-semibold btn-outline flex items-center gap-1 disabled:opacity-40"
              >
                <ChevronLeft className="w-4 h-4" /> Previous
              </button>
              <button
                type="button"
                onClick={markDoneAndClose}
                className="px-3 py-1.5 rounded-xl text-xs font-medium"
                style={{ color: 'var(--text-muted)' }}
              >
                Skip Tour
              </button>
              {stepIdx + 1 < GUIDE_TOPICS.length ? (
                <button
                  type="button"
                  onClick={() => setStepIdx((i) => i + 1)}
                  className="px-3 py-1.5 rounded-xl text-xs font-semibold btn-accent flex items-center gap-1"
                >
                  Next <ChevronRight className="w-4 h-4" />
                </button>
              ) : (
                <button
                  type="button"
                  onClick={markDoneAndClose}
                  className="px-4 py-1.5 rounded-xl text-xs font-semibold btn-accent"
                >
                  Finish
                </button>
              )}
            </div>
          </div>
        ) : (
          <div className="space-y-3">
            <div className="relative">
              <Search className="w-4 h-4 absolute left-3 top-2.5" style={{ color: 'var(--text-muted)' }} />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search help (e.g., voice, true/false, flashcards, pdf)…"
                className="w-full pl-9 pr-3 py-2 rounded-xl text-sm input-surface"
              />
            </div>
            <div className="space-y-2.5 max-h-80 overflow-y-auto">
              {filtered.length === 0 ? (
                <p className="text-xs text-center py-6" style={{ color: 'var(--text-muted)' }}>
                  No help topics match “{query}”.
                </p>
              ) : (
                filtered.map((t) => (
                  <div key={t.key} className="panel-surface p-3.5 space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>
                        {t.title}
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          navigate(t.route);
                          onClose();
                        }}
                        className="text-[11px] font-semibold"
                        style={{ color: 'var(--accent-color)' }}
                      >
                        Go →
                      </button>
                    </div>
                    <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                      {t.summary}
                    </p>
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
