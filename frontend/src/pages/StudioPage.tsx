import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Download,
  GitBranch,
  Layers,
  LayoutGrid,
  Presentation,
  Sparkles,
  ZoomIn,
  ZoomOut,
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

type StudioTab = 'flashcards' | 'study_guides' | 'infographics' | 'mindmaps' | 'quizzes' | 'presentations';

const TABS: Array<{ key: StudioTab; label: string; icon: typeof Layers }> = [
  { key: 'flashcards', label: 'Flashcards', icon: Layers },
  { key: 'study_guides', label: 'Study Guides', icon: BookOpen },
  { key: 'infographics', label: 'Infographics', icon: LayoutGrid },
  { key: 'mindmaps', label: 'Mind Maps', icon: GitBranch },
  { key: 'quizzes', label: 'Practice Quizzes', icon: Sparkles },
  { key: 'presentations', label: 'Presentations', icon: Presentation },
];

interface MindNode {
  title?: string;
  label?: string;
  topic?: string;
  children?: MindNode[];
  subtopics?: Array<MindNode | string>;
}

function MindMapBranch({ node }: { node: MindNode | string }) {
  const [open, setOpen] = useState(true);
  if (typeof node === 'string') {
    return (
      <div className="pl-4 py-1 text-xs" style={{ color: 'var(--text-secondary)' }}>
        • {node}
      </div>
    );
  }
  const title = node.title || node.label || node.topic || 'Concept';
  const children: Array<MindNode | string> = node.children || node.subtopics || [];
  return (
    <div className="pl-3 border-l my-1.5" style={{ borderColor: 'var(--border-color)' }}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-1.5 text-sm font-semibold py-1"
        style={{ color: 'var(--text-primary)' }}
      >
        {children.length > 0 && (
          open ? <ChevronDown className="w-3.5 h-3.5" style={{ color: 'var(--accent-color)' }} /> : <ChevronRight className="w-3.5 h-3.5" style={{ color: 'var(--accent-color)' }} />
        )}
        <span>{title}</span>
      </button>
      {open && children.length > 0 && (
        <div className="pl-2">
          {children.map((c, idx) => (
            <MindMapBranch key={idx} node={c} />
          ))}
        </div>
      )}
    </div>
  );
}

