/**
 * Deterministic quiz answer evaluator shared by Practice Quizzes and Trivia Time.
 * Evaluates MCQs by option ID (correct_index) first, then exact normalized text,
 * and supports contradiction-safe semantic matching for descriptive answers.
 */

export interface EvaluatableQuestion {
  question: string;
  options?: string[];
  correct_index?: number;
  correct_answer?: string;
  answer?: string;
  explanation?: string;
  question_type?: 'mcq' | 'true_false' | 'fill_blank' | 'short_answer' | 'descriptive';
}

export interface EvaluationResultItem {
  question_type: string;
  is_correct: boolean;
  status: 'correct' | 'incorrect' | 'unanswered';
  match_method: string;
  correct_index: number | null;
  correct_answer: string;
  explanation: string;
}

export interface AssessmentEvaluation {
  results: EvaluationResultItem[];
  score: number;
  total_questions: number;
  correct_count: number;
  incorrect_count: number;
  unanswered_count: number;
  percentage: number;
}

const OPTION_PREFIX_RE = /^\s*(?:[A-Da-d][).:]|\d+[).:])\s*/;
const NON_ALNUM_RE = /[^a-z0-9\s]+/g;
const SPACE_RE = /\s+/g;

const STOP_WORDS = new Set([
  'a', 'an', 'the', 'is', 'are', 'was', 'were', 'be', 'been', 'being',
  'in', 'on', 'at', 'to', 'for', 'of', 'with', 'by', 'from', 'as',
  'that', 'this', 'it', 'its', 'and', 'or', 'can', 'which', 'also',
  'very', 'used', 'type', 'kind', 'hosted',
]);

const NEGATION_WORDS = new Set([
  'not', 'no', 'never', 'none', 'neither', 'nor', 'without',
  'cannot', 'cant', 'isnt', 'arent', 'wasnt', 'werent',
  'doesnt', 'dont', 'didnt', 'false', 'incorrect',
]);

const ANTONYM_PAIRS: Array<[string, string]> = [
  ['nosql', 'sql'],
  ['nosql', 'relational'],
  ['nonrelational', 'relational'],
  ['realtime', 'batch'],
  ['client', 'server'],
  ['read', 'write'],
  ['allow', 'deny'],
  ['true', 'false'],
  ['online', 'offline'],
  ['cloud', 'local'],
  ['synchronous', 'asynchronous'],
  ['public', 'private'],
  ['authenticated', 'unauthenticated'],
  ['collection', 'table'],
  ['json', 'xml'],
];

const SYNONYMS: Record<string, string> = {
  db: 'database',
  dbs: 'database',
  databases: 'database',
  docs: 'document',
  documents: 'document',
  collections: 'collection',
  clients: 'client',
  servers: 'server',
  rules: 'rule',
  queries: 'query',
  real: 'realtime',
  time: 'realtime',
  sync: 'synchronize',
  syncs: 'synchronize',
  synchronizes: 'synchronize',
  synchronized: 'synchronize',
  synchronization: 'synchronize',
  auth: 'authentication',
  authenticate: 'authentication',
  authenticated: 'authentication',
  nonrelational: 'nosql',
};

export function normalizeAnswer(text: unknown): string {
  return String(text ?? '')
    .trim()
    .replace(OPTION_PREFIX_RE, '')
    .replace(/-/g, ' ')
    .toLowerCase()
    .replace(NON_ALNUM_RE, ' ')
    .replace(SPACE_RE, ' ')
    .trim();
}

function contentTokens(text: string): Set<string> {
  const tokens = normalizeAnswer(text).split(' ').filter(Boolean);
  const out = new Set<string>();
  for (const tok of tokens) {
    if (STOP_WORDS.has(tok) || NEGATION_WORDS.has(tok)) continue;
    const mapped = SYNONYMS[tok] ?? tok;
    if (!STOP_WORDS.has(mapped)) out.add(mapped);
  }
  return out;
}

export function hasContradiction(userAnswer: string, expectedAnswer: string): boolean {
  const userRaw = new Set(normalizeAnswer(userAnswer).split(' ').filter(Boolean));
  const expRaw = new Set(normalizeAnswer(expectedAnswer).split(' ').filter(Boolean));

  const userNeg = Array.from(userRaw).some((t) => NEGATION_WORDS.has(t));
  const expNeg = Array.from(expRaw).some((t) => NEGATION_WORDS.has(t));
  if (userNeg !== expNeg) return true;

  const userC = contentTokens(userAnswer);
  const expC = contentTokens(expectedAnswer);
  for (const [a, b] of ANTONYM_PAIRS) {
    if ((expC.has(a) && userC.has(b) && !userC.has(a)) || (expC.has(b) && userC.has(a) && !userC.has(b))) {
      return true;
    }
  }
  return false;
}

