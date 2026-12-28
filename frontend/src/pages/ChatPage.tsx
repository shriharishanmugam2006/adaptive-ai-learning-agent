import { useLocation } from 'react-router-dom';
import React, { useEffect, useRef, useState } from 'react';
import { BookOpen, Bug, Copy, FileText, Lightbulb, ListChecks, Mic, MicOff, Pause, Play, Plus, Send, Upload, Square, Volume2, VolumeX } from 'lucide-react';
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

const STARTERS = [
  { label: 'Explain simply', icon: Lightbulb, prompt: 'Explain this concept simply with an example: ' },
  { label: 'Solve step by step', icon: ListChecks, prompt: 'Solve this step-by-step: ' },
  { label: 'Exam key points', icon: BookOpen, prompt: 'Summarize key exam points on: ' },
  { label: 'Fix a code error', icon: Bug, prompt: 'Explain this code error: ' },
  { label: 'Revision notes', icon: FileText, prompt: 'Create concise revision notes on: ' },
];

const FOLLOW_UPS = [
  { label: 'Simpler', prompt: 'Explain your last answer in simpler words.' },
  { label: 'Example', prompt: 'Give a real-world example of your last answer.' },
  { label: 'Quiz me', prompt: 'Quiz me with 3 questions on your last answer. Wait for my replies before showing the answers.' },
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
  const location = useLocation();
  // Files picked on My Documents arrive already selected.
  const [selectedIds, setSelectedIds] = useState<string[]>(() => (location.state as { docIds?: string[] } | null)?.docIds ?? []);
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [optionsOpen, setOptionsOpen] = useState(false);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [uploading, setUploading] = useState('');
  const [uploadError, setUploadError] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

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

  // Show a new question at the bottom, and a new answer from its first line.
  useEffect(() => {
    const list = listRef.current;
    const last = list?.lastElementChild as HTMLElement | null;
    if (list && last) {
      list.scrollTop += last.getBoundingClientRect().top - list.getBoundingClientRect().top;
    }
  }, [messages.length, loading]);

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

  const copyAnswer = (text: string, idx: number) => {
    navigator.clipboard?.writeText(stripCitations(text)).then(() => setCopiedIdx(idx)).catch(() => {});
  };

  // Upload from the notes panel, then select the new files straight away.
  const uploadFiles = async (files: File[]) => {
    if (uploading || files.length === 0) return;
    setUploadError('');
    const knownIds = new Set(docs.map((d) => d.id));
    const failed: string[] = [];
    for (const file of files) {
      setUploading(file.name);
      try {
        const formData = new FormData();
        formData.append('file', file);
        await api.upload('/documents/upload', formData);
      } catch (err) {
        failed.push(`${file.name}: ${err instanceof Error ? err.message : 'Upload failed.'}`);
      }
    }
    try {
      const res = await api.get<{ documents: typeof docs }>('/documents?limit=200');
      const all = res.documents || [];
      setDocs(all);
      const added = all.filter((d) => !knownIds.has(d.id)).map((d) => d.id);
      setSelectedIds((prev) => [...prev, ...added.filter((id) => !prev.includes(id))]);
    } catch {
      failed.push('Could not refresh your file list. Reload the page.');
    }
    setUploadError(failed.join(' '));
    setUploading('');
  };

  const handleSend = (e: React.FormEvent) => {
    e.preventDefault();
    send(input);
  };

  const send = async (text: string) => {
    if (!text.trim() || loading) return;
    if (listening) {
      recognitionRef.current?.stop();
      setListening(false);
    }
    const question = text.trim();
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
    <div className="max-w-3xl mx-auto w-full">
      <div className="min-w-0 card-surface p-3 lg:p-5 flex flex-col h-[calc(100dvh-5.5rem)] min-h-[360px] md:h-[calc(100dvh-6.5rem)]">
        <div ref={listRef} className="flex-1 min-h-0 space-y-4 overflow-y-auto mb-3">
          {messages.length === 0 && (
            <div className="py-4 space-y-4">
              <div className="text-lg font-bold" style={{ color: 'var(--text-primary)' }}>
                What shall we learn today?
              </div>
              <div className="grid grid-cols-2 gap-2">
                {STARTERS.map(({ label, icon: Icon, prompt }) => (
                  <button
                    key={label}
                    type="button"
                    onClick={() => {
                      setInput(prompt);
                      inputRef.current?.focus();
                    }}
                    className="p-3 rounded-xl btn-outline text-left text-xs font-semibold space-y-2 transition active:scale-95 last:col-span-2"
                  >
                    <Icon className="w-5 h-5" style={{ color: 'var(--accent-color)' }} />
                    <div>{label}</div>
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((m, i) => (
            <div
              key={i}
              className={`p-3.5 rounded-xl text-sm whitespace-pre-wrap min-w-0 [overflow-wrap:anywhere] ${m.role === 'user' ? 'ml-auto max-w-[82%]' : 'max-w-full lg:max-w-[92%]'}`}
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
          {loading && (
            <div role="status" aria-label="Generating response" className="flex gap-1.5 p-3">
              {[0, 150, 300].map((delay) => (
                <span key={delay} className="w-2 h-2 rounded-full animate-bounce motion-reduce:animate-none" style={{ background: 'var(--accent-color)', animationDelay: `${delay}ms` }} />
              ))}
            </div>
          )}
        </div>

        {voiceNotice && (
          <div className="mb-2.5 p-2.5 rounded-lg text-xs border border-amber-500/30 bg-amber-500/10" style={{ color: 'var(--text-primary)' }}>
            {voiceNotice}
          </div>
        )}
        {error && <div className="mb-2.5 p-2.5 rounded-lg text-xs text-red-400 bg-red-500/10 border border-red-500/30">{error}</div>}

        {!loading && messages[messages.length - 1]?.role === 'assistant' && (
          <div className="flex flex-wrap gap-2 mb-2">
            {FOLLOW_UPS.map((f) => (
              <button key={f.label} type="button" onClick={() => send(f.prompt)} className="px-3 py-1.5 rounded-full text-xs font-semibold btn-outline active:scale-95">
                {f.label}
              </button>
            ))}
            <button
              type="button"
              onClick={() => copyAnswer(messages[messages.length - 1].content, messages.length - 1)}
              className="px-3 py-1.5 rounded-full text-xs font-semibold btn-outline flex items-center gap-1"
            >
              <Copy className="w-3 h-3" /> {copiedIdx === messages.length - 1 ? 'Copied' : 'Copy'}
            </button>
          </div>
        )}

        {selectedIds.length > 0 && (
          <div className="flex gap-2 overflow-x-auto mb-2">
            {docs.filter((d) => selectedIds.includes(d.id)).map((d) => (
              <button key={d.id} type="button" onClick={() => toggleDoc(d.id)} aria-label={`Remove ${d.filename}`} className="shrink-0 flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs btn-outline">
                <FileText className="w-3 h-3" style={{ color: 'var(--accent-color)' }} />
                <span className="max-w-[11rem] truncate">{d.filename}</span>
                <span aria-hidden="true">×</span>
              </button>
            ))}
          </div>
        )}

        <form onSubmit={handleSend} className="flex gap-2">
          <button type="button" onClick={() => setOptionsOpen(true)} aria-label="Add sources and voice settings" className="px-3 py-2.5 rounded-xl btn-outline shrink-0 active:scale-95">
            <Plus className="w-4 h-4" />
          </button>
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
            ref={inputRef}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={loading}
            placeholder={
              listening
                ? 'Listening… speak your question (you can edit before sending)'
                : 'Ask a question…'
            }
            className="flex-1 min-w-0 px-3.5 py-2.5 rounded-xl text-sm input-surface"
          />
          <button
            type="submit"
            disabled={loading || !input.trim()}
            className="px-4 py-2.5 rounded-xl btn-accent flex items-center gap-1.5 text-sm font-semibold shrink-0"
          >
            <Send className="w-4 h-4" />
            <span className="sr-only sm:not-sr-only">Send</span>
          </button>
        </form>
      </div>

      {optionsOpen && (
        <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/50" onClick={() => setOptionsOpen(false)}>
          <div
            role="dialog"
            aria-label="Sources and voice"
            onClick={(e) => e.stopPropagation()}
            className="w-full sm:max-w-md max-h-[75dvh] overflow-y-auto rounded-t-3xl sm:rounded-3xl p-4 space-y-3"
            style={{ background: 'var(--bg-card)', color: 'var(--text-primary)' }}
          >
            <div className="w-10 h-1 rounded-full mx-auto sm:hidden" style={{ background: 'var(--border-color)' }} />
            <h2 className="text-base font-bold">Add your notes</h2>
            {docs.length === 0 && <p className="text-xs">No uploaded documents found. Add one in Upload Documents.</p>}
            {docs.map((d) => {
              const on = selectedIds.includes(d.id);
              return (
                <button
                  key={d.id}
                  type="button"
                  aria-pressed={on}
                  onClick={() => toggleDoc(d.id)}
                  className="w-full flex items-center gap-3 p-3 rounded-2xl border text-left text-sm transition active:scale-95"
                  style={{ borderColor: on ? 'var(--accent-color)' : 'var(--border-color)', background: on ? 'var(--accent-soft)' : 'transparent' }}
                >
                  <FileText className="w-5 h-5 shrink-0" style={{ color: 'var(--accent-color)' }} />
                  <span className="flex-1 min-w-0 [overflow-wrap:anywhere]">{d.filename}</span>
                  <span className="shrink-0 font-bold" style={{ color: 'var(--accent-color)' }}>{on ? '✓' : '+'}</span>
                </button>
              );
            })}
            <label className="w-full flex items-center justify-center gap-2 p-3 rounded-2xl border-2 border-dashed text-sm font-semibold cursor-pointer active:scale-95" style={{ borderColor: 'var(--accent-color)' }}>
              <Upload className="w-4 h-4" />
              <span className="min-w-0 truncate">{uploading ? `Uploading ${uploading}…` : 'Upload a file'}</span>
              <input
                type="file"
                multiple
                accept=".pdf,.txt,.docx,.pptx"
                className="sr-only"
                disabled={uploading !== ''}
                onChange={(e) => {
                  const files = Array.from(e.target.files ?? []);
                  e.target.value = '';
                  uploadFiles(files);
                }}
              />
            </label>
            {uploadError && <p role="alert" className="text-xs text-red-400 break-words">{uploadError}</p>}
            <button
              type="button"
              aria-pressed={voiceEnabled}
              onClick={() => {
                if (voiceEnabled) stopSpeech();
                setVoiceEnabled((v) => !v);
              }}
              className="w-full px-3 py-2.5 rounded-2xl text-sm font-semibold btn-outline flex items-center justify-center gap-2"
            >
              {voiceEnabled ? <Volume2 className="w-4 h-4" /> : <VolumeX className="w-4 h-4" />}
              {voiceEnabled ? 'Voice replies on' : 'Voice replies off'}
            </button>
            <button type="button" onClick={() => setOptionsOpen(false)} className="w-full py-2.5 rounded-2xl btn-accent text-sm font-semibold">
              Done
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
