export type Slide = { title: string; bullets: string[]; layout?: string; key_takeaway?: string; speaker_notes?: string; source_ref?: string; concept_details?: string; quiz_question?: string; quiz_answer?: string };
export const THEMES = {
  navy: { name: 'Navy & Cyan', bg: '#0B1533', card: '#15234A', accent: '#22D3EE', text: '#F8FAFC', muted: '#A5B4CF' },
  light: { name: 'Light', bg: '#F8FAFC', card: '#E8EEF9', accent: '#0369A1', text: '#0F172A', muted: '#475569' },
  violet: { name: 'Violet', bg: '#17112E', card: '#271E4A', accent: '#C4B5FD', text: '#F8FAFC', muted: '#BDB4DA' },
};
export type Theme = (typeof THEMES)['navy'];
// Shapes on a 1280x720 (16:9) slide, shared by the preview, PPTX and PDF.
export type Shape =
  | { k: 'rect'; x: number; y: number; w: number; h: number; fill: string; item?: number }
  | { k: 'text'; x: number; y: number; size: number; color: string; lines: string[]; bold?: boolean; center?: boolean };

function wrap(text: string, width: number, height: number, max: number) {
  for (let size = max; ; size -= 2) {
    const limit = Math.max(6, Math.floor(width / (size * 0.56)));
    const lines: string[] = [];
    let line = '';
    for (let word of String(text || '').split(/\s+/)) {
      while (word.length > limit) { if (line) lines.push(line); line = ''; lines.push(word.slice(0, limit)); word = word.slice(limit); }
      if (line && `${line} ${word}`.length > limit) { lines.push(line); line = word; }
      else line = line ? `${line} ${word}` : word;
    }
    if (line) lines.push(line);
    if (lines.length * size * 1.25 <= height || size <= 12) return { size, lines };
  }
}

export function layoutSlide(s: Slide, i: number, total: number, t: Theme): Shape[] {
  const out: Shape[] = [{ k: 'rect', x: 0, y: 0, w: 1280, h: 720, fill: t.bg }, { k: 'rect', x: 0, y: 0, w: 14, h: 720, fill: t.accent }];
  const rect = (x: number, y: number, w: number, h: number, fill: string, item?: number) => out.push({ k: 'rect', x, y, w, h, fill, item });
  const text = (v: string, x: number, y: number, w: number, h: number, max: number, color = t.text, bold = false, center = false) =>
    out.push({ k: 'text', x: center ? x + w / 2 : x, y, color, bold, center, ...wrap(v, w, h, max) });
  const items = s.bullets.filter((b) => b.trim()).slice(0, 6);
  const n = items.length || 1;
  const kind = s.layout || 'concepts';
  if (kind === 'title') {
    text(s.title, 100, 170, 1080, 200, 68, t.text, true, true);
    rect(540, 390, 200, 8, t.accent);
    text(items.join('  •  '), 140, 440, 1000, 160, 28, t.muted, false, true);
  } else {
    text(s.title, 70, 48, 1140, 100, 42, t.text, true);
    rect(70, 156, 120, 6, t.accent);
    if ((kind === 'process' || kind === 'timeline' || kind === 'diagram') && n <= 5) {
      const w = (1140 - (n - 1) * 40) / n;
      items.forEach((b, j) => {
        const x = 70 + j * (w + 40);
        rect(x, 220, w, 320, t.card, j);
        rect(x + w / 2 - 30, 244, 60, 60, t.accent);
        text(String(j + 1), x, 258, w, 40, 28, t.bg, true, true);
        text(b, x + 16, 330, w - 32, 195, 24);
        if (j < n - 1) text('>', x + w, 358, 40, 50, 34, t.accent, true, true);
      });
    } else {
      const cols = kind === 'summary' || kind === 'example' || n === 1 ? 1 : 2;
      const rows = Math.ceil(n / cols);
      const w = (1140 - (cols - 1) * 24) / cols;
      const h = (390 - (rows - 1) * 18) / rows;
      items.forEach((b, j) => {
        const x = 70 + (j % cols) * (w + 24);
        const y = 190 + Math.floor(j / cols) * (h + 18);
        rect(x, y, w, h, t.card, j);
        rect(x, y, 8, h, t.accent);
        text(b, x + 30, y + 14, w - 50, h - 20, 26);
      });
    }
  }
  if (s.key_takeaway) text(s.key_takeaway, 70, 610, 1140, 52, 24, t.accent, true);
  text(`${s.source_ref || ''}   ${i + 1} / ${total}`, 70, 676, 1140, 24, 15, t.muted);
  return out;
}

const hex = (c: string) => c.slice(1);

export async function exportPptx(slides: Slide[], t: Theme, name: string) {
  const Pptx = (await import('pptxgenjs')).default;
  const deck = new Pptx();
  deck.layout = 'LAYOUT_WIDE'; // 13.333 x 7.5 in, 96 units per inch
  slides.forEach((s, i) => {
    const page = deck.addSlide();
    for (const p of layoutSlide(s, i, slides.length, t)) {
      if (p.k === 'rect') page.addShape('rect', { x: p.x / 96, y: p.y / 96, w: p.w / 96, h: p.h / 96, fill: { color: hex(p.fill) } });
      else if (p.lines.length) {
        const w = p.center ? 1140 : 1210 - p.x;
        page.addText(p.lines.join('\n'), {
          x: (p.center ? p.x - w / 2 : p.x) / 96, y: p.y / 96, w: w / 96, h: (p.lines.length * p.size * 1.25 + 6) / 96,
          fontSize: p.size * 0.75, color: hex(p.color), bold: p.bold, align: p.center ? 'center' : 'left', valign: 'top', margin: 0, fontFace: 'Arial',
        });
      }
    }
    if (s.speaker_notes) page.addNotes(s.speaker_notes);
  });
  await deck.writeFile({ fileName: `${name}.pptx` });
}

export async function exportPdf(slides: Slide[], t: Theme, name: string) {
  const { jsPDF } = await import('jspdf');
  const pdf = new jsPDF({ orientation: 'landscape', unit: 'px', format: [1280, 720], hotfixes: ['px_scaling'] });
  slides.forEach((s, i) => {
    if (i) pdf.addPage([1280, 720], 'landscape');
    for (const p of layoutSlide(s, i, slides.length, t)) {
      if (p.k === 'rect') { pdf.setFillColor(p.fill); pdf.rect(p.x, p.y, p.w, p.h, 'F'); }
      else {
        pdf.setFont('helvetica', p.bold ? 'bold' : 'normal');
        pdf.setFontSize(p.size * 0.75);
        pdf.setTextColor(p.color);
        p.lines.forEach((l, j) => pdf.text(l, p.x, p.y + j * p.size * 1.25, { align: p.center ? 'center' : 'left', baseline: 'top' }));
      }
    }
  });
  pdf.save(`${name}.pdf`);
}
