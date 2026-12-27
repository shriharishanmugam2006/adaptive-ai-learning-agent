import { useRef, useState } from 'react';
import { exportPdf, exportPptx, layoutSlide, THEMES, type Slide } from '../lib/slides';

export function SlideDeck({ title, initial }: { title: string; initial: Slide[] }) {
  const [slides, setSlides] = useState<Slide[]>(() => initial.map((s) => ({ ...s, bullets: s.bullets || [] })));
  const [index, setIndex] = useState(0);
  const [theme, setTheme] = useState<keyof typeof THEMES>('navy');
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [picked, setPicked] = useState<number | null>(null);
  const [panel, setPanel] = useState<'' | 'details' | 'quiz' | 'answer'>('');
  const stage = useRef<HTMLDivElement>(null);
  const touchX = useRef(0);
  const i = Math.min(index, slides.length - 1);
  const slide = slides[i];
  const go = (n: number) => {
    setIndex(Math.max(0, Math.min(slides.length - 1, n)));
    setPicked(null);
    setPanel('');
  };
  const fullScreen = () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else if (stage.current?.requestFullscreen) stage.current.requestFullscreen().catch(() => setError('Full screen was blocked by the browser.'));
    else setError('This browser does not support full screen.');
  };
  const points = slide.bullets.filter((b) => b.trim());
  const update = (patch: Partial<Slide>) => setSlides((all) => all.map((s, j) => (j === i ? { ...s, ...patch } : s)));
  const name = title.replace(/[^\p{L}\p{N} _-]/gu, '').trim() || 'lumina-presentation';
  const download = async (fn: typeof exportPptx) => {
    setBusy(true);
    setError('');
    try { await fn(slides, THEMES[theme], name); }
    catch { setError('Download failed. Check your connection and try again.'); }
    finally { setBusy(false); }
  };
  const button = 'px-3 py-2 rounded-lg btn-outline text-xs disabled:opacity-50';
  const field = 'w-full rounded-lg p-2 text-sm input-surface';

  return (
    <div className="card-surface p-3 space-y-3 max-w-4xl mx-auto">
      <div className="flex flex-wrap gap-2 items-center">
        <select aria-label="Slide theme" className="rounded-lg p-2 text-xs input-surface" value={theme} onChange={(e) => setTheme(e.target.value as keyof typeof THEMES)}>
          {Object.entries(THEMES).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}
        </select>
        <button type="button" className={button} onClick={fullScreen}>Full screen</button>
        <button type="button" className={button} onClick={() => setEditing(!editing)}>{editing ? 'Done editing' : 'Edit slide'}</button>
        <button type="button" className={button} disabled={busy} onClick={() => download(exportPptx)}>Download PPTX</button>
        <button type="button" className={button} disabled={busy} onClick={() => download(exportPdf)}>Download PDF</button>
      </div>
      {error && <p className="text-xs text-red-400">{error}</p>}
      <style>{'@keyframes slideIn{from{opacity:0;transform:translateX(24px)}to{opacity:1;transform:none}}.slide-in{animation:slideIn .35s ease}@media (prefers-reduced-motion:reduce){.slide-in{animation:none}}.deck-stage:fullscreen{display:flex;flex-direction:column;justify-content:center;background:#000;padding:12px;color:#fff}.deck-stage:fullscreen svg{max-height:85vh}'}</style>
      <div
        ref={stage}
        tabIndex={0}
        className="deck-stage space-y-2"
        onKeyDown={(e) => { if (e.key === 'ArrowRight') go(i + 1); if (e.key === 'ArrowLeft') go(i - 1); }}
        onTouchStart={(e) => { touchX.current = e.touches[0].clientX; }}
        onTouchEnd={(e) => { const d = e.changedTouches[0].clientX - touchX.current; if (Math.abs(d) > 50) go(i + (d < 0 ? 1 : -1)); }}
      >
      <svg key={i} viewBox="0 0 1280 720" className="w-full rounded-lg slide-in" aria-label={slide.title}>
        {layoutSlide(slide, i, slides.length, THEMES[theme]).map((p, k) =>
          p.k === 'rect' ? <rect key={k} x={p.x} y={p.y} width={p.w} height={p.h} fill={p.fill} style={p.item === undefined ? undefined : { cursor: 'pointer' }} stroke={p.item !== undefined && p.item === picked ? THEMES[theme].accent : undefined} strokeWidth={5} onClick={p.item === undefined ? undefined : () => setPicked(p.item!)} /> : (
            <text key={k} pointerEvents="none" fill={p.color} fontSize={p.size} fontWeight={p.bold ? 700 : 400} textAnchor={p.center ? 'middle' : 'start'} fontFamily="Arial, sans-serif">
              {p.lines.map((l, j) => <tspan key={j} x={p.x} y={p.y + p.size * 0.85 + j * p.size * 1.25}>{l}</tspan>)}
            </text>
          ))}
      </svg>
      {picked !== null && points[picked] && <p className="panel-surface p-3 text-base">{points[picked]}</p>}
      <div className="flex justify-between items-center">
        <button type="button" className={button} disabled={i === 0} onClick={() => go(i - 1)}>← Previous</button>
        <span className="text-xs">{i + 1} / {slides.length}</span>
        <button type="button" className={button} disabled={i === slides.length - 1} onClick={() => go(i + 1)}>Next →</button>
      </div>
      </div>
      <div className="flex flex-wrap gap-2">
        {slide.concept_details && <button type="button" className={button} onClick={() => setPanel(panel === 'details' ? '' : 'details')}>Explain more</button>}
        {slide.quiz_question && <button type="button" className={button} onClick={() => setPanel(panel === 'quiz' || panel === 'answer' ? '' : 'quiz')}>Quiz me</button>}
      </div>
      {panel === 'details' && <p className="panel-surface p-3 text-sm">{slide.concept_details}</p>}
      {(panel === 'quiz' || panel === 'answer') && (
        <div className="panel-surface p-3 text-sm space-y-2">
          <p>{slide.quiz_question}</p>
          {panel === 'answer' ? <p style={{ color: 'var(--accent-color)' }}>{slide.quiz_answer}</p> : <button type="button" className={button} onClick={() => setPanel('answer')}>Show answer</button>}
        </div>
      )}
      {editing && (
        <div className="space-y-2">
          <input aria-label="Title" className={field} value={slide.title} onChange={(e) => update({ title: e.target.value })} />
          <textarea aria-label="Points, one per line" rows={6} className={field} value={slide.bullets.join('\n')} onChange={(e) => update({ bullets: e.target.value.split('\n') })} />
          <input aria-label="Takeaway" placeholder="Takeaway" className={field} value={slide.key_takeaway || ''} onChange={(e) => update({ key_takeaway: e.target.value })} />
          <select aria-label="Layout" className={field} value={slide.layout || 'concepts'} onChange={(e) => update({ layout: e.target.value })}>
            {['title', 'concepts', 'visual', 'comparison', 'process', 'timeline', 'diagram', 'example', 'summary'].map((l) => <option key={l}>{l}</option>)}
          </select>
          <button type="button" className={button} disabled={slides.length === 1} onClick={() => { setSlides(slides.filter((_, j) => j !== i)); setIndex(Math.max(0, i - 1)); }}>Delete slide</button>
        </div>
      )}
    </div>
  );
}
