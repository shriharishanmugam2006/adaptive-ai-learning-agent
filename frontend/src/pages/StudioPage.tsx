import { useEffect, useRef, useState } from 'react';
import { useLocation, useSearchParams } from 'react-router-dom';
import {
  BookOpen,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  GitBranch,
  Layers,
  LayoutGrid,
  Plus,
  Presentation,
  Sparkles,
} from 'lucide-react';
import { api } from '../lib/api';
import {
  evaluateAssessmentAuthoritative,
  isMcqSelectionCorrect,
  resolveCorrectAnswerText,
  resolveCorrectIndex,
  type AssessmentEvaluation,
  type EvaluatableQuestion,
} from '../lib/answerEval';
import { SlideDeck } from '../components/SlideDeck';
import type { Slide } from '../lib/slides';
import { MindMap, type MindNode } from '../components/MindMap';

type StudioTab = 'flashcards' | 'study_guides' | 'infographics' | 'mindmaps' | 'quizzes' | 'presentations';

const TABS: Array<{ key: StudioTab; label: string; icon: typeof Layers }> = [
  { key: 'flashcards', label: 'Flashcards', icon: Layers },
  { key: 'study_guides', label: 'Study Guides', icon: BookOpen },
  { key: 'infographics', label: 'Infographics', icon: LayoutGrid },
  { key: 'mindmaps', label: 'Mind Maps', icon: GitBranch },
  { key: 'quizzes', label: 'Practice Quizzes', icon: Sparkles },
  { key: 'presentations', label: 'Presentations', icon: Presentation },
];

interface InfographicData {
  subtitle?: string;
  core_concepts?: string[];
  process_flow?: Array<{ step_title: string; detail: string }>;
  comparisons?: Array<{ concept_a: string; point_a: string; concept_b: string; point_b: string }>;
}

