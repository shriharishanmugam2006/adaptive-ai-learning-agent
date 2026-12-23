"""Theme-aware interactive SVG/HTML/Markdown renderers & exporters for Learning Studio."""

from __future__ import annotations

import html
import math
from typing import Any, Dict, List

from src.styles import get_theme_tokens

_BRANCH_COLORS_DARK = ("#7898FF", "#8B7CF6", "#38BDF8", "#10B981", "#F59E0B", "#F472B6")
_BRANCH_COLORS_LIGHT = ("#5277C3", "#8174CF", "#0284C7", "#059669", "#D97706", "#DB2777")


def _branch_colors(theme: str) -> tuple[str, ...]:
    return _BRANCH_COLORS_LIGHT if theme == "light" else _BRANCH_COLORS_DARK


def _wrap_svg_text(text: str, max_chars: int = 20) -> List[str]:
    words = (text or "").split()
    if not words:
        return [""]
    lines: List[str] = []
    cur = words[0]
    for w in words[1:]:
        if len(cur) + 1 + len(w) <= max_chars:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines[:2]


def build_flashcard_flip_html(
    front: str,
    back: str,
    topic: str,
    card_pos_label: str,
    status_label: str = "Unreviewed",
    theme: str = "dark",
) -> str:
    """Return a refined, smooth 3D CSS flip flashcard matching Dark or Light SaaS tokens."""
    t = get_theme_tokens(theme)
    if status_label == "Know":
        badge_style = f"background:{t['success_soft']};color:{t['success_text']};"
    elif status_label == "Need Revision":
        badge_style = f"background:{t['danger_soft']};color:{t['danger_text']};"
    else:
        badge_style = f"background:{t['accent_soft']};color:{t['accent_text']};"

    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }}
  body {{ margin: 0; background: transparent; color: {t['body']}; padding: 4px; }}
  .scene {{ width: 100%; height: 228px; perspective: 1200px; cursor: pointer; }}
  .card {{
    width: 100%; height: 100%; position: relative;
    transition: transform 0.5s cubic-bezier(0.22, 1, 0.36, 1);
    transform-style: preserve-3d;
  }}
  .card.is-flipped {{ transform: rotateY(180deg); }}
  .face {{
    position: absolute; inset: 0; backface-visibility: hidden; -webkit-backface-visibility: hidden;
    border-radius: 14px; padding: 22px 26px; display: flex; flex-direction: column;
    justify-content: space-between; box-shadow: {t['shadow']};
    border: 1px solid {t['border']};
  }}
  .front {{
    background: {t['card']};
    border-top: 2px solid {t['accent']};
  }}
  .back {{
    background: {t['panel']};
    border-color: {t['secondary']};
    border-top: 2px solid {t['secondary']};
    transform: rotateY(180deg);
  }}
  .top {{ display: flex; justify-content: space-between; align-items: center; font-size: 11px; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; }}
  .pill {{ padding: 3px 9px; border-radius: 6px; font-size: 10.5px; font-weight: 600; }}
  .content {{ font-size: 18px; font-weight: 600; line-height: 1.45; color: {t['heading']}; text-align: center; margin: auto 0; overflow-y: auto; max-height: 128px; }}
  .hint {{ text-align: center; font-size: 11.5px; color: {t['muted']}; }}
</style>
</head>
<body>
  <div class="scene" onclick="document.getElementById('fc').classList.toggle('is-flipped')">
    <div class="card" id="fc">
      <div class="face front">
        <div class="top">
          <span style="color:{t['accent_text']};">QUESTION &middot; {html.escape(card_pos_label)} &middot; {html.escape(topic)}</span>
          <span class="pill" style="{badge_style}">{html.escape(status_label)}</span>
        </div>
        <div class="content">{html.escape(front)}</div>
        <div class="hint">Click card to reveal answer</div>
      </div>
      <div class="face back">
        <div class="top">
          <span style="color:{t['secondary_text']};">ANSWER &middot; {html.escape(card_pos_label)} &middot; {html.escape(topic)}</span>
          <span class="pill" style="{badge_style}">{html.escape(status_label)}</span>
        </div>
        <div class="content" style="font-size:16.5px; font-weight:500;">{html.escape(back)}</div>
        <div class="hint">Click card to return to question</div>
      </div>
    </div>
  </div>
