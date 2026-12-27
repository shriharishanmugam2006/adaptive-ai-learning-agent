import React, { useEffect, useRef, useState } from 'react';
import { Mic, MicOff, Pause, Play, Send, Square, Volume2, VolumeX } from 'lucide-react';
import { api } from '../lib/api';
import { ChatMarkdown, stripCitations } from '../components/ChatMarkdown';

interface ChatMsg {
  role: 'user' | 'assistant';
  content: string;
  references?: Array<{ filename: string; excerpt: string }>;
  source_grounded?: boolean;
}

interface SpeechRecognitionInstance {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((e: { results: ArrayLike<{ 0: { transcript: string } }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionInstance;

const QUICK_PROMPTS = [
  'Explain this concept simply with an example',
  'Solve this step-by-step',
  'Summarize key exam points',
  'Explain this code error',
  'Create concise revision notes',
];

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return w.SpeechRecognition || w.webkitSpeechRecognition || null;
}

export function ChatPage() {
  const [docs, setDocs] = useState<Array<{ id: string; filename: string }>>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  // Voice input state
  const [listening, setListening] = useState(false);
  const [voiceNotice, setVoiceNotice] = useState('');
  const recognitionRef = useRef<SpeechRecognitionInstance | null>(null);
  const speechSupported = typeof window !== 'undefined' && Boolean(getSpeechRecognitionCtor());

  // Voice output state
  const [voiceEnabled, setVoiceEnabled] = useState(true);
  const [speakingIdx, setSpeakingIdx] = useState<number | null>(null);
  const [paused, setPaused] = useState(false);
  const ttsSupported = typeof window !== 'undefined' && 'speechSynthesis' in window;

  useEffect(() => {
    api
      .get<{ documents: Array<{ id: string; filename: string }> }>('/documents')
      .then((res) => setDocs(res.documents || []))
      .catch(() => setDocs([]));

    return () => {
      recognitionRef.current?.stop();
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  const stopSpeech = () => {
    if (!ttsSupported) return;
    window.speechSynthesis.cancel();
    setSpeakingIdx(null);
    setPaused(false);
  };

  const speakText = (text: string, idx: number) => {
    if (!ttsSupported || !voiceEnabled) return;
    window.speechSynthesis.cancel();
    const clean = stripCitations(text).replace(/[#*`>]+/g, ' ').replace(/\s+/g, ' ').trim();
    if (!clean) return;
    const utterance = new SpeechSynthesisUtterance(clean);
    utterance.rate = 1.0;
    utterance.onend = () => {
      setSpeakingIdx(null);
      setPaused(false);
    };
    utterance.onerror = () => {
      setSpeakingIdx(null);
      setPaused(false);
    };
    setSpeakingIdx(idx);
    setPaused(false);
    window.speechSynthesis.speak(utterance);
  };

  const togglePauseSpeech = () => {
    if (!ttsSupported || speakingIdx === null) return;
    if (paused) {
      window.speechSynthesis.resume();
      setPaused(false);
    } else {
      window.speechSynthesis.pause();
      setPaused(true);
    }
  };

  const toggleMic = () => {
    setVoiceNotice('');
    if (listening) {
      recognitionRef.current?.stop();
      setListening(false);
      return;
    }
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      setVoiceNotice('Voice input is not supported in this browser. Try Chrome or Edge, or type normally.');
      return;
    }
    try {
      const rec = new Ctor();
      rec.continuous = false;
      rec.interimResults = true;
      rec.lang = 'en-US';
      rec.onresult = (e) => {
        let transcript = '';
        for (let i = 0; i < e.results.length; i += 1) {
          transcript += `${e.results[i][0].transcript} `;
        }
        setInput(transcript.trim());
      };
      rec.onerror = (e) => {
        setListening(false);
        if (e.error === 'not-allowed' || e.error === 'service-not-allowed') {
          setVoiceNotice('Microphone permission denied. Allow microphone access in your browser settings to use voice input.');
        } else {
          setVoiceNotice(`Voice recognition error: ${e.error}. You can continue typing normally.`);
        }
      };
      rec.onend = () => setListening(false);
      recognitionRef.current = rec;
      setListening(true);
      rec.start();
    } catch {
      setListening(false);
      setVoiceNotice('Unable to start microphone right now. Please check browser permissions.');
    }
  };

  const toggleDoc = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || loading) return;
    if (listening) {
      recognitionRef.current?.stop();
      setListening(false);
    }
    const question = input.trim();
    setInput('');
    setError('');
    setVoiceNotice('');
    setMessages((prev) => [...prev, { role: 'user', content: question }]);
    setLoading(true);
    try {
      const res = await api.post<{
        answer: string;
        references?: Array<{ filename: string; excerpt: string }>;
        source_grounded?: boolean;
      }>('/chat', {
        question,
        document_ids: selectedIds,
        history: messages.slice(-6),
      });
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: res.answer,
          references: res.references,
          source_grounded: res.source_grounded,
        },
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Chat request failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="grid lg:grid-cols-4 gap-5">
      <div className="card-surface p-4 space-y-4 h-fit min-w-0">
        <div className="space-y-2">
          <h2 className="text-sm font-bold" style={{ color: 'var(--text-primary)' }}>
            Document Context ({selectedIds.length})
          </h2>
          <p className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
            Optional: select sources for document-grounded answers, or ask any academic/coding question directly.
          </p>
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

        <div className="pt-3 border-t space-y-2" style={{ borderColor: 'var(--border-color)' }}>
          <div className="text-xs font-bold" style={{ color: 'var(--text-primary)' }}>Voice Assistant</div>
          <button
            type="button"
            onClick={() => {
              if (voiceEnabled) stopSpeech();
              setVoiceEnabled((v) => !v);
            }}
            className="w-full px-3 py-1.5 rounded-lg text-xs font-semibold btn-outline flex items-center justify-center gap-1.5"
          >
            {voiceEnabled ? <Volume2 className="w-3.5 h-3.5" style={{ color: 'var(--accent-color)' }} /> : <VolumeX className="w-3.5 h-3.5" />}
            {voiceEnabled ? 'Voice Responses On' : 'Voice Responses Off'}
          </button>
          <p className="text-[10px]" style={{ color: 'var(--text-muted)' }}>
            Uses built-in browser speech (no extra API cost; audio is never stored).
          </p>
        </div>
      </div>

      <div className="lg:col-span-3 min-w-0 card-surface p-5 flex flex-col min-h-[540px]">
        <div className="flex-1 space-y-4 overflow-y-auto mb-4">
          {messages.length === 0 && (
            <div className="text-center py-8 space-y-4">
              <div className="text-sm" style={{ color: 'var(--text-muted)' }}>
                Ask any academic question, programming problem, or select documents on the left for source-grounded answers.
              </div>
              <div className="flex flex-wrap justify-center gap-2">
                {QUICK_PROMPTS.map((p) => (
                  <button
                    key={p}
                    type="button"
                    onClick={() => setInput(p)}
                    className="px-3 py-1.5 rounded-full text-xs btn-outline"
                  >
                    {p}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((m, i) => (
            <div
              key={i}
              className={`p-3.5 rounded-xl text-sm whitespace-pre-wrap min-w-0 [overflow-wrap:anywhere] ${m.role === 'user' ? 'ml-auto max-w-[82%]' : 'max-w-[92%]'}`}
              style={{
                background: m.role === 'user' ? 'var(--accent-soft)' : 'var(--bg-panel)',
                color: 'var(--text-primary)',
              }}
            >
              {m.role === 'assistant' ? (
                <ChatMarkdown text={m.references?.length ? stripCitations(m.content) : m.content} />
              ) : (
                <div>{m.content}</div>
              )}
              {m.references && m.references.length > 0 && (
                <div className="mt-2 pt-2 border-t text-[11px]" style={{ borderColor: 'var(--border-color)', color: 'var(--text-muted)' }}>
                  Sources: {Array.from(new Set(m.references.map((r) => r.filename))).join(', ')}
                </div>
              )}
              {m.role === 'assistant' && ttsSupported && voiceEnabled && (
                <div className="mt-2 pt-2 border-t flex items-center gap-2" style={{ borderColor: 'var(--border-color)' }}>
                  {speakingIdx === i ? (
                    <>
                      <button
                        type="button"
                        onClick={togglePauseSpeech}
                        className="px-2 py-1 rounded-md text-[11px] font-semibold btn-outline flex items-center gap-1"
                      >
                        {paused ? <Play className="w-3 h-3" /> : <Pause className="w-3 h-3" />}
                        {paused ? 'Resume' : 'Pause'}
                      </button>
                      <button
                        type="button"
                        onClick={stopSpeech}
                        className="px-2 py-1 rounded-md text-[11px] font-semibold btn-outline flex items-center gap-1"
                      >
                        <Square className="w-3 h-3" /> Stop
                      </button>
                    </>
                  ) : (
                    <button
                      type="button"
                      onClick={() => speakText(m.content, i)}
                      className="px-2 py-1 rounded-md text-[11px] font-semibold btn-outline flex items-center gap-1"
                    >
                      <Volume2 className="w-3 h-3" style={{ color: 'var(--accent-color)' }} /> Listen
                    </button>
                  )}
                </div>
              )}
            </div>
          ))}
          {loading && <div className="text-xs animate-pulse" style={{ color: 'var(--text-muted)' }}>Generating response…</div>}
        </div>

        {voiceNotice && (
          <div className="mb-2.5 p-2.5 rounded-lg text-xs border border-amber-500/30 bg-amber-500/10" style={{ color: 'var(--text-primary)' }}>
            {voiceNotice}
          </div>
        )}
        {error && <div className="mb-2.5 p-2.5 rounded-lg text-xs text-red-400 bg-red-500/10 border border-red-500/30">{error}</div>}

        <form onSubmit={handleSend} className="flex gap-2">
          <button
            type="button"
            onClick={toggleMic}
            disabled={loading}
            title={speechSupported ? (listening ? 'Stop listening' : 'Speak your question') : 'Voice input unavailable in this browser'}
            aria-label={listening ? 'Stop voice input' : 'Start voice input'}
            className="px-3 py-2.5 rounded-xl border transition shrink-0 flex items-center gap-1"
            style={
              listening
                ? { background: '#EF4444', borderColor: '#EF4444', color: '#fff' }
                : { borderColor: 'var(--border-color)', color: 'var(--text-primary)' }
            }
          >
            {listening ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
          </button>
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={loading}
            placeholder={
              listening
                ? 'Listening… speak your question (you can edit before sending)'
                : 'Ask a question or click the mic to speak…'
            }
            className="flex-1 min-w-0 px-3.5 py-2.5 rounded-xl text-sm input-surface"
          />
          <button
            type="submit"
            disabled={loading || !input.trim()}
            className="px-4 py-2.5 rounded-xl btn-accent flex items-center gap-1.5 text-sm font-semibold shrink-0"
          >
            <Send className="w-4 h-4" />
            Send
          </button>
        </form>
      </div>
    </div>
  );
}