function InfographicView({ content }: { content: unknown }) {
  const data = content as InfographicData;
  const concepts = data.core_concepts ?? [];
  const steps = data.process_flow ?? [];
  const comparisons = data.comparisons ?? [];
  const [known, setKnown] = useState<number[]>([]);
  const [openStep, setOpenStep] = useState(0);
  const [sides, setSides] = useState<Record<number, 'a' | 'b'>>({});
  const [playing, setPlaying] = useState(false);
  const [placed, setPlaced] = useState(0);
  const [wrong, setWrong] = useState<number | null>(null);
  const [misses, setMisses] = useState(0);
  const [order, setOrder] = useState<number[]>([]);

  const startGame = () => {
    const mixed = steps.map((_, i) => i);
    for (let i = mixed.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [mixed[i], mixed[j]] = [mixed[j], mixed[i]];
    }
    setOrder(mixed);
    setPlaced(0);
    setMisses(0);
    setWrong(null);
    setPlaying(true);
  };

  const pick = (i: number) => {
    if (i === placed) {
      setPlaced(placed + 1);
      setWrong(null);
    } else {
      setWrong(i);
      setMisses(misses + 1);
    }
  };
  const accent = 'var(--accent-color)';
  const border = 'var(--border-color)';

  return (
    <div className="space-y-6" style={{ color: 'var(--text-primary)' }}>
      {data.subtitle && <p className="text-sm" style={{ color: 'var(--text-muted)' }}>{data.subtitle}</p>}

      {concepts.length > 0 && (
        <section className="space-y-2">
          <h4 className="text-sm font-bold">Tap what you know ({known.length}/{concepts.length})</h4>
          <div className="h-2 rounded-full overflow-hidden" style={{ background: 'var(--accent-soft)' }}>
            <div className="h-full rounded-full transition-all duration-500" style={{ width: `${(known.length / concepts.length) * 100}%`, background: accent }} />
          </div>
          {known.length === concepts.length && <p className="text-sm font-bold">🎉 You know them all!</p>}
          <div className="flex flex-wrap gap-2">
            {concepts.map((c, i) => {
              const on = known.includes(i);
              return (
                <button key={i} type="button" aria-pressed={on} onClick={() => setKnown((k) => (on ? k.filter((x) => x !== i) : [...k, i]))} className="px-3 py-1.5 rounded-full border text-xs font-semibold transition active:scale-95" style={{ borderColor: on ? accent : border, background: on ? 'var(--accent-soft)' : 'transparent' }}>
                  {on ? '✓ ' : ''}{c}
                </button>
              );
            })}
          </div>
        </section>
      )}

      {steps.length > 0 && (
        <section className="space-y-2">
          <div className="flex justify-between items-center gap-2">
            <h4 className="text-sm font-bold">{playing ? 'Tap the steps in order' : 'Step by step'}</h4>
            <button type="button" onClick={playing ? () => setPlaying(false) : startGame} className="px-3 py-1.5 rounded-full text-xs font-semibold btn-accent active:scale-95">
              {playing ? 'Back to learning' : '🎮 Play'}
            </button>
          </div>
          {playing && (
            <div className="space-y-2" aria-live="polite">
              {steps.slice(0, placed).map((step, i) => (
                <div key={i} className="p-3 rounded-2xl border text-sm font-semibold" style={{ borderColor: accent, background: 'var(--accent-soft)' }}>
                  ✓ {i + 1}. {step.step_title}
                </div>
              ))}
              {order.filter((i) => i >= placed).map((i) => (
                <button key={i} type="button" onClick={() => pick(i)} className={`w-full p-3 rounded-2xl text-sm font-semibold btn-outline active:scale-95 transition ${wrong === i ? 'border-red-500 text-red-500' : ''}`}>
                  {steps[i].step_title}{wrong === i ? ' ✗ Not yet' : ''}
                </button>
              ))}
              {placed === steps.length && (
                <div className="text-center space-y-2 p-3">
                  <p className="text-base font-bold">🏆 {misses === 0 ? 'Perfect round!' : `Done with ${misses} wrong ${misses === 1 ? 'tap' : 'taps'}.`}</p>
                  <button type="button" onClick={startGame} className="px-4 py-2 rounded-xl text-sm font-semibold btn-accent">Play again</button>
                </div>
              )}
            </div>
          )}
          {!playing && steps.map((step, i) => (
            <button key={i} type="button" aria-expanded={openStep === i} onClick={() => setOpenStep(openStep === i ? -1 : i)} className="w-full flex gap-3 text-left p-3 rounded-2xl border transition active:scale-[0.98]" style={{ borderColor: openStep === i ? accent : border }}>
              <span className="w-7 h-7 shrink-0 rounded-full btn-accent flex items-center justify-center text-xs font-bold">{i + 1}</span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-semibold pt-1">{step.step_title}</span>
                {openStep === i && <span className="block text-xs mt-2 leading-relaxed">{step.detail}</span>}
              </span>
              <span aria-hidden="true" style={{ color: accent }}>{openStep === i ? '−' : '+'}</span>
            </button>
          ))}
        </section>
      )}

      {comparisons.length > 0 && (
        <section className="space-y-2">
          <h4 className="text-sm font-bold">Compare</h4>
          {comparisons.map((c, i) => {
            const side = sides[i] ?? 'a';
            return (
              <div key={i} className="panel-surface p-3 space-y-3">
                <div className="grid grid-cols-2 gap-2">
                  {(['a', 'b'] as const).map((k) => (
                    <button key={k} type="button" aria-pressed={side === k} onClick={() => setSides((v) => ({ ...v, [i]: k }))} className={`px-2 py-2 rounded-xl text-xs font-semibold ${side === k ? 'btn-accent' : 'btn-outline'}`}>
                      {k === 'a' ? c.concept_a : c.concept_b}
                    </button>
                  ))}
                </div>
                <p className="text-sm leading-relaxed">{side === 'a' ? c.point_a : c.point_b}</p>
              </div>
            );
          })}
        </section>
      )}
    </div>
  );
}