</body>
</html>"""


def build_mindmap_svg(data: Dict[str, Any], theme: str = "dark") -> str:
    """Render a crisp, balanced left/right horizontal tree Mind Map with zero overlaps."""
    t = get_theme_tokens(theme)
    colors = _branch_colors(theme)
    central = str(data.get("central_topic", "Main Topic"))
    branches = list(data.get("branches", []))[:6]

    # Split branches evenly between left and right sides
    right_branches = [(i, b) for i, b in enumerate(branches) if i % 2 == 0]
    left_branches = [(i, b) for i, b in enumerate(branches) if i % 2 == 1]

    def _side_height(side_items: List[tuple[int, Dict[str, Any]]]) -> int:
        if not side_items:
            return 260
        total = 0
        for _, br in side_items:
            subs = len(list(br.get("subtopics", []))[:4])
            total += max(82, subs * 26 + 34)
        return total

    content_h = max(_side_height(right_branches), _side_height(left_branches), 360)
    width = 1220
    height = content_h + 72
    cx, cy = width // 2, height // 2

    elements: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" style="background:{t["panel"]}; border-radius:12px; font-family:Inter,system-ui,sans-serif;">'
    ]

    def _draw_side(side_items: List[tuple[int, Dict[str, Any]]], direction: int) -> None:
        if not side_items:
            return
        total_h = _side_height(side_items)
        cursor_y = (height - total_h) / 2
        branch_x = cx + direction * 235
        bw, bh = 186, 46

        for orig_idx, br in side_items:
            color = colors[orig_idx % len(colors)]
            subs = [str(s).strip() for s in list(br.get("subtopics", []))[:4] if str(s).strip()]
            slot_h = max(82, len(subs) * 26 + 34)
            by = cursor_y + slot_h / 2
            cursor_y += slot_h

            # Smooth cubic bezier from center to branch box
            start_x = cx + direction * 98
            end_x = branch_x - direction * (bw // 2)
            ctrl_x = (start_x + end_x) / 2
            elements.append(
                f'<path d="M {start_x:.0f} {cy:.0f} C {ctrl_x:.0f} {cy:.0f}, {ctrl_x:.0f} {by:.0f}, {end_x:.0f} {by:.0f}" '
                f'fill="none" stroke="{color}" stroke-width="2.2" opacity="0.78"/>'
            )

            # Vertical leaf stack outside the branch box (zero overlap!)
            leaf_start_x = branch_x + direction * (bw // 2)
            leaf_dot_x = leaf_start_x + direction * 30
            leaf_text_x = leaf_dot_x + direction * 9
            anchor = "start" if direction > 0 else "end"

            if subs:
                leaf_span = (len(subs) - 1) * 23
                for j, sub in enumerate(subs):
                    ly = by - leaf_span / 2 + j * 23
                    sub_lbl = sub[:34] + ("…" if len(sub) > 34 else "")
                    c_lx = (leaf_start_x + leaf_dot_x) / 2
                    elements.append(
                        f'<path d="M {leaf_start_x:.0f} {by:.0f} C {c_lx:.0f} {by:.0f}, {c_lx:.0f} {ly:.0f}, {leaf_dot_x:.0f} {ly:.0f}" '
                        f'fill="none" stroke="{color}" stroke-width="1.4" opacity="0.52"/>'
                        f'<circle cx="{leaf_dot_x:.0f}" cy="{ly:.0f}" r="3.6" fill="{color}"/>'
                        f'<text x="{leaf_text_x:.0f}" y="{ly + 4:.0f}" text-anchor="{anchor}" font-size="11" fill="{t["body"]}">'
                        f'{html.escape(sub_lbl)}</text>'
                    )

            # Branch card drawn on top of connectors
            b_lines = _wrap_svg_text(str(br.get("title", "Branch")), 22)
            elements.append(
                f'<rect x="{branch_x - bw // 2:.0f}" y="{by - bh // 2:.0f}" width="{bw}" height="{bh}" rx="10" '
                f'fill="{t["card"]}" stroke="{color}" stroke-width="1.8"/>'
            )
            if len(b_lines) == 1:
                elements.append(
                    f'<text x="{branch_x:.0f}" y="{by + 4:.0f}" text-anchor="middle" font-size="11.8" font-weight="600" fill="{t["heading"]}">'
                    f'{html.escape(b_lines[0])}</text>'
                )
            else:
                elements.append(
                    f'<text x="{branch_x:.0f}" y="{by - 3:.0f}" text-anchor="middle" font-size="11" font-weight="600" fill="{t["heading"]}">'
                    f'{html.escape(b_lines[0])}</text>'
                    f'<text x="{branch_x:.0f}" y="{by + 12:.0f}" text-anchor="middle" font-size="11" font-weight="600" fill="{t["heading"]}">'
                    f'{html.escape(b_lines[1])}</text>'
                )

    _draw_side(right_branches, 1)
    _draw_side(left_branches, -1)

    # Central topic node
    c_lines = _wrap_svg_text(central, 26)
    cw, ch = 232, 70
    elements.append(
        f'<rect x="{cx - cw // 2}" y="{cy - ch // 2}" width="{cw}" height="{ch}" rx="12" '
        f'fill="{t["accent"]}" stroke="{t["secondary"]}" stroke-width="2"/>'
    )
    if len(c_lines) == 1:
        elements.append(
            f'<text x="{cx}" y="{cy + 5}" text-anchor="middle" font-size="13.5" font-weight="700" fill="#FFFFFF">'
            f'{html.escape(c_lines[0])}</text>'
        )
    else:
        elements.append(
            f'<text x="{cx}" y="{cy - 4}" text-anchor="middle" font-size="12.6" font-weight="700" fill="#FFFFFF">'
            f'{html.escape(c_lines[0])}</text>'
            f'<text x="{cx}" y="{cy + 14}" text-anchor="middle" font-size="12.6" font-weight="700" fill="#FFFFFF">'
            f'{html.escape(c_lines[1])}</text>'
        )

    elements.append("</svg>")
    return "\n".join(elements)


def build_interactive_mindmap_html(data: Dict[str, Any], theme: str = "dark") -> str:
    """Wrap mind map SVG with wheel-zoom, drag-pan, and toolbar matched to theme."""
    t = get_theme_tokens(theme)
    svg = build_mindmap_svg(data, theme=theme)
    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; font-family: 'Inter', -apple-system, sans-serif; }}
  body {{ margin: 0; background: {t['panel']}; color: {t['body']}; overflow: hidden; }}
  .wrap {{ position: relative; width: 100%; height: 430px; border: 1px solid {t['border']}; border-radius: 12px; overflow: hidden; background: {t['panel']}; cursor: grab; }}
  .wrap:active {{ cursor: grabbing; }}
  .toolbar {{ position: absolute; top: 10px; right: 10px; z-index: 5; display: flex; gap: 6px; }}
  .toolbar button {{
    background: {t['card']}; color: {t['heading']}; border: 1px solid {t['border_strong']};
    border-radius: 8px; padding: 5px 10px; font-size: 12px; font-weight: 600; cursor: pointer;
    box-shadow: {t['shadow_sm']};
  }}
  .toolbar button:hover {{ background: {t['accent']}; border-color: {t['accent']}; color: #fff; }}
  .hint {{ position: absolute; left: 12px; bottom: 10px; font-size: 11px; color: {t['muted']}; background: {t['card']}; border: 1px solid {t['border']}; padding: 3px 9px; border-radius: 6px; }}
  #stage {{ width: 100%; height: 100%; transform-origin: center center; display: flex; align-items: center; justify-content: center; }}
  #stage svg {{ width: 100%; height: 100%; user-select: none; pointer-events: none; }}
</style>
</head>
<body>
  <div class="wrap" id="wrap">
    <div class="toolbar">
      <button onclick="zoom(1.2)">＋</button>
      <button onclick="zoom(0.82)">－</button>
      <button onclick="resetView()">Reset</button>
    </div>
    <div id="stage">{svg}</div>
    <div class="hint">Scroll to zoom &middot; Drag to pan</div>
  </div>
  <script>
    let scale = 1, tx = 0, ty = 0, dragging = false, sx = 0, sy = 0;
    const stage = document.getElementById('stage');
    const wrap = document.getElementById('wrap');
    function apply() {{ stage.style.transform = `translate(${{tx}}px, ${{ty}}px) scale(${{scale}})`; }}
    function zoom(f) {{ scale = Math.min(3.2, Math.max(0.5, scale * f)); apply(); }}
    function resetView() {{ scale = 1; tx = 0; ty = 0; apply(); }}
    wrap.addEventListener('wheel', e => {{ e.preventDefault(); zoom(e.deltaY < 0 ? 1.12 : 0.89); }}, {{ passive: false }});
    wrap.addEventListener('mousedown', e => {{ dragging = true; sx = e.clientX - tx; sy = e.clientY - ty; }});
    window.addEventListener('mousemove', e => {{ if (!dragging) return; tx = e.clientX - sx; ty = e.clientY - sy; apply(); }});
    window.addEventListener('mouseup', () => dragging = false);
  </script>
</body>
</html>"""