export function StudioPage() {
  const [params, setParams] = useSearchParams();
  const initialTab = (params.get('tab') as StudioTab) || 'flashcards';
  const [activeTab, setActiveTab] = useState<StudioTab>(TABS.some((t) => t.key === initialTab) ? initialTab : 'flashcards');
  const [docs, setDocs] = useState<Array<{ id: string; filename: string }>>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<Record<string, unknown> | null>(null);

  // Flashcards state
  const [cardIdx, setCardIdx] = useState(0);
  const [flipped, setFlipped] = useState(false);
  const [reviewedCards, setReviewedCards] = useState<number[]>([]);
  // Mind map zoom state
  const [zoom, setZoom] = useState(1);
  // Presentation slide state
  const [slideIdx, setSlideIdx] = useState(0);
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
      setSlideIdx(0);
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
  const slides = (content.slides as Array<{ title: string; bullets: string[]; visual_idea?: string; speaker_notes?: string }>) || [];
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
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
        {TABS.map(({ key, label, icon: Icon }) => {
          const active = activeTab === key;
          return (
            <button
              key={key}
              type="button"
              onClick={() => switchTab(key)}
              className="card-surface p-3 flex flex-col items-center gap-1.5 text-center transition"
              style={
                active
                  ? { background: 'var(--btn-primary)', color: '#fff', borderColor: 'var(--btn-primary)' }
                  : { color: 'var(--text-secondary)' }
              }
            >
              <Icon className="w-4 h-4" />
              <span className="text-xs font-semibold">{label}</span>
            </button>
          );
        })}
      </div>

      {/* Source selector + Generate button */}
      <div className="card-surface p-4 flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div className="flex flex-wrap gap-3 items-center">
          <span className="text-xs font-semibold" style={{ color: 'var(--text-primary)' }}>Sources:</span>
          {docs.length === 0 ? (
            <span className="text-xs" style={{ color: 'var(--text-muted)' }}>Upload a document in Upload Documents first.</span>
          ) : (
            docs.map((d) => (
              <label key={d.id} className="flex items-center gap-1.5 text-xs cursor-pointer" style={{ color: 'var(--text-secondary)' }}>
                <input
                  type="checkbox"
                  checked={selectedIds.includes(d.id)}
                  onChange={() =>
                    setSelectedIds((prev) =>
                      prev.includes(d.id) ? prev.filter((x) => x !== d.id) : [...prev, d.id]
                    )
                  }
                />
                {d.filename}
              </label>
            ))
          )}
        </div>
        <button type="button" disabled={loading || selectedIds.length === 0} onClick={generate} className="px-4 py-2 rounded-xl text-sm font-semibold btn-accent shrink-0">
          {loading ? 'Generating…' : `Generate ${TABS.find((t) => t.key === activeTab)?.label}`}
        </button>
      </div>

      {error && <div className="p-3 rounded-xl text-xs text-red-400 bg-red-500/10 border border-red-500/30">{error}</div>}

      {/* Module Workspace */}
      <div className="card-surface p-6 min-h-[260px]">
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
          <div className="space-y-3">
            <div className="flex gap-2 justify-end">
              <button type="button" onClick={() => setZoom((z) => Math.max(0.6, z - 0.15))} className="p-1.5 rounded-lg btn-outline" aria-label="Zoom out"><ZoomOut className="w-4 h-4" /></button>
              <button type="button" onClick={() => setZoom((z) => Math.min(1.6, z + 0.15))} className="p-1.5 rounded-lg btn-outline" aria-label="Zoom in"><ZoomIn className="w-4 h-4" /></button>
            </div>
            {result ? (
              <div className="overflow-auto">
                <div style={{ transform: `scale(${zoom})`, transformOrigin: 'top left' }} className="p-4 panel-surface text-sm min-w-[280px]">
                  <div className="font-bold text-base mb-2" style={{ color: 'var(--accent-color)' }}>
                    {String(content.central_topic || 'Mind Map')}
                  </div>
                  {branches.length > 0 ? (
                    branches.map((b, i) => <MindMapBranch key={i} node={b} />)
                  ) : (
                    <pre className="text-xs whitespace-pre-wrap" style={{ color: 'var(--text-secondary)' }}>
                      {JSON.stringify(content, null, 2)}
                    </pre>
                  )}
                </div>
              </div>
            ) : (
              <p className="text-sm text-center py-10" style={{ color: 'var(--text-muted)' }}>Select a source to generate an interactive expandable mind map.</p>
            )}
          </div>
        )}

        {activeTab === 'presentations' && (
          slides.length > 0 ? (
            <div className="space-y-4">
              <div className="panel-surface p-6 space-y-3">
                <div className="flex justify-between items-center text-xs">
                  <span className="font-bold" style={{ color: 'var(--accent-color)' }}>Slide {slideIdx + 1} / {slides.length}</span>
                  <button
                    type="button"
                    onClick={() => downloadJson('lumina-presentation.json', content)}
                    className="px-2.5 py-1 rounded-lg btn-outline text-[11px] flex items-center gap-1"
                  >
                    <Download className="w-3 h-3" /> Export JSON
                  </button>
                </div>
                <h3 className="text-xl font-bold" style={{ color: 'var(--text-primary)' }}>{slides[slideIdx]?.title}</h3>
                <ul className="list-disc pl-5 space-y-1.5 text-sm" style={{ color: 'var(--text-secondary)' }}>
                  {(slides[slideIdx]?.bullets || []).map((b, i) => <li key={i}>{b}</li>)}
                </ul>
                {slides[slideIdx]?.speaker_notes && (
                  <div className="pt-2 border-t text-xs" style={{ borderColor: 'var(--border-color)', color: 'var(--text-muted)' }}>
                    <strong>Speaker notes:</strong> {slides[slideIdx].speaker_notes}
                  </div>
                )}
              </div>
              <div className="flex justify-between">
                <button type="button" onClick={() => setSlideIdx((i) => (i - 1 + slides.length) % slides.length)} className="px-3 py-1.5 rounded-lg btn-outline text-xs">← Previous Slide</button>
                <button type="button" onClick={() => setSlideIdx((i) => (i + 1) % slides.length)} className="px-3 py-1.5 rounded-lg btn-accent text-xs">Next Slide →</button>
              </div>
            </div>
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
                <pre className="text-xs whitespace-pre-wrap panel-surface p-4" style={{ color: 'var(--text-secondary)' }}>
                  {JSON.stringify(content, null, 2)}
                </pre>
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