export function StudioPage() {
  const [params, setParams] = useSearchParams();
  const initialTab = (params.get('tab') as StudioTab) || 'flashcards';
  const [activeTab, setActiveTab] = useState<StudioTab>(TABS.some((t) => t.key === initialTab) ? initialTab : 'flashcards');
  const [docs, setDocs] = useState<Array<{ id: string; filename: string }>>([]);
  const location = useLocation();
  // Files picked on My Documents arrive already selected.
  const [selectedIds, setSelectedIds] = useState<string[]>(() => (location.state as { docIds?: string[] } | null)?.docIds ?? []);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<Record<string, unknown> | null>(null);

  // Flashcards state
  const [cardIdx, setCardIdx] = useState(0);
  const [flipped, setFlipped] = useState(false);
  const [reviewedCards, setReviewedCards] = useState<number[]>([]);
  // Practice quiz interactive state (keyed by question index -> option ID or text answer)
  const [quizType, setQuizType] = useState<'mcq' | 'true_false' | 'fill_blank' | 'short_answer' | 'descriptive'>('mcq');
  const [quizDifficulty, setQuizDifficulty] = useState<'easy' | 'medium' | 'hard'>('medium');
  const [quizCount, setQuizCount] = useState(5);
  const [quizFresh, setQuizFresh] = useState(false);
  const [quizSelections, setQuizSelections] = useState<Record<number, number>>({});
  const [quizTextAnswers, setQuizTextAnswers] = useState<Record<number, string>>({});
  const [quizSubmitted, setQuizSubmitted] = useState(false);
  const [quizEvaluation, setQuizEvaluation] = useState<AssessmentEvaluation | null>(null);
  const [quizEvaluating, setQuizEvaluating] = useState(false);
  const [quizSaveError, setQuizSaveError] = useState(false);

  const [sheetOpen, setSheetOpen] = useState(false);
  const workspaceRef = useRef<HTMLDivElement>(null);

  // Bring a freshly generated result into view.
  useEffect(() => {
    if (result) workspaceRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, [result]);

  const toggleSource = (id: string) =>
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  useEffect(() => {
    api
      .get<{ documents: Array<{ id: string; filename: string }> }>('/documents')
      .then((res) => setDocs(res.documents || []))
      .catch(() => setDocs([]));
  }, []);

  const switchTab = (key: StudioTab) => {
    setActiveTab(key);
    setResult(null);
    setError('');
    setReviewedCards([]);
    setQuizSelections({});
    setQuizSubmitted(false);
    setQuizEvaluation(null);
    setParams({ tab: key });
  };

  const generate = async () => {
    if (selectedIds.length === 0) {
      setError('Please select at least one uploaded document first.');
      return;
    }
    setLoading(true);
    setError('');
    setResult(null);
    try {
      const endpoint =
        activeTab === 'quizzes'
          ? '/quizzes/generate-typed'
          : activeTab === 'study_guides'
          ? '/study-guides/generate'
          : `/${activeTab}/generate`;
      const payload =
        activeTab === 'quizzes'
          ? {
              document_ids: selectedIds,
              question_type: quizType,
              difficulty: quizDifficulty,
              num_questions: quizCount,
              use_cache: !quizFresh,
              fresh: quizFresh,
            }
          : { document_ids: selectedIds };
      const data = await api.post<Record<string, unknown>>(endpoint, payload);
      setResult(data);
      setCardIdx(0);
      setFlipped(false);
      setReviewedCards([]);
      
      setQuizSelections({});
      setQuizTextAnswers({});
      setQuizSubmitted(false);
      setQuizEvaluation(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Generation failed.');
    } finally {
      setLoading(false);
    }
  };

  const downloadJson = (filename: string, data: unknown) => {
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  const content = (result?.content as Record<string, unknown>) || result || {};
  const flashcards = Array.isArray(content) ? content : (content.flashcards as Array<Record<string, string>>) || [];
  const slides = (content.slides as Slide[]) || [];
  const questions = (content.questions as EvaluatableQuestion[]) || [];
  const branches = (content.branches as Array<MindNode | string>) || [];

  const quizScore =
    quizEvaluation?.score ??
    questions.reduce((acc, q, i) => {
      const chosenIdx = quizSelections[i];
      const chosenText = chosenIdx !== undefined ? q.options?.[chosenIdx] : undefined;
      return acc + (isMcqSelectionCorrect(q, chosenIdx, chosenText) ? 1 : 0);
    }, 0);

  const handleSubmitPracticeQuiz = async () => {
    setQuizEvaluating(true);
    try {
      const items = questions.map((q, i) => {
        const qType = q.question_type || quizType;
        if (qType === 'fill_blank' || qType === 'short_answer' || qType === 'descriptive') {
          return {
            question: q,
            selected_index: null,
            selected_text: quizTextAnswers[i] ?? '',
            question_type: qType,
          };
        }
        const chosenIdx = quizSelections[i];
        const opts = q.options || (qType === 'true_false' ? ['True', 'False'] : []);
        return {
          question: q,
          selected_index: chosenIdx !== undefined ? chosenIdx : null,
          selected_text: chosenIdx !== undefined ? opts[chosenIdx] ?? null : null,
          question_type: qType,
        };
      });
      const evaluation = await evaluateAssessmentAuthoritative(api.post, items);
      setQuizEvaluation(evaluation);
      setQuizSubmitted(true);
      // Save to Quiz History. The score stays on screen even if saving fails.
      setQuizSaveError(false);
      api
        .post('/history', {
          title: `Practice Quiz (${quizType.replace('_', ' ')})`,
          difficulty: String(result?.difficulty || quizDifficulty),
          source: String(result?.source_provider || 'gemini_ai'),
          items,
        })
        .catch(() => setQuizSaveError(true));
    } finally {
      setQuizEvaluating(false);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>Learning Studio</h1>
        <p className="text-xs mt-0.5" style={{ color: 'var(--text-muted)' }}>
          Six interactive AI study modules powered by your explicitly selected documents.
        </p>
      </div>

      {/* 6 equally prominent module tabs */}
      <div className="grid grid-cols-3 lg:grid-cols-6 gap-2">
        {TABS.map(({ key, label, icon: Icon }) => {
          const active = activeTab === key;
          return (
            <button
              key={key}
              type="button"
              onClick={() => switchTab(key)}
              className="card-surface px-1.5 py-3 flex flex-col items-center gap-1.5 text-center transition active:scale-95"
              style={
                active
                  ? { background: 'var(--btn-primary)', color: '#fff', borderColor: 'var(--btn-primary)' }
                  : { color: 'var(--text-secondary)' }
              }
            >
              <Icon className="w-5 h-5" />
              <span className="text-[11px] leading-tight font-semibold">{label}</span>
            </button>
          );
        })}
      </div>

      {/* Selected sources + Generate */}
      <div className="card-surface p-3 space-y-3">
        {selectedIds.length > 0 && (
          <div className="flex gap-2 overflow-x-auto">
            {docs.filter((d) => selectedIds.includes(d.id)).map((d) => (
              <button key={d.id} type="button" onClick={() => toggleSource(d.id)} aria-label={`Remove ${d.filename}`} className="shrink-0 flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs btn-outline">
                <FileText className="w-3 h-3" style={{ color: 'var(--accent-color)' }} />
                <span className="max-w-[11rem] truncate">{d.filename}</span>
                <span aria-hidden="true">×</span>
              </button>
            ))}
          </div>
        )}
        <div className="flex gap-2">
          <button type="button" onClick={() => setSheetOpen(true)} aria-label="Add sources" className="px-3 py-2.5 rounded-xl btn-outline shrink-0 active:scale-95">
            <Plus className="w-4 h-4" />
          </button>
          <button type="button" disabled={loading} onClick={selectedIds.length === 0 ? () => setSheetOpen(true) : generate} className="flex-1 px-4 py-2.5 rounded-xl text-sm font-semibold btn-accent">
            {loading ? 'Generating…' : selectedIds.length === 0 ? 'Choose your notes' : `Generate ${TABS.find((t) => t.key === activeTab)?.label}`}
          </button>
        </div>
      </div>

      {sheetOpen && (
        <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/50" onClick={() => setSheetOpen(false)}>
          <div
            role="dialog"
            aria-label="Add your notes"
            onClick={(e) => e.stopPropagation()}
            className="w-full sm:max-w-md max-h-[75dvh] overflow-y-auto rounded-t-3xl sm:rounded-3xl p-4 space-y-3"
            style={{ background: 'var(--bg-card)', color: 'var(--text-primary)' }}
          >
            <div className="w-10 h-1 rounded-full mx-auto sm:hidden" style={{ background: 'var(--border-color)' }} />
            <h2 className="text-base font-bold">Add your notes</h2>
            {docs.length === 0 && <p className="text-xs">Upload a document in Upload Documents first.</p>}
            {docs.map((d) => {
              const on = selectedIds.includes(d.id);
              return (
                <button
                  key={d.id}
                  type="button"
                  aria-pressed={on}
                  onClick={() => toggleSource(d.id)}
                  className="w-full flex items-center gap-3 p-3 rounded-2xl border text-left text-sm transition active:scale-95"
                  style={{ borderColor: on ? 'var(--accent-color)' : 'var(--border-color)', background: on ? 'var(--accent-soft)' : 'transparent' }}
                >
                  <FileText className="w-5 h-5 shrink-0" style={{ color: 'var(--accent-color)' }} />
                  <span className="flex-1 min-w-0 [overflow-wrap:anywhere]">{d.filename}</span>
                  <span className="shrink-0 font-bold" style={{ color: 'var(--accent-color)' }}>{on ? '✓' : '+'}</span>
                </button>
              );
            })}
            <button type="button" onClick={() => setSheetOpen(false)} className="w-full py-2.5 rounded-2xl btn-accent text-sm font-semibold">
              Done
            </button>
          </div>
        </div>
      )}

      {error && <div className="p-3 rounded-xl text-xs text-red-400 bg-red-500/10 border border-red-500/30">{error}</div>}

      {/* Module Workspace */}
      <div ref={workspaceRef} className="card-surface p-4 sm:p-6 min-h-[260px] scroll-mt-16">
        {activeTab === 'flashcards' && (
          flashcards.length > 0 ? (
            <div className="max-w-lg mx-auto space-y-4">
              <div className="flex justify-between items-center text-xs" style={{ color: 'var(--text-muted)' }}>
                <span>Card {cardIdx + 1} / {flashcards.length}</span>
                <span>Reviewed: {reviewedCards.length} / {flashcards.length}</span>
              </div>
              <button
                type="button"
                onClick={() => setFlipped((v) => !v)}
                className="w-full panel-surface p-10 text-center min-h-[180px] flex flex-col justify-center transition hover:scale-[1.01]"
              >
                <div className="text-[11px] uppercase font-bold mb-2" style={{ color: 'var(--accent-color)' }}>
                  {flipped ? 'Answer (click to flip)' : 'Prompt (click to reveal)'}
                </div>
                <div className="text-lg font-semibold" style={{ color: 'var(--text-primary)' }}>
                  {flipped ? flashcards[cardIdx]?.back : flashcards[cardIdx]?.front}
                </div>
              </button>
              <div className="flex flex-wrap gap-2 justify-between items-center">
                <button
                  type="button"
                  onClick={() => { setCardIdx((i) => (i - 1 + flashcards.length) % flashcards.length); setFlipped(false); }}
                  className="px-3 py-1.5 rounded-lg btn-outline text-xs flex items-center gap-1"
                >
                  <ChevronLeft className="w-4 h-4" /> Prev
                </button>
                <button
                  type="button"
                  onClick={() => setReviewedCards((prev) => (prev.includes(cardIdx) ? prev : [...prev, cardIdx]))}
                  className="px-3 py-1.5 rounded-lg btn-outline text-xs flex items-center gap-1"
                >
                  <CheckCircle2 className="w-3.5 h-3.5" style={{ color: reviewedCards.includes(cardIdx) ? '#10B981' : 'var(--text-muted)' }} />
                  {reviewedCards.includes(cardIdx) ? 'Reviewed' : 'Mark Reviewed'}
                </button>
                <button
                  type="button"
                  onClick={() => { setCardIdx((i) => (i + 1) % flashcards.length); setFlipped(false); }}
                  className="px-3 py-1.5 rounded-lg btn-accent text-xs flex items-center gap-1"
                >
                  Next <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            </div>
          ) : (
            <p className="text-sm text-center py-10" style={{ color: 'var(--text-muted)' }}>Select a source and generate interactive flip flashcards.</p>
          )
        )}

        {activeTab === 'mindmaps' && (
          result ? (
            branches.length > 0 ? (
              <MindMap topic={String(content.central_topic || 'Mind Map')} branches={branches} />
            ) : (
              <pre className="text-xs whitespace-pre-wrap" style={{ color: 'var(--text-secondary)' }}>
                {JSON.stringify(content, null, 2)}
              </pre>
            )
          ) : (
            <p className="text-sm text-center py-10" style={{ color: 'var(--text-muted)' }}>Select a source to generate an interactive expandable mind map.</p>
          )
        )}

        {activeTab === 'presentations' && (
          slides.length > 0 ? (
            <SlideDeck title={String(content.deck_title || '')} initial={slides} />
          ) : (
            <p className="text-sm text-center py-10" style={{ color: 'var(--text-muted)' }}>Select a source to generate and navigate presentation slides.</p>
          )
        )}

        {activeTab === 'quizzes' && (
          <div className="space-y-4">
            <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3 panel-surface p-3.5 text-xs">
              <div>
                <label className="block font-semibold mb-1" style={{ color: 'var(--text-secondary)' }}>Question Type</label>
                <select
                  value={quizType}
                  onChange={(e) => setQuizType(e.target.value as typeof quizType)}
                  className="w-full px-2.5 py-1.5 rounded-lg input-surface"
                >
                  <option value="mcq">Multiple Choice (MCQ)</option>
                  <option value="true_false">True / False</option>
                  <option value="fill_blank">Fill in the Blank</option>
                  <option value="short_answer">Short Answer</option>
                  <option value="descriptive">Descriptive</option>
                </select>
              </div>
              <div>
                <label className="block font-semibold mb-1" style={{ color: 'var(--text-secondary)' }}>Difficulty</label>
                <select
                  value={quizDifficulty}
                  onChange={(e) => setQuizDifficulty(e.target.value as typeof quizDifficulty)}
                  className="w-full px-2.5 py-1.5 rounded-lg input-surface"
                >
                  <option value="easy">Easy</option>
                  <option value="medium">Medium</option>
                  <option value="hard">Hard</option>
                </select>
              </div>
              <div>
                <label className="block font-semibold mb-1" style={{ color: 'var(--text-secondary)' }}>Questions (Untimed)</label>
                <input
                  type="number"
                  min={1}
                  max={15}
                  value={quizCount}
                  onChange={(e) => setQuizCount(Math.max(1, Math.min(15, Number(e.target.value) || 5)))}
                  className="w-full px-2.5 py-1.5 rounded-lg input-surface"
                />
              </div>
              <label className="flex items-end gap-2 pb-1.5 cursor-pointer" style={{ color: 'var(--text-secondary)' }}>
                <input type="checkbox" checked={quizFresh} onChange={(e) => setQuizFresh(e.target.checked)} />
                <span>Generate fresh (bypass cache)</span>
              </label>
            </div>

            {questions.length > 0 ? (
            <div className="space-y-4">
              {Boolean(result?.cached) && (
                <div className="text-[11px] font-medium" style={{ color: 'var(--accent-color)' }}>
                  Served from smart cache (saved an AI API call). Toggle “Generate fresh” for new questions.
                </div>
              )}
              {questions.map((q, i) => {
                const qType = q.question_type || quizType;
                const evalItem = quizEvaluation?.results[i];
                const correctIdx = resolveCorrectIndex(q);
                const correctText = evalItem?.correct_answer || resolveCorrectAnswerText(q);
                const chosenIdx = quizSelections[i];
                const isQuestionRight = evalItem
                  ? evalItem.is_correct
                  : quizSubmitted &&
                    isMcqSelectionCorrect(
                      q,
                      chosenIdx,
                      chosenIdx !== undefined ? q.options?.[chosenIdx] : undefined
                    );
                const displayOpts = qType === 'true_false' ? ['True', 'False'] : (q.options || []);
                const isTextType = qType === 'fill_blank' || qType === 'short_answer' || qType === 'descriptive';

                return (
                  <div key={i} className="panel-surface p-4 text-sm space-y-2.5">
                    <div className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                      {i + 1}. {q.question}
                    </div>
                    {isTextType ? (
                      qType === 'descriptive' ? (
                        <textarea
                          rows={3}
                          disabled={quizSubmitted}
                          value={quizTextAnswers[i] || ''}
                          onChange={(e) => setQuizTextAnswers((prev) => ({ ...prev, [i]: e.target.value }))}
                          placeholder="Write your descriptive answer…"
                          className="w-full px-3 py-2 rounded-lg text-xs input-surface"
                        />
                      ) : (
                        <input
                          type="text"
                          disabled={quizSubmitted}
                          value={quizTextAnswers[i] || ''}
                          onChange={(e) => setQuizTextAnswers((prev) => ({ ...prev, [i]: e.target.value }))}
                          placeholder={qType === 'fill_blank' ? 'Type the missing term…' : 'Type your short answer…'}
                          className="w-full px-3 py-2 rounded-lg text-xs input-surface"
                        />
                      )
                    ) : (
                      <div className="grid sm:grid-cols-2 gap-2 text-xs">
                        {displayOpts.map((opt, oi) => {
                          const selected = chosenIdx === oi;
                          const isRight = quizSubmitted && isMcqSelectionCorrect(q, oi, opt);
                          const isWrong = quizSubmitted && selected && !isRight;
                          return (
                            <button
                              key={oi}
                              type="button"
                              disabled={quizSubmitted}
                              onClick={() => setQuizSelections((prev) => ({ ...prev, [i]: oi }))}
                              className="text-left px-3 py-2 rounded-lg border transition"
                              style={{
                                borderColor: isRight ? '#10B981' : isWrong ? '#EF4444' : selected ? 'var(--accent-color)' : 'var(--border-color)',
                                background: isRight ? 'rgba(16,185,129,0.14)' : isWrong ? 'rgba(239,68,68,0.14)' : selected ? 'var(--accent-soft)' : 'transparent',
                                color: 'var(--text-primary)',
                              }}
                            >
                              {opt}
                            </button>
                          );
                        })}
                      </div>
                    )}
                    {quizSubmitted && (
                      <div className="text-xs pt-1 space-y-1" style={{ color: 'var(--text-muted)' }}>
                        <div style={{ color: isQuestionRight ? '#10B981' : '#EF4444', fontWeight: 600 }}>
                          {isQuestionRight
                            ? 'Correct!'
                            : `Incorrect · Correct answer: ${correctText || (correctIdx !== null ? `Option ${correctIdx + 1}` : 'Unavailable')}`}
                        </div>
                        {(evalItem?.explanation || q.explanation) && (
                          <div>
                            <strong>Explanation:</strong> {evalItem?.explanation || q.explanation}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
              <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
                {!quizSubmitted ? (
                  <button
                    type="button"
                    disabled={quizEvaluating}
                    onClick={handleSubmitPracticeQuiz}
                    className="px-4 py-2 rounded-xl text-sm font-semibold btn-accent"
                  >
                    {quizEvaluating ? 'Evaluating…' : 'Submit Answers'}
                  </button>
                ) : (
                  <div className="text-sm font-bold flex flex-wrap gap-3" style={{ color: 'var(--accent-color)' }}>
                    <span>
                      Score: {quizScore} / {questions.length} ({quizEvaluation?.percentage ?? Math.round((quizScore / questions.length) * 100)}%)
                    </span>
                    {quizEvaluation && (
                      <span className="text-xs font-medium" style={{ color: 'var(--text-muted)' }}>
                        Correct: {quizEvaluation.correct_count} · Incorrect: {quizEvaluation.incorrect_count} · Unanswered: {quizEvaluation.unanswered_count}
                      </span>
                    )}
                    {quizSaveError && (
                      <span className="text-xs font-medium" style={{ color: '#EF4444' }}>
                        This result was not saved to Quiz History.
                      </span>
                    )}
                  </div>
                )}
              </div>
            </div>
            ) : (
              <p className="text-sm text-center py-8" style={{ color: 'var(--text-muted)' }}>
                Select a source and generate unlimited untimed {quizType.replace('_', ' ')} practice questions.
              </p>
            )}
          </div>
        )}

        {activeTab === 'study_guides' && (
          result ? (
            <div className="space-y-4">
              <div className="flex justify-between items-center">
                <h3 className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>
                  {String(content.title || 'Study Guide')}
                </h3>
                <button type="button" onClick={() => downloadJson('lumina-study-guide.json', content)} className="px-2.5 py-1 rounded-lg btn-outline text-xs flex items-center gap-1">
                  <Download className="w-3 h-3" /> Export
                </button>
              </div>
              {Boolean(content.overview) && <p className="text-sm panel-surface p-4" style={{ color: 'var(--text-secondary)' }}>{String(content.overview)}</p>}
              {Array.isArray(content.sections) && content.sections.length > 0 ? (
                <div className="grid md:grid-cols-2 gap-3">
                  {(content.sections as Array<Record<string, unknown>>).map((sec, i) => (
                    <div key={i} className="panel-surface p-4 space-y-1.5 text-xs">
                      <div className="font-bold text-sm" style={{ color: 'var(--accent-color)' }}>{String(sec.heading || sec.title || `Section ${i + 1}`)}</div>
                      {Boolean(sec.summary) && <p style={{ color: 'var(--text-secondary)' }}>{String(sec.summary)}</p>}
                      {Array.isArray(sec.points) && (
                        <ul className="list-disc pl-4 space-y-1" style={{ color: 'var(--text-secondary)' }}>
                          {(sec.points as string[]).map((pt, pi) => <li key={pi}>{String(pt)}</li>)}
                        </ul>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <pre className="text-xs whitespace-pre-wrap panel-surface p-4" style={{ color: 'var(--text-secondary)' }}>
                  {JSON.stringify(content, null, 2)}
                </pre>
              )}
            </div>
          ) : (
            <p className="text-sm text-center py-10" style={{ color: 'var(--text-muted)' }}>
              Select a source and click Generate to create a structured study guide.
            </p>
          )
        )}

        {activeTab === 'infographics' && (
          result ? (
            <div className="space-y-4">
              <div className="flex justify-between items-center">
                <h3 className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>
                  {String(content.title || 'Visual Infographic')}
                </h3>
                <button type="button" onClick={() => downloadJson('lumina-infographic.json', content)} className="px-2.5 py-1 rounded-lg btn-outline text-xs flex items-center gap-1">
                  <Download className="w-3 h-3" /> Export
                </button>
              </div>
              {Array.isArray(content.blocks) && content.blocks.length > 0 ? (
                <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
                  {(content.blocks as Array<Record<string, unknown>>).map((b, i) => (
                    <div key={i} className="panel-surface p-4 space-y-1.5 border-t-4" style={{ borderTopColor: 'var(--accent-color)' }}>
                      <div className="font-bold text-sm" style={{ color: 'var(--text-primary)' }}>{String(b.title || b.label || `Key Point ${i + 1}`)}</div>
                      {Boolean(b.value) && <div className="text-xl font-extrabold" style={{ color: 'var(--accent-color)' }}>{String(b.value)}</div>}
                      {Boolean(b.description) && <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>{String(b.description)}</p>}
                    </div>
                  ))}
                </div>
              ) : (
                <InfographicView key={String(content.title)} content={content} />
              )}
            </div>
          ) : (
            <p className="text-sm text-center py-10" style={{ color: 'var(--text-muted)' }}>
              Select a source and click Generate to create an educational infographic.
            </p>
          )
        )}
      </div>
    </div>
  );
}
