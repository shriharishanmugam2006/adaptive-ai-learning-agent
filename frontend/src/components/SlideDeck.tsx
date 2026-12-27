import { useState } from 'react';
import { exportPdf, exportPptx, layoutSlide, THEMES, type Slide } from '../lib/slides';

export function SlideDeck({ title, initial }: { title: string; initial: Slide[] }) {
  const [slides, setSlides] = useState<Slide[]>(() => initial.map((s) => ({ ...s, bullets: s.bullets || [] })));
  const [index, setIndex] = useState(0);
  const [theme, setTheme] = useState<keyof typeof THEMES>('navy');
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const i = Math.min(index, slides.length - 1);
  const slide = slides[i];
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
        <button type="button" className={button} onClick={() => setEditing(!editing)}>{editing ? 'Done editing' : 'Edit slide'}</button>
        <button type="button" className={button} disabled={busy} onClick={() => download(exportPptx)}>Download PPTX</button>
        <button type="button" className={button} disabled={busy} onClick={() => download(exportPdf)}>Download PDF</button>
      </div>
      {error && <p className="text-xs text-red-400">{error}</p>}
      <svg viewBox="0 0 1280 720" className="w-full rounded-lg" role="img" aria-label={slide.title}>
        {layoutSlide(slide, i, slides.length, THEMES[theme]).map((p, k) =>
          p.k === 'rect' ? <rect key={k} x={p.x} y={p.y} width={p.w} height={p.h} fill={p.fill} /> : (
            <text key={k} fill={p.color} fontSize={p.size} fontWeight={p.bold ? 700 : 400} textAnchor={p.center ? 'middle' : 'start'} fontFamily="Arial, sans-serif">
              {p.lines.map((l, j) => <tspan key={j} x={p.x} y={p.y + p.size * 0.85 + j * p.size * 1.25}>{l}</tspan>)}
            </text>
          ))}
      </svg>
      <div className="flex justify-between items-center">
        <button type="button" className={button} disabled={i === 0} onClick={() => setIndex(i - 1)}>← Previous</button>
        <span className="text-xs">{i + 1} / {slides.length}</span>
        <button type="button" className={button} disabled={i === slides.length - 1} onClick={() => setIndex(i + 1)}>Next →</button>
      </div>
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