def build_mindmap_markdown(data: Dict[str, Any]) -> str:
    lines = [f"# Mind Map: {data.get('central_topic', 'Main Topic')}", ""]
    for br in data.get("branches", []):
        lines.append(f"## {br.get('title', 'Branch')}")
        if br.get("summary"):
            lines.append(f"> {br['summary']}")
        for sub in br.get("subtopics", []):
            lines.append(f"- {sub}")
        lines.append("")
    return "\n".join(lines).strip()


def build_study_guide_markdown(data: Dict[str, Any]) -> str:
    lines = [
        f"# {data.get('title', 'Study Guide')}",
        "",
        "## Chapter Summary",
        str(data.get("chapter_summary", "")),
        "",
        "## Important Definitions",
    ]
    for d in data.get("definitions", []):
        lines.append(f"- **{d.get('term', '')}:** {d.get('definition', '')}")
    lines.extend(["", "## Key Points"])
    for kp in data.get("key_points", []):
        lines.append(f"- {kp}")
    lines.extend(["", "## Important Questions"])
    for i, q in enumerate(data.get("important_questions", []), start=1):
        lines.append(f"{i}. {q}")
    lines.extend(["", "## Easy Explanation", str(data.get("simple_explanation", ""))])
    return "\n".join(lines).strip()