export function answersMatchExact(userAnswer: unknown, expectedAnswer: unknown): boolean {
  const u = normalizeAnswer(userAnswer);
  const e = normalizeAnswer(expectedAnswer);
  return Boolean(u && e && u === e);
}

export function answersMatchSemantic(userAnswer: unknown, expectedAnswer: unknown, threshold = 0.72): boolean {
  const uStr = String(userAnswer ?? '').trim();
  const eStr = String(expectedAnswer ?? '').trim();
  if (!uStr || !eStr) return false;
  if (answersMatchExact(uStr, eStr)) return true;
  if (hasContradiction(uStr, eStr)) return false;

  const uTokens = contentTokens(uStr);
  const eTokens = contentTokens(eStr);
  if (uTokens.size === 0 || eTokens.size === 0) return false;

  let overlap = 0;
  for (const tok of uTokens) {
    if (eTokens.has(tok)) overlap += 1;
  }
  if (overlap === 0) return false;

  const recall = overlap / eTokens.size;
  const precision = overlap / uTokens.size;
  const f1 = (2 * precision * recall) / (precision + recall);
  return recall >= 0.99 || (recall >= 0.75 && precision >= 0.65) || f1 >= threshold;
}

export function resolveCorrectIndex(q: EvaluatableQuestion): number | null {
  const opts = Array.isArray(q.options) ? q.options : [];
  if (typeof q.correct_index === 'number' && Number.isInteger(q.correct_index) && q.correct_index >= 0 && q.correct_index < opts.length) {
    return q.correct_index;
  }
  const expectedText = q.correct_answer || q.answer || '';
  if (expectedText && opts.length > 0) {
    const idx = opts.findIndex((o) => answersMatchExact(o, expectedText));
    if (idx >= 0) return idx;
  }
  return null;
}

export function resolveCorrectAnswerText(q: EvaluatableQuestion): string {
  const opts = Array.isArray(q.options) ? q.options : [];
  const idx = resolveCorrectIndex(q);
  if (idx !== null && idx < opts.length) {
    return String(opts[idx]).trim();
  }
  return String(q.correct_answer || q.answer || '').trim();
}

export function isMcqSelectionCorrect(
  q: EvaluatableQuestion,
  selectedIndex: number | null | undefined,
  selectedText?: string | null
): boolean {
  const correctIdx = resolveCorrectIndex(q);
  if (selectedIndex !== null && selectedIndex !== undefined && correctIdx !== null) {
    if (selectedIndex === correctIdx) return true;
  }
  const expectedText = resolveCorrectAnswerText(q);
  if (selectedText && answersMatchExact(selectedText, expectedText)) {
    return true;
  }
  return false;
}

/**
 * Call the authoritative backend evaluator endpoint (POST /api/v1/quizzes/evaluate).
 * Falls back to the identical local evaluator only if the backend is temporarily unreachable.
 */
export async function evaluateAssessmentAuthoritative(
  apiPost: <T>(path: string, body: unknown) => Promise<T>,
  items: Array<{
    question: EvaluatableQuestion;
    selected_index?: number | null;
    selected_text?: string | null;
    question_type?: string;
  }>
): Promise<AssessmentEvaluation> {
  try {
    return await apiPost<AssessmentEvaluation>('/quizzes/evaluate', { items });
  } catch {
    const results: EvaluationResultItem[] = items.map(({ question, selected_index, selected_text, question_type }) => {
      const correctIdx = resolveCorrectIndex(question);
      const correctText = resolveCorrectAnswerText(question);
      const isEmpty = (selected_index === null || selected_index === undefined) && !String(selected_text ?? '').trim();
      if (isEmpty) {
        return {
          question_type: question_type || question.question_type || 'mcq',
          is_correct: false,
          status: 'unanswered',
          match_method: 'none',
          correct_index: correctIdx,
          correct_answer: correctText,
          explanation: String(question.explanation || ''),
        };
      }
      const ok = isMcqSelectionCorrect(question, selected_index, selected_text);
      return {
        question_type: question_type || question.question_type || 'mcq',
        is_correct: ok,
        status: ok ? 'correct' : 'incorrect',
        match_method: selected_index !== null && selected_index !== undefined && ok ? 'option_id' : 'fallback',
        correct_index: correctIdx,
        correct_answer: correctText,
        explanation: String(question.explanation || ''),
      };
    });
    const correctCount = results.filter((r) => r.status === 'correct').length;
    const incorrectCount = results.filter((r) => r.status === 'incorrect').length;
    const unansweredCount = results.filter((r) => r.status === 'unanswered').length;
    const total = results.length;
    return {
      results,
      score: correctCount,
      total_questions: total,
      correct_count: correctCount,
      incorrect_count: incorrectCount,
      unanswered_count: unansweredCount,
      percentage: total > 0 ? Math.round((correctCount / total) * 1000) / 10 : 0,
    };
  }
}
