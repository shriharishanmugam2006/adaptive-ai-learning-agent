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
    """Balanced left-right NotebookLM-inspired interactive mind map with color-coded branches,
    smooth SVG Bezier curves, click-to-expand/collapse, topic details, zoom, fit, and drag-to-pan."""
    import json as _json

    central = str(data.get("central_topic") or "Main Topic")
    branches = list(data.get("branches") or [])
    payload_json = _json.dumps(
        {"central_topic": central, "branches": branches}, ensure_ascii=False
    ).replace("</", "<\\/")

    is_dark = theme == "dark"
    canvas_bg = "#0F172A" if is_dark else "#FAF9FF"
    card_bg = "#1E293B" if is_dark else "#FFFFFF"
    sub_bg = "#273449" if is_dark else "#F8FAFC"
    border_col = "#334155" if is_dark else "#E2E8F0"
    text_main = "#F8FAFC" if is_dark else "#1E1B4B"
    text_muted = "#CBD5E1" if is_dark else "#475569"
    accent_hex = "#8B5CF6" if is_dark else "#6D28D9"
    dot_col = "#1E293B" if is_dark else "#E9E5F5"

    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif; }}
  body {{ margin: 0; background: {canvas_bg}; color: {text_main}; overflow: hidden; }}
  .shell {{ display: flex; flex-direction: column; height: 548px; border: 1px solid {border_col}; border-radius: 14px; overflow: hidden; background: {canvas_bg}; }}
  .topbar {{
    display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 6px;
    padding: 8px 14px; background: {card_bg}; border-bottom: 1px solid {border_col};
  }}
  .topbar-title {{ font-size: 13px; font-weight: 700; color: {text_main}; }}
  .controls {{ display: flex; gap: 6px; flex-wrap: wrap; }}
  .controls button {{
    background: {sub_bg}; color: {text_main}; border: 1px solid {border_col};
    border-radius: 8px; padding: 5px 10px; font-size: 12px; font-weight: 600; cursor: pointer;
    transition: all 0.15s ease;
  }}
  .controls button:hover {{ background: {accent_hex}; border-color: {accent_hex}; color: #FFFFFF; }}
  .viewport {{
    position: relative; flex: 1; overflow: hidden; cursor: grab;
    background-image: radial-gradient({dot_col} 1.4px, transparent 1.4px);
    background-size: 24px 24px;
  }}
  .viewport:active {{ cursor: grabbing; }}
  #scene {{
    position: absolute; left: 0; top: 0; transform-origin: 0 0;
    padding: 40px 48px; display: inline-flex; align-items: center; gap: 56px;
  }}
  #links {{
    position: absolute; left: 0; top: 0; width: 100%; height: 100%;
    pointer-events: none; overflow: visible; z-index: 0;
  }}
  .side-col {{ display: flex; flex-direction: column; gap: 18px; position: relative; z-index: 1; }}
  .branch-group {{ display: flex; align-items: center; gap: 38px; }}
  .side-left .branch-group {{ flex-direction: row-reverse; }}
  .root-node {{
    position: relative; z-index: 2;
    background: linear-gradient(135deg, #6D28D9 0%, #7C3AED 100%);
    color: #FFFFFF; padding: 18px 26px; border-radius: 16px;
    font-size: 18.5px; font-weight: 700; min-width: 210px; max-width: 260px;
    text-align: center; line-height: 1.3; cursor: pointer; flex-shrink: 0;
    box-shadow: 0 10px 26px rgba(109,40,217,0.32);
  }}
  .branch-node {{
    background: {card_bg}; color: {text_main}; border: 1.5px solid {border_col};
    border-radius: 12px; padding: 11px 16px; min-width: 195px; max-width: 250px;
    font-size: 14.5px; font-weight: 700; line-height: 1.35; cursor: pointer; flex-shrink: 0;
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    box-shadow: 0 4px 12px rgba(15,23,42,0.07); transition: transform 0.12s ease;
  }}
  .branch-node:hover {{ transform: translateY(-1px); }}
  .chev {{ font-size: 12px; font-weight: 800; flex-shrink: 0; }}
  .subs {{ display: flex; flex-direction: column; gap: 8px; }}
  .sub-node {{
    background: {sub_bg}; color: {text_main}; border: 1px solid {border_col};
    border-radius: 10px; padding: 8px 13px; font-size: 13px; font-weight: 500; line-height: 1.4;
    max-width: 290px; cursor: pointer; transition: border-color 0.15s ease;
  }}
  .details {{
    padding: 10px 14px; background: {card_bg}; border-top: 1px solid {border_col};
    min-height: 62px; max-height: 88px; overflow-y: auto; font-size: 13px; line-height: 1.45;
  }}
  .details strong {{ color: {accent_hex}; }}
  .details-muted {{ color: {text_muted}; }}
</style>
</head>
<body>
  <div class="shell">
    <div class="topbar">
      <div class="topbar-title">Interactive Mind Map &middot; Balanced Layout</div>
      <div class="controls">
        <button onclick="expandAll()">Expand All</button>
        <button onclick="collapseAll()">Collapse All</button>
        <button onclick="fitToScreen()">Fit</button>
        <button onclick="zoom(1.18)">&#65291;</button>
        <button onclick="zoom(0.84)">&#65293;</button>
        <button onclick="resetView()">Reset</button>
      </div>
    </div>
    <div class="viewport" id="viewport">
      <div id="scene">
        <svg id="links"></svg>
        <div class="side-col side-left" id="leftCol"></div>
        <div class="root-node" id="rootNode"></div>
        <div class="side-col side-right" id="rightCol"></div>
      </div>
    </div>
    <div class="details" id="details">
      <span class="details-muted">Click any branch to expand or collapse its subtopics, or select a node to view details.</span>
    </div>
  </div>
  <script>
    const DATA = {payload_json};
    const PALETTE = ['#7C3AED', '#2563EB', '#0D9488', '#D97706', '#DB2777', '#4F46E5'];
    const expanded = new Set();
    let scale = 1, tx = 0, ty = 0, dragging = false, sx = 0, sy = 0;

    const viewport = document.getElementById('viewport');
    const scene = document.getElementById('scene');
    const linksSvg = document.getElementById('links');
    const leftCol = document.getElementById('leftCol');
    const rightCol = document.getElementById('rightCol');
    const rootNode = document.getElementById('rootNode');
    const details = document.getElementById('details');

    function apply() {{
      scene.style.transform = `translate(${{tx}}px, ${{ty}}px) scale(${{scale}})`;
    }}
    function zoom(f) {{ scale = Math.min(2.2, Math.max(0.35, scale * f)); apply(); }}
    function resetView() {{ fitToScreen(); }}
    function fitToScreen() {{
      const vw = viewport.clientWidth || 800;
      const vh = viewport.clientHeight || 400;
      const sw = scene.scrollWidth || 1;
      const sh = scene.scrollHeight || 1;
      scale = Math.min(1.05, Math.max(0.38, Math.min((vw - 24) / sw, (vh - 24) / sh)));
      tx = (vw - sw * scale) / 2;
      ty = (vh - sh * scale) / 2;
      apply();
    }}
    function expandAll() {{ DATA.branches.forEach((_, i) => expanded.add(i)); render(); setTimeout(fitToScreen, 20); }}
    function collapseAll() {{ expanded.clear(); render(); setTimeout(fitToScreen, 20); }}
    function showDetail(title, body, color) {{
      details.innerHTML = '';
      const strong = document.createElement('strong');
      strong.style.color = color || '{accent_hex}';
      strong.textContent = title + ': ';
      const span = document.createElement('span');
      span.textContent = body || 'Explore the connected subtopics in this branch.';
      details.appendChild(strong);
      details.appendChild(span);
    }}

    function drawCurves() {{
      linksSvg.innerHTML = '';
      const sRect = scene.getBoundingClientRect();
      const inv = 1 / (scale || 1);
      const rRect = rootNode.getBoundingClientRect();
      const rxL = (rRect.left - sRect.left) * inv;
      const rxR = (rRect.right - sRect.left) * inv;
      const ry = (rRect.top + rRect.height / 2 - sRect.top) * inv;

      function addCurve(x1, y1, x2, y2, color, width) {{
        const dx = (x2 - x1) * 0.55;
        const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
        p.setAttribute('d', `M ${{x1}} ${{y1}} C ${{x1 + dx}} ${{y1}}, ${{x2 - dx}} ${{y2}}, ${{x2}} ${{y2}}`);
        p.setAttribute('fill', 'none');
        p.setAttribute('stroke', color);
        p.setAttribute('stroke-width', String(width));
        p.setAttribute('stroke-linecap', 'round');
        p.setAttribute('opacity', '0.82');
        linksSvg.appendChild(p);
      }}

      document.querySelectorAll('.branch-node').forEach(bn => {{
        const side = bn.dataset.side;
        const col = bn.dataset.color;
        const bRect = bn.getBoundingClientRect();
        const bx = side === 'left' ? (bRect.right - sRect.left) * inv : (bRect.left - sRect.left) * inv;
        const by = (bRect.top + bRect.height / 2 - sRect.top) * inv;
        addCurve(side === 'left' ? rxL : rxR, ry, bx, by, col, 2.4);

        const group = bn.closest('.branch-group');
        group.querySelectorAll('.sub-node').forEach(sn => {{
          const nRect = sn.getBoundingClientRect();
          const sx1 = side === 'left' ? (bRect.left - sRect.left) * inv : (bRect.right - sRect.left) * inv;
          const sx2 = side === 'left' ? (nRect.right - sRect.left) * inv : (nRect.left - sRect.left) * inv;
          const sy2 = (nRect.top + nRect.height / 2 - sRect.top) * inv;
          addCurve(sx1, by, sx2, sy2, col, 1.8);
        }});
      }});
    }}

    function buildBranch(br, idx, side) {{
      const color = PALETTE[idx % PALETTE.length];
      const group = document.createElement('div');
      group.className = 'branch-group';

      const node = document.createElement('div');
      node.className = 'branch-node';
      node.dataset.side = side;
      node.dataset.color = color;
      if (side === 'left') node.style.borderRight = `4px solid ${{color}}`;
      else node.style.borderLeft = `4px solid ${{color}}`;

      const label = document.createElement('span');
      label.textContent = br.title || 'Topic';
      const chev = document.createElement('span');
      chev.className = 'chev';
      chev.style.color = color;
      chev.textContent = expanded.has(idx) ? '▾' : (side === 'left' ? '◂' : '▸');
      node.appendChild(label);
      node.appendChild(chev);
      node.onclick = () => {{
        if (expanded.has(idx)) expanded.delete(idx); else expanded.add(idx);
        showDetail(br.title || 'Topic', br.summary || '', color);
        render();
      }};
      group.appendChild(node);

      if (expanded.has(idx) && Array.isArray(br.subtopics) && br.subtopics.length) {{
        const subs = document.createElement('div');
        subs.className = 'subs';
        br.subtopics.forEach(s => {{
          const sn = document.createElement('div');
          sn.className = 'sub-node';
          sn.style.borderColor = color + '66';
          sn.textContent = String(s);
          sn.onclick = (e) => {{
            e.stopPropagation();
            showDetail(br.title || 'Concept', String(s), color);
          }};
          subs.appendChild(sn);
        }});
        group.appendChild(subs);
      }}
      return group;
    }}

    function render() {{
      rootNode.textContent = DATA.central_topic;
      rootNode.onclick = () => showDetail(DATA.central_topic, 'Main topic extracted from your selected study document.', '{accent_hex}');
      leftCol.innerHTML = '';
      rightCol.innerHTML = '';
      const mid = Math.ceil(DATA.branches.length / 2);
      DATA.branches.forEach((br, idx) => {{
        if (idx < mid) rightCol.appendChild(buildBranch(br, idx, 'right'));
        else leftCol.appendChild(buildBranch(br, idx, 'left'));
      }});
      requestAnimationFrame(() => {{ drawCurves(); }});
    }}

    viewport.addEventListener('wheel', e => {{ e.preventDefault(); zoom(e.deltaY < 0 ? 1.12 : 0.89); }}, {{ passive: false }});
    viewport.addEventListener('mousedown', e => {{
      if (e.target.closest('.root-node, .branch-node, .sub-node')) return;
      dragging = true; sx = e.clientX - tx; sy = e.clientY - ty;
    }});
    window.addEventListener('mousemove', e => {{ if (!dragging) return; tx = e.clientX - sx; ty = e.clientY - sy; apply(); }});
    window.addEventListener('mouseup', () => dragging = false);
    window.addEventListener('resize', () => {{ drawCurves(); }});
    render();
    setTimeout(fitToScreen, 40);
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


PRESENTATION_TEMPLATES: Dict[str, Dict[str, str]] = {
    "Playful Education": {
        "bg": "#E0F7FA",
        "card": "#FFFBEB",
        "primary": "#0891B2",
        "accent": "#FB7185",
        "highlight": "#FEF08A",
        "soft": "#CCFBF1",
        "ink": "#0F172A",
        "muted": "#334155",
        "border": "#67E8F9",
        "desc": "Turquoise, pastel yellow, coral pink, cream cards & energetic shapes.",
    },
    "Modern Academic": {
        "bg": "#FAF9FF",
        "card": "#FFFFFF",
        "primary": "#6D28D9",
        "accent": "#A78BFA",
        "highlight": "#F3E8FF",
        "soft": "#F3E8FF",
        "ink": "#1E1B4B",
        "muted": "#475569",
        "border": "#E9E5F5",
        "desc": "Clean violet & lavender academic typography and structured cards.",
    },
    "Minimal Focus": {
        "bg": "#F8FAFC",
        "card": "#FFFFFF",
        "primary": "#334155",
        "accent": "#64748B",
        "highlight": "#E2E8F0",
        "soft": "#F1F5F9",
        "ink": "#0F172A",
        "muted": "#475569",
        "border": "#CBD5E1",
        "desc": "Calm, distraction-free slate layout for focused revision.",
    },
    "Visual Explorer": {
        "bg": "#F0F9FF",
        "card": "#FFFFFF",
        "primary": "#0F766E",
        "accent": "#0284C7",
        "highlight": "#BAE6FD",
        "soft": "#E0F2FE",
        "ink": "#0F172A",
        "muted": "#334155",
        "border": "#7DD3FC",
        "desc": "Diagram-forward teal & sky palette for conceptual learning.",
    },
}


def get_presentation_template(style_name: str = "") -> Dict[str, str]:
    """Return the selected presentation template palette (defaults to Modern Academic)."""
    key = (style_name or "").strip()
    if key in PRESENTATION_TEMPLATES:
        return dict(PRESENTATION_TEMPLATES[key])
    low = key.lower()
    for name, pal in PRESENTATION_TEMPLATES.items():
        if name.lower() in low or ("playful" in low and name == "Playful Education"):
            return dict(pal)
    return dict(PRESENTATION_TEMPLATES["Modern Academic"])


def build_presentation_html(data: Dict[str, Any], theme: str = "dark") -> str:
    """Export an interactive, self-contained HTML slide deck with templates, keyboard nav, fullscreen, sound toggle & print CSS."""
    import json as _json

    t = get_theme_tokens(theme)
    tpl = get_presentation_template(str(data.get("style") or ""))
    is_playful = str(data.get("style") or "").strip().lower().startswith("playful")
    bg_css = tpl["bg"] if (theme == "light" or is_playful) else t["bg"]
    card_css = tpl["card"] if (theme == "light" or is_playful) else t["card"]
    ink_css = tpl["ink"] if (theme == "light" or is_playful) else t["heading"]
    body_css = tpl["ink"] if (theme == "light" or is_playful) else t["body"]
    muted_css = tpl["muted"] if (theme == "light" or is_playful) else t["text_secondary"]
    soft_css = tpl["highlight"] if (theme == "light" or is_playful) else t["secondary_soft"]
    border_css = tpl["border"] if (theme == "light" or is_playful) else t["border"]
    pri_css = tpl["primary"]
    acc_css = tpl["accent"]
    deck_title = str(data.get("deck_title", "Lumina Learn Presentation"))
    slides = list(data.get("slides") or [])
    slides_json = _json.dumps(slides, ensure_ascii=False).replace("</", "<\\/")
    first_slide_html = ""
    if slides:
        s0 = slides[0]
        s0_bullets = "".join(f"<li>{html.escape(str(b))}</li>" for b in (s0.get("bullets") or []))
        first_slide_html = (
            f"<div class='meta'><span>Slide {html.escape(str(s0.get('slide_number', 1)))} of {len(slides)} · "
            f"{html.escape(str(s0.get('layout') or 'concepts').upper())}</span></div>"
            f"<h2>{html.escape(str(s0.get('title') or ''))}</h2><ul>{s0_bullets}</ul>"
        )
    deco_html = (
        f'<div aria-hidden="true" style="position:fixed;top:-40px;right:-40px;width:180px;height:180px;border-radius:50%;background:{acc_css};opacity:0.16;pointer-events:none;z-index:0;"></div>'
        f'<div aria-hidden="true" style="position:fixed;bottom:-50px;left:-40px;width:210px;height:210px;border-radius:42px;transform:rotate(18deg);background:{tpl["highlight"]};opacity:0.45;pointer-events:none;z-index:0;"></div>'
        if is_playful
        else ""
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(deck_title)}</title>
<style>
  :root {{
    --bg: {bg_css}; --card: {card_css}; --panel: {tpl['soft']};
    --border: {border_css}; --accent: {pri_css}; --accent-2: {acc_css}; --accent-text: {pri_css};
    --heading: {ink_css}; --body: {body_css}; --muted: {muted_css};
    --soft: {soft_css}; --shadow: {t['shadow']};
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; font-family:Inter,system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--body); }}
  .topbar {{ position:relative; z-index:2; display:flex; align-items:center; justify-content:space-between; gap:10px; padding:11px 18px; border-bottom:2px solid var(--border); background:var(--card); flex-wrap:wrap; }}
  .topbar h1 {{ margin:0; font-size:0.98rem; color:var(--heading); font-weight:800; }}
  .controls {{ display:flex; gap:7px; align-items:center; flex-wrap:wrap; }}
  button {{ cursor:pointer; border:1.5px solid var(--border); background:var(--card); color:var(--heading); border-radius:10px; padding:6px 12px; font-weight:700; font-size:0.82rem; }}
  button.primary {{ background:var(--accent); color:#fff; border-color:var(--accent); }}
  .progress {{ position:relative; z-index:2; height:5px; background:var(--border); width:100%; }}
  .progress-bar {{ height:100%; background:linear-gradient(90deg, var(--accent), var(--accent-2)); transition:width .22s ease; }}
  .stage {{ position:relative; z-index:1; max-width:900px; margin:22px auto; padding:0 16px; }}
  .slide {{ background:var(--card); border:2px solid var(--border); border-top:6px solid var(--accent); border-radius:{'20px' if is_playful else '14px'}; padding:1.9rem 2.1rem; box-shadow:var(--shadow); min-height:350px; }}
  .meta {{ font-size:0.74rem; font-weight:800; color:var(--accent-text); text-transform:uppercase; letter-spacing:.08em; display:flex; justify-content:space-between; gap:10px; }}
  .slide h2 {{ margin:0.45rem 0 0.85rem 0; color:var(--heading); font-size:1.55rem; font-weight:800; }}
  .slide ul {{ font-size:1.02rem; line-height:1.65; margin:0; padding-left:1.3rem; }}
  .slide li {{ margin:0.42rem 0; }}
  .box {{ margin-top:0.9rem; padding:0.7rem 0.95rem; border-radius:12px; border:1.5px solid var(--border); font-size:0.88rem; background:var(--soft); color:var(--body); }}
  .reveal {{ margin-top:0.8rem; }}
  .hidden {{ display:none; }}
  .thumbs {{ display:flex; gap:8px; overflow-x:auto; padding:12px 0; }}
  .thumb {{ min-width:112px; text-align:left; font-size:0.74rem; padding:8px; background:var(--card); border:1.5px solid var(--border); border-radius:10px; }}
  .thumb.active {{ border-color:var(--accent-2); background:var(--soft); }}
  @media (prefers-reduced-motion: reduce) {{ .progress-bar {{ transition:none; }} }}
  @media print {{
    .topbar, .progress, .thumbs, button {{ display:none !important; }}
    .stage {{ max-width:100%; margin:0; padding:0; }}
    .hidden {{ display:block !important; }}
  }}
</style>
</head>
<body>
  {deco_html}
  <div class="topbar">
    <h1>{html.escape(deck_title)}</h1>
    <div class="controls">
      <button onclick="go(idx-1)">← Prev</button>
      <span id="counter" style="font-size:0.82rem;color:var(--muted);font-weight:700;"></span>
      <button class="primary" onclick="go(idx+1)">Next →</button>
      <button onclick="toggleOverview()">Overview</button>
      <button id="sndBtn" onclick="toggleSound()">Sound: Off</button>
      <button onclick="toggleFS()">Fullscreen</button>
    </div>
  </div>
  <div class="progress"><div class="progress-bar" id="pbar"></div></div>
  <div class="stage">
    <div id="slideBox" class="slide">{first_slide_html}</div>
    <div id="thumbs" class="thumbs"></div>
  </div>
<script>
const slides = {slides_json};
let idx = 0;
let soundOn = false;
function esc(s) {{ return String(s||'').replace(/[&<>"]/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c])); }}
function chime() {{
  if (!soundOn) return;
  try {{
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const osc = ctx.createOscillator();
    const g = ctx.createGain();
    osc.frequency.value = 520;
    g.gain.value = 0.04;
    osc.connect(g); g.connect(ctx.destination);
    osc.start(); osc.stop(ctx.currentTime + 0.09);
  }} catch (_) {{}}
}}
function toggleSound() {{ soundOn = !soundOn; document.getElementById('sndBtn').textContent = 'Sound: ' + (soundOn ? 'On' : 'Off'); }}
function render() {{
  if (!slides.length) return;
  const s = slides[idx];
  document.getElementById('counter').textContent = (idx+1) + ' / ' + slides.length;
  document.getElementById('pbar').style.width = (((idx+1)/slides.length)*100) + '%';
  const bullets = (s.bullets||[]).map(b => '<li>'+esc(b)+'</li>').join('');
  const layout = esc(s.layout || 'concepts').toUpperCase();
  const ref = s.source_ref ? ' · Source: ' + esc(s.source_ref) : '';
  let extra = '';
  if (s.key_takeaway) extra += '<div class="box"><strong>Key Takeaway:</strong> ' + esc(s.key_takeaway) + '</div>';
  if (s.visual_idea) extra += '<div class="box"><strong>Visual Cue:</strong> ' + esc(s.visual_idea) + '</div>';
  if (s.concept_details) extra += '<div class="reveal"><button onclick="toggleEl(\\'det\\')">Toggle Concept Details</button><div id="det" class="box hidden">' + esc(s.concept_details) + '</div></div>';
  if (s.quiz_question) extra += '<div class="box"><strong>Knowledge Check:</strong> ' + esc(s.quiz_question) + '<div class="reveal"><button onclick="toggleEl(\\'ans\\')">Reveal Answer</button><div id="ans" class="hidden" style="margin-top:6px;">' + esc(s.quiz_answer||'') + '</div></div></div>';
  if (s.speaker_notes) extra += '<div class="box"><strong>Speaker Notes:</strong> ' + esc(s.speaker_notes) + '</div>';
  document.getElementById('slideBox').innerHTML =
    '<div class="meta"><span>Slide ' + (idx+1) + ' of ' + slides.length + ' · ' + layout + ref + '</span></div>' +
    '<h2>' + esc(s.title) + '</h2><ul>' + bullets + '</ul>' + extra;
  document.getElementById('thumbs').innerHTML = slides.map((x,i) =>
    '<button class="thumb '+(i===idx?'active':'')+'" onclick="go('+i+')"><strong>'+(i+1)+'.</strong> '+esc(x.title).slice(0,32)+'</button>'
  ).join('');
}}
function go(n) {{ if (!slides.length) return; idx = (n + slides.length) % slides.length; chime(); render(); }}
function toggleEl(id) {{ const el = document.getElementById(id); if (el) el.classList.toggle('hidden'); }}
function toggleOverview() {{ document.getElementById('thumbs').classList.toggle('hidden'); }}
function toggleFS() {{ if (!document.fullscreenElement) document.documentElement.requestFullscreen?.(); else document.exitFullscreen?.(); }}
document.addEventListener('keydown', e => {{
  if (e.key === 'ArrowRight' || e.key === ' ') {{ e.preventDefault(); go(idx+1); }}
  if (e.key === 'ArrowLeft') {{ e.preventDefault(); go(idx-1); }}
  if (e.key === 'Home') go(0);
  if (e.key === 'End') go(slides.length-1);
  if (e.key.toLowerCase() === 'f') toggleFS();
}});
render();
</script>
</body>
</html>"""


def build_presentation_pdf(data: Dict[str, Any]) -> bytes:
    """Export a presentation slide deck as a formatted Modern Academic landscape PDF."""
    import html as _html
    import io
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = io.BytesIO()
    deck_title = str(data.get("deck_title") or "Lumina Learn Presentation")
    pdf = SimpleDocTemplate(
        buf,
        pagesize=landscape(letter),
        leftMargin=0.7 * inch,
        rightMargin=0.7 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.55 * inch,
        title=deck_title,
    )
    styles = getSampleStyleSheet()
    tpl = get_presentation_template(str(data.get("style") or ""))
    purple = colors.HexColor(tpl["primary"])
    lavender = colors.HexColor(tpl["highlight"])
    ink = colors.HexColor(tpl["ink"])
    muted = colors.HexColor(tpl["muted"])

    s_title = ParagraphStyle("DeckTitle", parent=styles["Title"], textColor=ink, fontSize=28, leading=34, spaceAfter=12)
    s_sub = ParagraphStyle("DeckSub", parent=styles["Normal"], textColor=muted, fontSize=12, leading=16, spaceAfter=8)
    s_meta = ParagraphStyle("SlideMeta", parent=styles["Normal"], textColor=purple, fontSize=9, leading=12, spaceAfter=6)
    s_h = ParagraphStyle("SlideH", parent=styles["Heading1"], textColor=ink, fontSize=20, leading=25, spaceAfter=12)
    s_b = ParagraphStyle("SlideB", parent=styles["Normal"], textColor=ink, fontSize=12.5, leading=18, leftIndent=14, spaceAfter=6)
    s_box = ParagraphStyle("SlideBox", parent=styles["Normal"], textColor=ink, fontSize=10, leading=14)

    story: list[Any] = []
    # Title slide
    story.append(Spacer(1, 1.5 * inch))
    bar = Table([[""]], colWidths=[9.6 * inch], rowHeights=[0.1 * inch])
    bar.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), purple)]))
    story.append(bar)
    story.append(Spacer(1, 0.35 * inch))
    story.append(Paragraph(_html.escape(deck_title), s_title))
    subtitle = str(data.get("subtitle") or "Lumina Learn · Interactive Presentation Studio")
    story.append(Paragraph(_html.escape(subtitle), s_sub))
    meta_parts = [p for p in (data.get("audience"), data.get("style"), data.get("depth"), data.get("language")) if p]
    if meta_parts:
        story.append(Paragraph(_html.escape(" · ".join(str(p) for p in meta_parts)), s_sub))
    if data.get("source_files"):
        story.append(Paragraph("Sources: " + _html.escape(", ".join(str(x) for x in data["source_files"])), s_sub))

    slides = list(data.get("slides") or [])
    for i, s in enumerate(slides, start=1):
        story.append(PageBreak())
        layout = str(s.get("layout") or "concepts").upper()
        ref = f" · Source: {s['source_ref']}" if s.get("source_ref") else ""
        story.append(Paragraph(f"SLIDE {i} OF {len(slides)} · {_html.escape(layout + ref)}", s_meta))
        story.append(Paragraph(_html.escape(str(s.get("title") or "")), s_h))
        for b in s.get("bullets") or []:
            story.append(Paragraph(f"• {_html.escape(str(b))}", s_b))
        story.append(Spacer(1, 0.16 * inch))
        for label, val in (
            ("Key Takeaway", s.get("key_takeaway")),
            ("Visual Cue", s.get("visual_idea")),
            ("Knowledge Check", f"{s.get('quiz_question')} — Answer: {s.get('quiz_answer')}" if s.get("quiz_question") else ""),
            ("Speaker Notes", s.get("speaker_notes")),
        ):
            if val:
                tbl = Table(
                    [[Paragraph(f"<b>{label}:</b> {_html.escape(str(val))}", s_box)]],
                    colWidths=[9.6 * inch],
                )
                tbl.setStyle(
                    TableStyle([
                        ("BACKGROUND", (0, 0), (-1, -1), lavender),
                        ("LEFTPADDING", (0, 0), (-1, -1), 10),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                        ("TOPPADDING", (0, 0), (-1, -1), 7),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                    ])
                )
                story.append(tbl)
                story.append(Spacer(1, 0.08 * inch))

    pdf.build(story)
    return buf.getvalue()


def build_presentation_pptx(data: Dict[str, Any]) -> bytes:
    """Build an editable PowerPoint (.pptx) deck with native shapes matching the Playful Education reference.

    When style is Playful Education (or default PPTX export):
    - Cream / light-yellow base (#FFF7E6 + #FFE07A side panels)
    - Turquoise main panels (#67C6CF) with hard black offset shadows (#111111)
    - Coral-pink banners (#F8A5A2) with hard black offset shadows
    - Bold yellow headings (#FFE07D) with black offset shadow text layer
    - Concentric black rings + coral triangle (top-right) and black dot grid (bottom-left)
    - Adaptive layouts: Title, 1-column content, 2-column comparison/4+ bullets, process/timeline, summary
    100% native editable PowerPoint shapes (no reference image embedded).
    """
    import io
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    def _hex_rgb(hx: str) -> RGBColor:
        h = hx.lstrip("#")
        return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))

    # Every generated PPTX uses the Playful Education template consistently
    # (other templates remain preserved in PRESENTATION_TEMPLATES for HTML/PDF/UI).
    cream = _hex_rgb("#FFF7E6")
    sunny = _hex_rgb("#FFE07A")
    turquoise = _hex_rgb("#67C6CF")
    turquoise_lt = _hex_rgb("#8CD8DF")
    coral = _hex_rgb("#F8A5A2")
    black = _hex_rgb("#111111")
    yellow_txt = _hex_rgb("#FFE07D")
    white = _hex_rgb("#FFFFFF")
    bg_color = cream
    primary = turquoise
    accent = coral
    ink = black
    muted = _hex_rgb("#1F2937")
    card_fill = white
    footer_fill = sunny
    is_playful = True

    def _split_long_bullet(text: str, max_chars: int = 165) -> List[str]:
        """Break overly long paragraphs/bullets at sentence boundaries without losing info."""
        import re as _re

        clean = " ".join(str(text or "").split())
        if len(clean) <= max_chars:
            return [clean] if clean else []
        sentences = [s.strip() for s in _re.split(r"(?<=[.!?])\s+", clean) if s.strip()]
        if len(sentences) <= 1:
            # Soft word-wrap split for a single very long sentence
            words = clean.split()
            chunks: List[str] = []
            cur = ""
            for w in words:
                if cur and len(cur) + 1 + len(w) > max_chars:
                    chunks.append(cur)
                    cur = w
                else:
                    cur = f"{cur} {w}".strip()
            if cur:
                chunks.append(cur)
            return chunks
        out: List[str] = []
        cur = ""
        for sent in sentences:
            if cur and len(cur) + 1 + len(sent) > max_chars:
                out.append(cur)
                cur = sent
            else:
                cur = f"{cur} {sent}".strip()
        if cur:
            out.append(cur)
        return out

    def _expand_slides(raw_slides: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Automatically split crowded slides into balanced continuation slides."""
        expanded: List[Dict[str, Any]] = []
        for s in raw_slides:
            raw_bullets = [str(b).strip() for b in (s.get("bullets") or []) if str(b).strip()]
            layout_kind = str(s.get("layout") or "concepts").strip().lower()
            is_table = layout_kind == "table" or bool(s.get("table"))
            if is_table or len(raw_bullets) == 0:
                expanded.append(dict(s))
                continue

            # Split overly long bullets/paragraphs into clean points
            normalized: List[str] = []
            for b in raw_bullets:
                normalized.extend(_split_long_bullet(b, max_chars=165))

            max_per_slide = 4 if layout_kind in ("process", "timeline", "diagram") else (6 if layout_kind == "comparison" else 5)
            max_total_chars = 620
            groups: List[List[str]] = []
            cur_g: List[str] = []
            cur_len = 0
            for pt in normalized:
                if cur_g and (len(cur_g) >= max_per_slide or cur_len + len(pt) > max_total_chars):
                    groups.append(cur_g)
                    cur_g = [pt]
                    cur_len = len(pt)
                else:
                    cur_g.append(pt)
                    cur_len += len(pt)
            if cur_g:
                groups.append(cur_g)

            if len(groups) == 1:
                expanded.append({**s, "bullets": groups[0]})
            else:
                # Re-balance evenly across the required slide count
                k = len(groups)
                even_size = (len(normalized) + k - 1) // k
                base_title = str(s.get("title") or "Slide")
                for gi in range(k):
                    chunk = normalized[gi * even_size : (gi + 1) * even_size]
                    if not chunk:
                        continue
                    part = dict(s)
                    part["title"] = f"{base_title} (Part {gi + 1} of {k})"
                    part["bullets"] = chunk
                    if gi < k - 1:
                        part["quiz_question"] = ""
                        part["quiz_answer"] = ""
                    if gi > 0:
                        part["visual_idea"] = ""
                    expanded.append(part)

        for ni, sl in enumerate(expanded, start=1):
            sl["slide_number"] = ni
        return expanded

    def _add_rich_bullet(p, text: str, prefix: str, size_pt: float, color: RGBColor, bold_color: RGBColor) -> None:
        """Render a bullet with automatic bold keyword highlighting before ':' or ' — '."""
        p.space_after = Pt(10 if size_pt >= 15 else 7)
        p.line_spacing = 1.18
        r_pre = p.add_run()
        r_pre.text = prefix
        r_pre.font.size = Pt(size_pt)
        r_pre.font.bold = True
        r_pre.font.color.rgb = bold_color

        lead = ""
        rest = text
        for sep in (": ", " — ", " - "):
            pos = text.find(sep)
            if 2 <= pos <= 42:
                lead = text[: pos + len(sep)]
                rest = text[pos + len(sep) :]
                break
        if lead:
            r_lead = p.add_run()
            r_lead.text = lead
            r_lead.font.size = Pt(size_pt)
            r_lead.font.bold = True
            r_lead.font.color.rgb = black
        r_rest = p.add_run()
        r_rest.text = rest
        r_rest.font.size = Pt(size_pt)
        r_rest.font.color.rgb = color

    def _safe_font_size(items: List[str], base: float = 16.5, floor: float = 12.0) -> float:
        total_chars = sum(len(x) for x in items)
        n = len(items)
        if total_chars > 540 or n >= 6:
            return max(floor, base - 3.5)
        if total_chars > 400 or n == 5:
            return max(floor, base - 2.5)
        if total_chars > 280 or n == 4:
            return max(floor, base - 1.5)
        return base

    def _paint_bg(slide, color=None) -> None:
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = color or bg_color

    def _rect(slide, x, y, w, h, fill_rgb, line_rgb=None, line_pt=0, shape=MSO_SHAPE.RECTANGLE):
        sh = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
        sh.fill.solid()
        sh.fill.fore_color.rgb = fill_rgb
        if line_rgb is not None and line_pt > 0:
            sh.line.color.rgb = line_rgb
            sh.line.width = Pt(line_pt)
        else:
            sh.line.fill.background()
        return sh

    def _shadow_panel(slide, x, y, w, h, fill_rgb, dx=0.14, dy=0.14, shape=MSO_SHAPE.RECTANGLE):
        if is_playful:
            _rect(slide, x + dx, y + dy, w, h, black, shape=shape)
        return _rect(slide, x, y, w, h, fill_rgb, line_rgb=(black if is_playful else None), line_pt=(1.5 if is_playful else 0), shape=shape)

    def _shadow_heading(slide, x, y, w, h, text, size_pt=38, color=None, shadow_color=None, align=PP_ALIGN.LEFT):
        fg = color or (yellow_txt if is_playful else ink)
        if is_playful:
            sb = slide.shapes.add_textbox(Inches(x + 0.055), Inches(y + 0.055), Inches(w), Inches(h))
            stf = sb.text_frame
            stf.word_wrap = True
            sp = stf.paragraphs[0]
            sp.text = text
            sp.alignment = align
            sp.font.size = Pt(size_pt)
            sp.font.bold = True
            sp.font.color.rgb = shadow_color or black
        tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = text
        p.alignment = align
        p.font.size = Pt(size_pt)
        p.font.bold = True
        p.font.color.rgb = fg
        return tb

    def _add_concentric_rings(slide, cx, cy):
        for rad in (0.95, 0.74, 0.53, 0.34):
            ring = slide.shapes.add_shape(
                MSO_SHAPE.OVAL,
                Inches(cx - rad),
                Inches(cy - rad),
                Inches(rad * 2),
                Inches(rad * 2),
            )
            ring.fill.background()
            ring.line.color.rgb = black
            ring.line.width = Pt(2.0)

    def _add_playful_decor(slide, cover: bool = False):
        if not is_playful:
            _rect(slide, 0, 0, 13.333, 0.14, primary)
            return
        # Side yellow pattern strips
        _rect(slide, 0, 0, (1.7 if cover else 0.45), 7.5, sunny)
        _rect(slide, (11.633 if cover else 12.883), 0, (1.7 if cover else 0.45), 7.5, sunny)
        # Cream geometric bottom accent strip
        if cover:
            _rect(slide, 2.25, 6.45, 0.18, 1.05, coral)
            _rect(slide, 10.65, 6.45, 0.18, 1.05, coral)
            _add_concentric_rings(slide, 12.05, 0.9)
            _rect(slide, 11.45, 0.15, 1.3, 1.15, coral, line_rgb=black, line_pt=1.5, shape=MSO_SHAPE.ISOSCELES_TRIANGLE)
        else:
            _add_concentric_rings(slide, 12.55, 0.55)
            _rect(slide, 12.15, 0.12, 0.82, 0.72, coral, line_rgb=black, line_pt=1.2, shape=MSO_SHAPE.ISOSCELES_TRIANGLE)

    def _add_banner(slide, x, y, w, h, label, fill_rgb=None, size_pt=14, align=PP_ALIGN.CENTER):
        _shadow_panel(slide, x, y, w, h, fill_rgb or coral, dx=0.09, dy=0.09)
        tb = slide.shapes.add_textbox(Inches(x + 0.1), Inches(y + 0.04), Inches(w - 0.2), Inches(h - 0.08))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = label
        p.alignment = align
        p.font.size = Pt(size_pt)
        p.font.bold = True
        p.font.color.rgb = black if is_playful else white
        return tb

    # ================= TITLE SLIDE =================
    title_slide = prs.slides.add_slide(blank_layout)
    _paint_bg(title_slide, cream)
    _add_playful_decor(title_slide, cover=True)

    # Large tilted-feel turquoise center panel with bold black shadow
    _shadow_panel(title_slide, 1.35, 1.25, 10.65, 5.15, turquoise, dx=0.22, dy=0.22)
    # Soft inner accent circles/triangles
    if is_playful:
        ring = title_slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(7.1), Inches(2.2), Inches(1.45), Inches(1.45))
        ring.fill.background()
        ring.line.color.rgb = turquoise_lt
        ring.line.width = Pt(3)
        tri = title_slide.shapes.add_shape(MSO_SHAPE.ISOSCELES_TRIANGLE, Inches(2.65), Inches(4.5), Inches(1.35), Inches(1.2))
        tri.fill.background()
        tri.line.color.rgb = turquoise_lt
        tri.line.width = Pt(3)

    # Top-left coral banner: PLAYFUL EDUCATION
    _add_banner(
        title_slide,
        0.55,
        0.28,
        7.3,
        0.92,
        "PLAYFUL EDUCATION" if is_playful else str(data.get("style") or "PRESENTATION").upper(),
        fill_rgb=(coral if is_playful else primary),
        size_pt=28,
        align=PP_ALIGN.CENTER,
    )

    deck_title = str(data.get("deck_title", "Lumina Learn Presentation")).upper()
    _shadow_heading(
        title_slide,
        1.9,
        2.15,
        9.55,
        1.85,
        deck_title,
        size_pt=40 if len(deck_title) <= 32 else 30,
        color=(yellow_txt if is_playful else ink),
        align=PP_ALIGN.CENTER,
    )

    subtitle_txt = str(data.get("subtitle") or "HAVING FUN WHILE LEARNING").upper()
    sub_tb = title_slide.shapes.add_textbox(Inches(2.0), Inches(4.25), Inches(9.35), Inches(0.85))
    stf = sub_tb.text_frame
    stf.word_wrap = True
    sub_p = stf.paragraphs[0]
    sub_p.text = subtitle_txt
    sub_p.alignment = PP_ALIGN.CENTER
    sub_p.font.size = Pt(22)
    sub_p.font.bold = True
    sub_p.font.color.rgb = black if is_playful else primary

    # Bottom-right coral banner
    _add_banner(
        title_slide,
        7.8,
        5.82,
        4.6,
        0.72,
        "EDUCATION PRESENTATION",
        fill_rgb=(coral if is_playful else primary),
        size_pt=14,
        align=PP_ALIGN.CENTER,
    )

    # ================= CONTENT SLIDES (Auto-Split & Adaptive Layouts) =================
    slides = _expand_slides(list(data.get("slides", [])))
    total_slides = len(slides)
    for idx, s in enumerate(slides, start=1):
        slide = prs.slides.add_slide(blank_layout)
        _paint_bg(slide, cream)
        _add_playful_decor(slide, cover=False)

        layout_kind = str(s.get("layout") or "concepts").strip().lower()
        bullets = [str(b).strip() for b in (s.get("bullets") or []) if str(b).strip()]
        table_rows = s.get("table")
        if not table_rows and bullets and all("|" in b for b in bullets) and len(bullets) >= 2:
            table_rows = [[cell.strip() for cell in b.split("|")] for b in bullets]

        is_table = bool(table_rows)
        is_summary = (not is_table) and ((layout_kind in ("summary", "conclusion")) or (idx == total_slides and total_slides >= 3))
        is_process = (not is_table) and layout_kind in ("process", "timeline", "diagram") and 2 <= len(bullets) <= 5
        is_two_col = (not is_table) and ((layout_kind == "comparison") or (len(bullets) >= 4 and not is_process and not is_summary))

        # Determine footer content first so main card expands cleanly when footer is absent
        footer_parts: List[str] = []
        if s.get("key_takeaway"):
            footer_parts.append(f"KEY TAKEAWAY: {s['key_takeaway']}")
        if s.get("visual_idea"):
            footer_parts.append(f"VISUAL CUE: {s['visual_idea']}")
        if s.get("quiz_question"):
            qa = f"KNOWLEDGE CHECK: {s['quiz_question']}"
            if s.get("quiz_answer"):
                qa += f"  |  ANSWER: {s['quiz_answer']}"
            footer_parts.append(qa)
        card_h = 3.18 if footer_parts else 4.72

        # Top-left coral badge: SLIDE N · LAYOUT · SOURCE
        ref_txt = f"  ·  {s['source_ref']}" if s.get("source_ref") else ""
        badge_lbl = f"SLIDE {idx} OF {total_slides}  ·  {layout_kind.upper()}{ref_txt}"
        _add_banner(slide, 0.72, 0.34, min(8.2, max(3.9, len(badge_lbl) * 0.125 + 0.6)), 0.46, badge_lbl, fill_rgb=coral, size_pt=10.5)

        # Bold playful heading with subtle yellow highlight offset shadow
        slide_title = str(s.get("title") or "")
        _shadow_heading(
            slide,
            0.78,
            0.94,
            11.4,
            0.82,
            slide_title,
            size_pt=29 if len(slide_title) <= 44 else (24 if len(slide_title) <= 62 else 20),
            color=black,
            shadow_color=yellow_txt,
        )

        if is_table and table_rows:
            rows_n = min(7, len(table_rows))
            cols_n = max(1, min(5, max(len(r) for r in table_rows[:rows_n])))
            tbl_shape = slide.shapes.add_table(rows_n, cols_n, Inches(0.78), Inches(1.96), Inches(11.55), Inches(min(card_h, 0.68 * rows_n)))
            tbl = tbl_shape.table
            for ri in range(rows_n):
                row_data = table_rows[ri]
                for ci in range(cols_n):
                    cell = tbl.cell(ri, ci)
                    cell.text = str(row_data[ci]) if ci < len(row_data) else ""
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = turquoise if ri == 0 else (white if ri % 2 == 1 else cream)
                    for p in cell.text_frame.paragraphs:
                        p.font.size = Pt(13 if ri == 0 else 12)
                        p.font.bold = (ri == 0)
                        p.font.color.rgb = black
        elif is_process:
            n = len(bullets)
            gap = 0.26
            total_w = 11.55
            cw = (total_w - gap * (n - 1)) / n
            _rect(slide, 1.0, 1.96 + card_h * 0.42, total_w - 0.5, 0.12, black)
            palette_cycle = (turquoise, sunny, coral)
            fsize = _safe_font_size(bullets, base=14.5, floor=11.5)
            for bi, btxt in enumerate(bullets):
                cx = 0.78 + bi * (cw + gap)
                cfill = palette_cycle[bi % 3]
                _shadow_panel(slide, cx, 1.96, cw, card_h - 0.12, cfill, dx=0.1, dy=0.1, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
                ntb = slide.shapes.add_textbox(Inches(cx + 0.18), Inches(2.14), Inches(cw - 0.36), Inches(0.45))
                np = ntb.text_frame.paragraphs[0]
                np.text = f"STEP {bi + 1}"
                np.font.size = Pt(13.5)
                np.font.bold = True
                np.font.color.rgb = black
                btb = slide.shapes.add_textbox(Inches(cx + 0.18), Inches(2.65), Inches(cw - 0.36), Inches(card_h - 0.95))
                btf = btb.text_frame
                btf.word_wrap = True
                _add_rich_bullet(btf.paragraphs[0], btxt, "", fsize, black, black)
        elif is_two_col:
            mid = (len(bullets) + 1) // 2
            left_b, right_b = bullets[:mid], bullets[mid:]
            fsize = _safe_font_size(bullets, base=15.5, floor=12.0)
            for cx, col_fill, items in ((0.78, turquoise, left_b), (6.72, card_fill, right_b)):
                _shadow_panel(slide, cx, 1.96, 5.61, card_h, col_fill, dx=0.12, dy=0.12, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
                btb = slide.shapes.add_textbox(Inches(cx + 0.28), Inches(2.2), Inches(5.05), Inches(card_h - 0.45))
                btf = btb.text_frame
                btf.word_wrap = True
                for bi, btxt in enumerate(items):
                    bp = btf.paragraphs[0] if bi == 0 else btf.add_paragraph()
                    _add_rich_bullet(bp, btxt, "●  ", fsize, black if col_fill == turquoise else muted, black)
        elif is_summary:
            fsize = _safe_font_size(bullets, base=17.5, floor=13.0)
            _shadow_panel(slide, 0.95, 1.96, 11.2, card_h, turquoise, dx=0.15, dy=0.15, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
            btb = slide.shapes.add_textbox(Inches(1.38), Inches(2.24), Inches(10.35), Inches(card_h - 0.5))
            btf = btb.text_frame
            btf.word_wrap = True
            for bi, btxt in enumerate(bullets):
                bp = btf.paragraphs[0] if bi == 0 else btf.add_paragraph()
                _add_rich_bullet(bp, btxt, "★  ", fsize, black, black)
        else:
            fsize = _safe_font_size(bullets, base=17.0, floor=12.5)
            _shadow_panel(slide, 0.78, 1.96, 11.55, card_h, card_fill, dx=0.13, dy=0.13, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
            _rect(slide, 0.78, 1.96, 0.2, card_h, turquoise)
            btb = slide.shapes.add_textbox(Inches(1.24), Inches(2.22), Inches(10.72), Inches(card_h - 0.48))
            btf = btb.text_frame
            btf.word_wrap = True
            for bi, btxt in enumerate(bullets):
                bp = btf.paragraphs[0] if bi == 0 else btf.add_paragraph()
                _add_rich_bullet(bp, btxt, "●  ", fsize, muted, black)

        if footer_parts:
            cue = _shadow_panel(slide, 0.78, 5.42, 11.55, 1.38, footer_fill, dx=0.1, dy=0.1, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
            ctf = cue.text_frame
            ctf.word_wrap = True
            for fi, ftxt in enumerate(footer_parts[:3]):
                cp = ctf.paragraphs[0] if fi == 0 else ctf.add_paragraph()
                cp.text = ftxt
                cp.font.size = Pt(11.0 if len(ftxt) > 120 else 11.5)
                cp.font.bold = (fi == 0)
                cp.font.color.rgb = black
                cp.space_after = Pt(4)

        notes_parts: List[str] = []
        if s.get("speaker_notes"):
            notes_parts.append(str(s["speaker_notes"]))
        if s.get("concept_details"):
            notes_parts.append(f"Concept Details: {s['concept_details']}")
        if s.get("quiz_question"):
            notes_parts.append(f"Knowledge Check: {s['quiz_question']} — Answer: {s.get('quiz_answer', '')}")
        if notes_parts:
            slide.notes_slide.notes_text_frame.text = "\n\n".join(notes_parts)

    buf = io.BytesIO()
    prs.save(buf)
    buf.seek(0)
    return buf.getvalue()


def build_study_guide_docx(data: Dict[str, Any], source_name: str = "") -> bytes:
    """Export revision notes / study guide as an editable Soft Academic Word (.docx) file."""
    import io
    from docx import Document
    from docx.shared import Pt, RGBColor

    doc = Document()
    title = str(data.get("title") or "Revision Notes")
    h = doc.add_heading(title, level=0)
    for run in h.runs:
        run.font.color.rgb = RGBColor(0x6D, 0x28, 0xD9)

    if source_name:
        meta = doc.add_paragraph(f"Source: {source_name}")
        meta.runs[0].font.color.rgb = RGBColor(0x47, 0x55, 0x69)
        meta.runs[0].font.size = Pt(10)

    def _section(heading: str) -> None:
        sh = doc.add_heading(heading, level=1)
        for r in sh.runs:
            r.font.color.rgb = RGBColor(0x1E, 0x1B, 0x4B)

    if data.get("chapter_summary"):
        _section("Chapter Summary")
        doc.add_paragraph(str(data["chapter_summary"]))

    if data.get("definitions"):
        _section("Important Definitions")
        for item in data["definitions"]:
            p = doc.add_paragraph(style="List Bullet")
            r_term = p.add_run(f"{item.get('term', '')}: ")
            r_term.bold = True
            p.add_run(str(item.get("definition", "")))

    if data.get("key_points"):
        _section("Key Concepts & Points")
        for kp in data["key_points"]:
            doc.add_paragraph(str(kp), style="List Bullet")

    if data.get("important_questions"):
        _section("Important Exam Questions")
        for i, q in enumerate(data["important_questions"], start=1):
            doc.add_paragraph(f"{i}. {q}")

    if data.get("simple_explanation"):
        _section("Easy Explanation")
        doc.add_paragraph(str(data["simple_explanation"]))

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf.getvalue()


def build_study_guide_pdf(data: Dict[str, Any], source_name: str = "") -> bytes:
    """Export revision notes / study guide as a formatted Soft Academic PDF file."""
    import html as _html
    import io
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    buf = io.BytesIO()
    pdf = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=0.8 * inch,
        rightMargin=0.8 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
        title=str(data.get("title") or "Revision Notes"),
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "LuminaTitle",
        parent=styles["Title"],
        textColor=colors.HexColor("#6D28D9"),
        fontSize=20,
        spaceAfter=6,
    )
    sub_style = ParagraphStyle(
        "LuminaSub",
        parent=styles["Normal"],
        textColor=colors.HexColor("#475569"),
        fontSize=9.5,
        spaceAfter=14,
    )
    h_style = ParagraphStyle(
        "LuminaH",
        parent=styles["Heading2"],
        textColor=colors.HexColor("#1E1B4B"),
        fontSize=13,
        spaceBefore=12,
        spaceAfter=5,
    )
    body_style = ParagraphStyle(
        "LuminaBody",
        parent=styles["Normal"],
        textColor=colors.HexColor("#1E1B4B"),
        fontSize=10.5,
        leading=14.5,
        spaceAfter=5,
    )

    story = [Paragraph(_html.escape(str(data.get("title") or "Revision Notes")), title_style)]
    if source_name:
        story.append(Paragraph(f"Source: {_html.escape(source_name)}", sub_style))

    if data.get("chapter_summary"):
        story.append(Paragraph("Chapter Summary", h_style))
        story.append(Paragraph(_html.escape(str(data["chapter_summary"])), body_style))

    if data.get("definitions"):
        story.append(Paragraph("Important Definitions", h_style))
        for item in data["definitions"]:
            term = _html.escape(str(item.get("term", "")))
            defn = _html.escape(str(item.get("definition", "")))
            story.append(Paragraph(f"• <b>{term}:</b> {defn}", body_style))

    if data.get("key_points"):
        story.append(Paragraph("Key Concepts &amp; Points", h_style))
        for kp in data["key_points"]:
            story.append(Paragraph(f"• {_html.escape(str(kp))}", body_style))

    if data.get("important_questions"):
        story.append(Paragraph("Important Exam Questions", h_style))
        for i, q in enumerate(data["important_questions"], start=1):
            story.append(Paragraph(f"{i}. {_html.escape(str(q))}", body_style))

    if data.get("simple_explanation"):
        story.append(Paragraph("Easy Explanation", h_style))
        story.append(Paragraph(_html.escape(str(data["simple_explanation"])), body_style))

    story.append(Spacer(1, 0.2 * inch))

    def _add_page_number(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8.5)
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.drawRightString(letter[0] - 0.8 * inch, 0.45 * inch, f"Lumina Learn · Page {doc.page}")
        canvas.restoreState()

    pdf.build(story, onFirstPage=_add_page_number, onLaterPages=_add_page_number)
    buf.seek(0)
    return buf.getvalue()