def build_infographic_html(
    data: Dict[str, Any], standalone: bool = False, theme: str = "dark"
) -> str:
    t = get_theme_tokens(theme)
    colors = _branch_colors(theme)
    concepts_html = "".join(
        f'<span style="display:inline-block;background:{t["accent_soft"]};color:{t["accent_text"]};font-weight:600;'
        f'font-size:0.76rem;padding:0.24rem 0.65rem;border-radius:6px;margin:0.18rem;border:1px solid {t["border"]};">'
        f'{html.escape(str(c))}</span>'
        for c in data.get("core_concepts", [])
    )

    steps_html = ""
    steps = list(data.get("process_flow", []))
    for i, s in enumerate(steps, start=1):
        color = colors[(i - 1) % len(colors)]
        arrow = (
            f'<div style="text-align:center;color:{t["muted"]};font-size:0.9rem;margin:0.18rem 0;">↓</div>'
            if i < len(steps)
            else ""
        )
        steps_html += (
            f'<div style="display:flex;gap:0.7rem;align-items:flex-start;background:{t["panel"]};'
            f'border:1px solid {t["border"]};border-left:3px solid {color};border-radius:10px;padding:0.65rem 0.85rem;">'
            f'<div style="min-width:24px;height:24px;border-radius:6px;background:{color};color:#fff;'
            f'font-size:0.74rem;font-weight:700;display:flex;align-items:center;justify-content:center;">{i}</div>'
            f'<div><div style="font-weight:600;font-size:0.87rem;color:{t["heading"]};">{html.escape(str(s.get("step_title","")))}</div>'
            f'<div style="font-size:0.79rem;color:{t["body"]};margin-top:0.1rem;">{html.escape(str(s.get("detail","")))}</div></div>'
            f'</div>{arrow}'
        )

    comp_html = ""
    for pair in data.get("comparisons", []):
        comp_html += (
            '<div style="display:grid;grid-template-columns:1fr 1fr;gap:0.55rem;margin-top:0.48rem;">'
            f'<div style="background:{t["accent_soft"]};border:1px solid {t["border"]};border-radius:10px;padding:0.6rem 0.78rem;">'
            f'<div style="font-weight:600;font-size:0.8rem;color:{t["accent_text"]};">{html.escape(str(pair.get("concept_a","")))}</div>'
            f'<div style="font-size:0.76rem;color:{t["body"]};margin-top:0.12rem;">{html.escape(str(pair.get("point_a","")))}</div></div>'
            f'<div style="background:{t["secondary_soft"]};border:1px solid {t["border"]};border-radius:10px;padding:0.6rem 0.78rem;">'
            f'<div style="font-weight:600;font-size:0.8rem;color:{t["secondary_text"]};">{html.escape(str(pair.get("concept_b","")))}</div>'
            f'<div style="font-size:0.76rem;color:{t["body"]};margin-top:0.12rem;">{html.escape(str(pair.get("point_b","")))}</div></div>'
            '</div>'
        )

    body = (
        f'<div style="background:{t["card"]};border:1px solid {t["border"]};border-radius:12px;padding:1.15rem;font-family:Inter,system-ui,sans-serif;box-shadow:{t["shadow_sm"]};">'
        f'<div style="border-bottom:1px solid {t["border"]};padding-bottom:0.75rem;margin-bottom:0.8rem;">'
        f'<div style="font-size:1.12rem;font-weight:700;color:{t["heading"]};">{html.escape(str(data.get("title","Infographic")))}</div>'
        f'<div style="font-size:0.82rem;color:{t["muted"]};margin-top:0.18rem;">{html.escape(str(data.get("subtitle","")))}</div></div>'
        f'<div style="margin-bottom:0.75rem;">{concepts_html}</div>'
        f'<div style="font-size:0.69rem;font-weight:700;letter-spacing:0.07em;text-transform:uppercase;color:{t["muted"]};margin-bottom:0.4rem;">Process Flow</div>'
        f'{steps_html}'
        + (
            f'<div style="font-size:0.69rem;font-weight:700;letter-spacing:0.07em;text-transform:uppercase;color:{t["muted"]};margin:0.85rem 0 0.32rem 0;">Key Comparisons</div>'
            + comp_html
            if comp_html
            else ""
        )
        + "</div>"
    )
    if standalone:
        return (
            "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            f"<title>{html.escape(str(data.get('title','Infographic')))}</title>"
            f"<style>body{{background:{t['bg']};padding:24px;max-width:820px;margin:auto;}}</style>"
            f"</head><body>{body}</body></html>"
        )
    return body


def build_presentation_markdown(data: Dict[str, Any]) -> str:
    lines = [f"# {data.get('deck_title', 'Presentation')}", ""]
    for slide in data.get("slides", []):
        lines.append(f"## Slide {slide.get('slide_number', '')}: {slide.get('title', '')}")
        for b in slide.get("bullets", []):
            lines.append(f"- {b}")
        if slide.get("visual_idea"):
            lines.append(f"\n*Visual idea:* {slide['visual_idea']}")
        if slide.get("speaker_notes"):
            lines.append(f"\n*Speaker notes:* {slide['speaker_notes']}")
        lines.extend(["", "---", ""])
    return "\n".join(lines).strip()


def build_presentation_html(data: Dict[str, Any], theme: str = "dark") -> str:
    """Export a clean self-contained printable HTML slide deck matching theme."""
    t = get_theme_tokens(theme)
    slides_html = ""
    for s in data.get("slides", []):
        bullets = "".join(
            f"<li style='margin:0.45rem 0;'>{html.escape(str(b))}</li>"
            for b in s.get("bullets", [])
        )
        slides_html += (
            f"<section style='background:{t['card']};border:1px solid {t['border']};border-top:3px solid {t['accent']};"
            f"border-radius:12px;padding:2rem;margin:1.25rem auto;max-width:860px;page-break-after:always;color:{t['body']};box-shadow:{t['shadow']};'>"
            f"<div style='font-size:0.74rem;font-weight:700;color:{t['accent_text']};text-transform:uppercase;letter-spacing:.08em;'>"
            f"Slide {html.escape(str(s.get('slide_number','')))}</div>"
            f"<h2 style='margin:0.35rem 0 0.85rem 0;color:{t['heading']};'>{html.escape(str(s.get('title','')))}</h2>"
            f"<ul style='font-size:1.02rem;color:{t['body']};line-height:1.6;'>{bullets}</ul>"
            f"<div style='margin-top:1.1rem;font-size:0.85rem;color:{t['secondary_text']};background:{t['secondary_soft']};padding:0.65rem 0.9rem;border-radius:8px;border:1px solid {t['border']};'>"
            f"<strong>Visual cue:</strong> {html.escape(str(s.get('visual_idea','')))}</div>"
            f"<div style='margin-top:0.55rem;font-size:0.84rem;color:{t['body']};background:{t['panel']};padding:0.65rem 0.9rem;border-radius:8px;border:1px solid {t['border']};'>"
            f"<strong>Speaker notes:</strong> {html.escape(str(s.get('speaker_notes','')))}</div>"
            "</section>"
        )
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>{html.escape(str(data.get('deck_title','Presentation')))}</title>"
        f"<style>body{{background:{t['bg']};font-family:Inter,system-ui,sans-serif;padding:24px;margin:0;color:{t['body']};}}</style>"
        f"</head><body><h1 style='text-align:center;color:{t['heading']};'>{html.escape(str(data.get('deck_title','Presentation')))}</h1>"
        f"{slides_html}</body></html>"
    )
