"""Centralized Commercial SaaS Theme System (Dark & Light) and reusable UI helpers."""

from __future__ import annotations

import html
from typing import Any, Dict

import streamlit as st

# Exact requested commercial Dark & Light palettes
THEMES: Dict[str, Dict[str, str]] = {
    "dark": {
        "name": "dark",
        "bg": "#0F172A",
        "sidebar": "#111827",
        "panel": "#1E293B",
        "card": "#1E293B",
        "card_hover": "#273449",
        "input_bg": "#273449",
        "accent": "#A78BFA",
        "accent_hover": "#C4B5FD",
        "accent_soft": "rgba(167, 139, 250, 0.16)",
        "accent_text": "#C4B5FD",
        "secondary": "#8B5CF6",
        "secondary_soft": "rgba(139, 92, 246, 0.18)",
        "secondary_text": "#DDD6FE",
        "teal": "#5EEAD4",
        "orange": "#FDBA74",
        "heading": "#F8FAFC",
        "body": "#F8FAFC",
        "text_secondary": "#CBD5E1",
        "muted": "#94A3B8",
        "border": "#334155",
        "border_strong": "#475569",
        "btn_primary": "#6D28D9",
        "btn_primary_hover": "#7C3AED",
        "btn_text": "#FFFFFF",
        "shadow": "0 4px 20px rgba(0, 0, 0, 0.30)",
        "shadow_sm": "0 2px 8px rgba(0, 0, 0, 0.24)",
        "success": "#34D399",
        "success_soft": "rgba(52, 211, 153, 0.15)",
        "success_text": "#6EE7B7",
        "warning": "#FBBF24",
        "warning_soft": "rgba(251, 191, 36, 0.15)",
        "warning_text": "#FCD34D",
        "danger": "#F87171",
        "danger_soft": "rgba(248, 113, 113, 0.15)",
        "danger_text": "#FCA5A5",
        "info_bg": "rgba(167, 139, 250, 0.14)",
        "info_border": "rgba(167, 139, 250, 0.38)",
        "info_text": "#F8FAFC",
        "chart_grid": "#334155",
        "chart_domain": "#475569",
        "chart_fill_top": "rgba(167, 139, 250, 0.26)",
        "chart_fill_bot": "rgba(139, 92, 246, 0.02)",
        "tab_bg": "#111827",
        "popover_bg": "#1E293B",
        "user_bubble": "rgba(167, 139, 250, 0.14)",
        "assistant_bubble": "#1E293B",
        "code_bg": "#0F172A",
        "radio_ring": "#94A3B8",
        "radio_bg": "#1E293B",
    },
    "light": {
        "name": "light",
        "bg": "#FAF9FF",
        "sidebar": "#FFFFFF",
        "panel": "#F3E8FF",
        "card": "#FFFFFF",
        "card_hover": "#F5F3FF",
        "input_bg": "#FFFFFF",
        "accent": "#6D28D9",
        "accent_hover": "#5B21B6",
        "accent_soft": "#EDE9FE",
        "accent_text": "#6D28D9",
        "secondary": "#8B5CF6",
        "secondary_soft": "rgba(139, 92, 246, 0.10)",
        "secondary_text": "#6D28D9",
        "teal": "#10B981",
        "orange": "#F59E0B",
        "heading": "#1E1B4B",
        "body": "#1E1B4B",
        "text_secondary": "#475569",
        "muted": "#475569",
        "border": "#E9E5F5",
        "border_strong": "#D8D0EE",
        "btn_primary": "#6D28D9",
        "btn_primary_hover": "#5B21B6",
        "btn_text": "#FFFFFF",
        "shadow": "0 4px 20px rgba(109, 40, 217, 0.06)",
        "shadow_sm": "0 2px 10px rgba(109, 40, 217, 0.04)",
        "success": "#047857",
        "success_soft": "rgba(16, 185, 129, 0.12)",
        "success_text": "#065F46",
        "warning": "#B45309",
        "warning_soft": "rgba(245, 158, 11, 0.14)",
        "warning_text": "#92400E",
        "danger": "#B91C1C",
        "danger_soft": "rgba(239, 68, 68, 0.10)",
        "danger_text": "#991B1B",
        "info_bg": "#F3E8FF",
        "info_border": "#DDD6FE",
        "info_text": "#1E1B4B",
        "chart_grid": "#E9E5F5",
        "chart_domain": "#CBD5E1",
        "chart_fill_top": "rgba(109, 40, 217, 0.18)",
        "chart_fill_bot": "rgba(139, 92, 246, 0.02)",
        "tab_bg": "#EDE9FE",
        "popover_bg": "#FFFFFF",
        "user_bubble": "#F3E8FF",
        "assistant_bubble": "#FFFFFF",
        "code_bg": "#F5F3FF",
        "radio_ring": "#6D28D9",
        "radio_bg": "#FFFFFF",
    },
}

# Individual distinctive accents for the 6 Learning Studio tools
STUDIO_TOOL_ACCENTS: Dict[str, Dict[str, str]] = {
    "flashcards": {"light": "#4263EB", "dark": "#7898FF"},     # Blue
    "study_guide": {"light": "#8067D8", "dark": "#A78BFA"},    # Purple
    "infographic": {"light": "#E9A34A", "dark": "#FDBA74"},    # Orange
    "mindmap": {"light": "#239B91", "dark": "#5EEAD4"},        # Teal
    "quiz": {"light": "#4F46E5", "dark": "#818CF8"},           # Indigo
    "presentation": {"light": "#DB2777", "dark": "#F472B6"},   # Pink
}


def get_tool_accent(tool_key: str, theme: str | None = None) -> tuple[str, str]:
    """Return ``(accent_hex, soft_bg_rgba)`` for a specific Learning Studio tool."""
    mode = "light" if (theme or get_active_theme()).strip().lower() == "light" else "dark"
    pair = STUDIO_TOOL_ACCENTS.get(tool_key, {"light": "#4263EB", "dark": "#7898FF"})
    color = pair[mode]
    return color, _rgba(color, 0.11 if mode == "light" else 0.15)

_SVG_PATHS: Dict[str, str] = {
    "dashboard": '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/>',
    "chat": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "upload": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>',
    "studio": '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>',
    "flashcards": '<rect x="3" y="5" width="18" height="14" rx="2"/><line x1="3" y1="10" x2="21" y2="10"/>',
    "mindmap": '<circle cx="12" cy="12" r="2.5"/><circle cx="4.5" cy="6.5" r="2"/><circle cx="19.5" cy="6.5" r="2"/><circle cx="4.5" cy="17.5" r="2"/><circle cx="19.5" cy="17.5" r="2"/><line x1="10" y1="10.5" x2="6.2" y2="7.7"/><line x1="14" y1="10.5" x2="17.8" y2="7.7"/><line x1="10" y1="13.5" x2="6.2" y2="16.3"/><line x1="14" y1="13.5" x2="17.8" y2="16.3"/>',
    "guide": '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>',
    "quiz": '<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
    "infographic": '<line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/>',
    "presentation": '<rect x="2" y="3" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/>',
    "history": '<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15 15"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
    "doc": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
    "moon": '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
}


THEME_PRESETS: Dict[str, Dict[str, str]] = {
    "modern_academic": {
        "name": "Modern Academic",
        "description": "Default lavender & deep purple",
        "dark_primary": "#A78BFA",
        "dark_secondary": "#8B5CF6",
        "dark_button": "#7C3AED",
        "light_primary": "#8B5CF6",
        "light_secondary": "#6D28D9",
        "light_button": "#8B5CF6",
    },
    "soft_academic": {
        "name": "Soft Academic",
        "description": "Default blue, purple & teal",
        "dark_primary": "#7898FF",
        "dark_secondary": "#A78BFA",
        "dark_button": "#4263EB",
        "light_primary": "#4263EB",
        "light_secondary": "#8067D8",
        "light_button": "#4263EB",
    },
    "ocean_blue": {
        "name": "Ocean Blue",
        "description": "Professional blue",
        "dark_primary": "#7898FF",
        "dark_secondary": "#8B7CF6",
        "dark_button": "#5277C3",
        "light_primary": "#315EBA",
        "light_secondary": "#8174CF",
        "light_button": "#315EBA",
    },
    "royal_purple": {
        "name": "Royal Purple",
        "description": "Elegant purple",
        "dark_primary": "#A78BFA",
        "dark_secondary": "#C084FC",
        "dark_button": "#7C3AED",
        "light_primary": "#6D28D9",
        "light_secondary": "#9333EA",
        "light_button": "#6D28D9",
    },
    "emerald_green": {
        "name": "Emerald Green",
        "description": "Modern green",
        "dark_primary": "#34D399",
        "dark_secondary": "#2DD4BF",
        "dark_button": "#059669",
        "light_primary": "#047857",
        "light_secondary": "#0D9488",
        "light_button": "#047857",
    },
    "sunset_orange": {
        "name": "Sunset Orange",
        "description": "Warm orange",
        "dark_primary": "#FB923C",
        "dark_secondary": "#FBBF24",
        "dark_button": "#EA580C",
        "light_primary": "#C2410C",
        "light_secondary": "#D97706",
        "light_button": "#C2410C",
    },
    "rose_pink": {
        "name": "Rose Pink",
        "description": "Soft pink",
        "dark_primary": "#FB7185",
        "dark_secondary": "#F472B6",
        "dark_button": "#E11D48",
        "light_primary": "#BE123C",
        "light_secondary": "#DB2777",
        "light_button": "#BE123C",
    },
    "midnight": {
        "name": "Midnight",
        "description": "Deep navy",
        "dark_primary": "#60A5FA",
        "dark_secondary": "#818CF8",
        "dark_button": "#1D4ED8",
        "light_primary": "#1E3A8A",
        "light_secondary": "#4338CA",
        "light_button": "#1E3A8A",
    },
    "teal": {
        "name": "Teal",
        "description": "Modern turquoise",
        "dark_primary": "#2DD4BF",
        "dark_secondary": "#38BDF8",
        "dark_button": "#0D9488",
        "light_primary": "#0F766E",
        "light_secondary": "#0284C7",
        "light_button": "#0F766E",
    },
    "monochrome": {
        "name": "Monochrome",
        "description": "Minimal black & white",
        "dark_primary": "#E2E8F0",
        "dark_secondary": "#94A3B8",
        "dark_button": "#475569",
        "light_primary": "#1E293B",
        "light_secondary": "#475569",
        "light_button": "#0F172A",
    },
}


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    s = (hex_color or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return (82, 119, 195)
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return (82, 119, 195)


def _rgba(hex_color: str, alpha: float) -> str:
    r, g, b = _hex_to_rgb(hex_color)
    return f"rgba({r}, {g}, {b}, {alpha:.2f})"


def _adjust_hex(hex_color: str, factor: float) -> str:
    r, g, b = _hex_to_rgb(hex_color)
    r = max(0, min(255, int(r * factor)))
    g = max(0, min(255, int(g * factor)))
    b = max(0, min(255, int(b * factor)))
    return f"#{r:02X}{g:02X}{b:02X}"


def _contrast_ink(hex_color: str) -> str:
    """Return #FFFFFF or #0B1120 for guaranteed readable button text contrast."""
    r, g, b = _hex_to_rgb(hex_color)
    luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
    return "#0B1120" if luminance > 0.62 else "#FFFFFF"


def get_active_theme() -> str:
    """Return current session UI theme ('dark' or 'light')."""
    val = str(st.session_state.get("ui_theme", "dark")).strip().lower()
    return "light" if val == "light" else "dark"


def get_active_theme_config() -> Dict[str, Any]:
    """Return current session theme configuration (mode, preset, custom colors)."""
    raw = st.session_state.get("ui_theme_config")
    mode = get_active_theme()
    if isinstance(raw, dict):
        preset = str(raw.get("preset") or "ocean_blue").lower()
        if preset not in THEME_PRESETS:
            preset = "ocean_blue"
        custom = raw.get("custom") if isinstance(raw.get("custom"), dict) else {}
        return {"mode": mode, "preset": preset, "custom": dict(custom)}
    return {"mode": mode, "preset": "ocean_blue", "custom": {}}


def get_theme_tokens(theme: str | None = None) -> Dict[str, str]:
    """Return exact color/shadow design tokens overlaid with active preset/custom colors."""
    key = "light" if (theme or get_active_theme()).strip().lower() == "light" else "dark"
    tokens = dict(THEMES[key])

    cfg = get_active_theme_config()
    preset = THEME_PRESETS.get(cfg["preset"], THEME_PRESETS["ocean_blue"])
    custom = cfg.get("custom") or {}

    primary = custom.get("primary") or preset[f"{key}_primary"]
    secondary = custom.get("secondary") or preset[f"{key}_secondary"]
    button = custom.get("button") or preset[f"{key}_button"]
    highlight = custom.get("highlight") or primary

    tokens["accent"] = primary
    tokens["accent_hover"] = _adjust_hex(primary, 1.12 if key == "dark" else 0.88)
    tokens["accent_soft"] = _rgba(highlight, 0.16 if key == "dark" else 0.10)
    tokens["accent_text"] = primary
    tokens["secondary"] = secondary
    tokens["secondary_soft"] = _rgba(secondary, 0.16 if key == "dark" else 0.11)
    tokens["secondary_text"] = secondary
    tokens["btn_primary"] = button
    tokens["btn_primary_hover"] = _adjust_hex(button, 1.14 if key == "dark" else 0.87)
    tokens["btn_text"] = _contrast_ink(button)
    tokens["chart_fill_top"] = _rgba(primary, 0.28 if key == "dark" else 0.20)
    tokens["chart_fill_bot"] = _rgba(secondary, 0.02)
    tokens["info_bg"] = _rgba(primary, 0.12 if key == "dark" else 0.08)
    tokens["info_border"] = _rgba(primary, 0.36 if key == "dark" else 0.28)
    tokens["user_bubble"] = _rgba(primary, 0.11 if key == "dark" else 0.07)
    return tokens


def svg_icon(name: str, size: int = 16, color: str = "currentColor") -> str:
    """Return a crisp minimal inline SVG icon."""
    body = _SVG_PATHS.get(name, _SVG_PATHS["doc"])
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.9" '
        f'stroke-linecap="round" stroke-linejoin="round" style="flex-shrink:0;vertical-align:middle;">'
        f'{body}</svg>'
    )


@st.cache_data(max_entries=16, show_spinner=False)
def _build_css_cached(
    theme: str,
    accent: str,
    secondary: str,
    btn_primary: str,
    accent_soft: str,
) -> str:
    t = get_theme_tokens(theme)
    return _build_css_impl(t)


def build_css(theme: str = "dark") -> str:
    """Generate (cached) centralized SaaS CSS stylesheet for Dark or Light mode."""
    t = get_theme_tokens(theme)
    return _build_css_cached(t["name"], t["accent"], t["secondary"], t["btn_primary"], t["accent_soft"])


def _build_css_impl(t: Dict[str, str]) -> str:
    return f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Poppins:wght@500;600;700;800&display=swap');

:root {{
    /* Requested canonical CSS variables */
    --bg-primary: {t['bg']};
    --bg-secondary: {t['sidebar']};
    --bg-panel: {t['panel']};
    --bg-card: {t['card']};
    --text-primary: {t['body']};
    --text-secondary: {t['text_secondary']};
    --text-muted: {t['muted']};
    --border-color: {t['border']};
    --accent-color: {t['accent']};
    --button-text: {t['btn_text']};

    /* Component aliases */
    --bg: {t['bg']};
    --sidebar: {t['sidebar']};
    --panel: {t['panel']};
    --card: {t['card']};
    --card-hover: {t['card_hover']};
    --input-bg: {t['input_bg']};
    --accent: {t['accent']};
    --accent-hover: {t['accent_hover']};
    --accent-soft: {t['accent_soft']};
    --accent-text: {t['accent_text']};
    --secondary: {t['secondary']};
    --secondary-soft: {t['secondary_soft']};
    --secondary-text: {t['secondary_text']};
    --heading: {t['heading']};
    --body: {t['body']};
    --muted: {t['muted']};
    --border: {t['border']};
    --border-strong: {t['border_strong']};
    --btn-primary: {t['btn_primary']};
    --btn-primary-hover: {t['btn_primary_hover']};
    --shadow: {t['shadow']};
    --shadow-sm: {t['shadow_sm']};
    --success: {t['success']};
    --success-soft: {t['success_soft']};
    --success-text: {t['success_text']};
    --warning: {t['warning']};
    --warning-soft: {t['warning_soft']};
    --warning-text: {t['warning_text']};
    --danger: {t['danger']};
    --danger-soft: {t['danger_soft']};
    --danger-text: {t['danger_text']};
    --info-bg: {t['info_bg']};
    --info-border: {t['info_border']};
    --info-text: {t['info_text']};
    --code-bg: {t['code_bg']};
}}

html, body, [class*="css"] {{
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    color: var(--text-primary);
    color-scheme: {t['name']};
}}

/* Global app canvas */
.stApp, [data-testid="stAppViewContainer"], [data-testid="stHeader"] {{
    background-color: var(--bg-primary) !important;
    color: var(--text-primary) !important;
}}

.stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5, .stApp h6 {{
    font-family: 'Poppins', 'Inter', sans-serif !important;
    color: var(--heading) !important;
    letter-spacing: -0.02em;
}}

@media (prefers-reduced-motion: reduce) {{
    *, *::before, *::after {{
        animation-duration: 0.01ms !important;
        transition-duration: 0.01ms !important;
    }}
}}

/* Hide Streamlit chrome clutter */
#MainMenu {{ visibility: hidden; }}
footer {{ visibility: hidden; }}
[data-testid="stHeaderActionElements"],
[data-testid="stAppDeployButton"],
.stAppDeployButton {{
    display: none !important;
}}

/* Explicit markdown text contrast (prevents dark base theme bleed in Light Mode) */
[data-testid="stMarkdownContainer"],
[data-testid="stMarkdownContainer"] p,
[data-testid="stMarkdownContainer"] li,
[data-testid="stMarkdownContainer"] span,
[data-testid="stChatMessage"],
[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] p,
[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] li,
[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] span {{
    color: var(--text-primary) !important;
}}

[data-testid="stMarkdownContainer"] strong,
[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] strong {{
    color: var(--heading) !important;
}}

[data-testid="stMarkdownContainer"] code {{
    background-color: var(--code-bg) !important;
    color: var(--accent-text) !important;
    border: 1px solid var(--border-color) !important;
    border-radius: 5px;
    padding: 0.08rem 0.34rem;
    font-size: 0.84em;
}}

[data-testid="stCaptionContainer"],
[data-testid="stCaptionContainer"] p,
[data-testid="stCaptionContainer"] span,
.stCaption,
small {{
    color: var(--text-muted) !important;
}}

[data-testid="stWidgetLabel"],
[data-testid="stWidgetLabel"] p,
[data-testid="stWidgetLabel"] label,
[data-testid="stWidgetLabel"] span {{
    color: var(--heading) !important;
    font-weight: 500 !important;
    font-size: 0.84rem !important;
}}

/* Layout spacing — spacious center workspace */
.block-container {{
    padding-top: 2.85rem !important;
    padding-bottom: 1.8rem !important;
    padding-left: 1.35rem !important;
    padding-right: 1.35rem !important;
    max-width: 1520px !important;
}}

/* Top bar */
.saas-topbar-title {{
    font-size: 0.82rem;
    font-weight: 600;
    color: var(--text-muted);
    letter-spacing: 0.01em;
    padding-top: 0.42rem;
}}

/* Sidebar surface — compact 215px Scholar AI layout */
section[data-testid="stSidebar"] {{
    background-color: var(--bg-secondary) !important;
    border-right: 1px solid var(--border-color) !important;
    min-width: 215px !important;
    max-width: 225px !important;
}}

section[data-testid="stSidebar"] [data-testid="stSidebarContent"] {{
    padding: 0.85rem 0.72rem 0.9rem 0.72rem !important;
}}

section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {{
    gap: 0.34rem !important;
}}

section[data-testid="stSidebar"] hr {{
    margin: 0.5rem 0 !important;
    border-color: var(--border-color) !important;
    opacity: 1 !important;
}}

/* Collapse / expand sidebar chevron — crisp in BOTH modes */
[data-testid="stSidebarCollapseButton"] button,
[data-testid="stExpandSidebarButton"] button,
[data-testid="collapsedControl"] button {{
    background-color: var(--bg-card) !important;
    border: 1px solid var(--border-color) !important;
    border-radius: 8px !important;
    color: var(--heading) !important;
    opacity: 1 !important;
}}

[data-testid="stSidebarCollapseButton"] svg,
[data-testid="stExpandSidebarButton"] svg,
[data-testid="collapsedControl"] svg,
[data-testid="stSidebarCollapseButton"] button span,
[data-testid="stExpandSidebarButton"] button span {{
    fill: var(--heading) !important;
    stroke: var(--heading) !important;
    color: var(--heading) !important;
    opacity: 1 !important;
}}

/* ALL secondary buttons across sidebar & main (eliminates Light Mode dark bleed!) */
button[data-testid="stBaseButton-secondary"],
button[kind="secondary"],
.stButton > button:not([kind="primary"]),
.stDownloadButton > button {{
    background-color: var(--bg-card) !important;
    color: var(--heading) !important;
    border: 1px solid var(--border-strong) !important;
    border-radius: 10px !important;
    font-weight: 500 !important;
    font-size: 0.83rem !important;
    padding: 0.4rem 0.82rem !important;
    min-height: 2.18rem !important;
    box-shadow: var(--shadow-sm) !important;
    transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease !important;
}}

button[data-testid="stBaseButton-secondary"] p,
button[data-testid="stBaseButton-secondary"] span,
button[data-testid="stBaseButton-secondary"] div,
button[kind="secondary"] p,
button[kind="secondary"] span,
.stDownloadButton > button p,
.stDownloadButton > button span {{
    color: var(--heading) !important;
}}

button[data-testid="stBaseButton-secondary"]:hover,
button[kind="secondary"]:hover,
.stDownloadButton > button:hover {{
    background-color: var(--card-hover) !important;
    border-color: var(--accent-color) !important;
    color: var(--heading) !important;
}}

/* Sidebar navigation items stay clean & flat */
section[data-testid="stSidebar"] .stButton > button:not([kind="primary"]) {{
    background-color: transparent !important;
    border-color: transparent !important;
    box-shadow: none !important;
    color: var(--text-secondary) !important;
    justify-content: flex-start !important;
    padding: 0.5rem 0.78rem !important;
    min-height: 44px !important;
    border-radius: 10px !important;
    font-size: 0.86rem !important;
}}

section[data-testid="stSidebar"] .stButton > button:not([kind="primary"]) p,
section[data-testid="stSidebar"] .stButton > button:not([kind="primary"]) span {{
    color: var(--text-secondary) !important;
}}

section[data-testid="stSidebar"] .stButton > button:not([kind="primary"]):hover {{
    background-color: var(--accent-soft) !important;
    color: var(--accent-text) !important;
    border-color: transparent !important;
}}

section[data-testid="stSidebar"] .stButton > button:not([kind="primary"]):hover p,
section[data-testid="stSidebar"] .stButton > button:not([kind="primary"]):hover span {{
    color: var(--accent-text) !important;
}}

/* Sidebar horizontal-row action buttons (Preview / Remove) get visible card fill */
section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] .stButton > button:not([kind="primary"]),
section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] button[data-testid="stBaseButton-secondary"] {{
    background-color: var(--bg-card) !important;
    border: 1px solid var(--border-strong) !important;
    color: var(--heading) !important;
    justify-content: center !important;
    box-shadow: var(--shadow-sm) !important;
    font-size: 0.78rem !important;
    padding: 0.3rem 0.5rem !important;
    min-height: 2.0rem !important;
}}

section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] .stButton > button:not([kind="primary"]) p,
section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] .stButton > button:not([kind="primary"]) span {{
    color: var(--heading) !important;
}}

/* Primary buttons — ALWAYS crisp #FFFFFF on #5277C3 (Dark) / #315EBA (Light) */
button[data-testid="stBaseButton-primary"],
button[kind="primary"],
.stFormSubmitButton > button {{
    background-color: var(--btn-primary) !important;
    border: 1px solid var(--btn-primary) !important;
    color: var(--button-text) !important;
    border-radius: 10px !important;
    font-weight: 600 !important;
    font-size: 0.84rem !important;
    padding: 0.46rem 0.92rem !important;
    min-height: 2.25rem !important;
    box-shadow: 0 2px 8px rgba(109, 40, 217, 0.16) !important;
    transition: background-color 140ms ease, border-color 140ms ease !important;
}}

button[data-testid="stBaseButton-primary"] p,
button[data-testid="stBaseButton-primary"] span,
button[kind="primary"] p,
button[kind="primary"] span,
.stFormSubmitButton > button p,
.stFormSubmitButton > button span {{
    color: var(--button-text) !important;
}}

button[data-testid="stBaseButton-primary"]:hover,
button[kind="primary"]:hover,
.stFormSubmitButton > button:hover {{
    background-color: var(--btn-primary-hover) !important;
    border-color: var(--btn-primary-hover) !important;
    color: var(--button-text) !important;
}}

section[data-testid="stSidebar"] .stButton > button[kind="primary"] {{
    background-color: var(--accent-soft) !important;
    border: 1px solid var(--border-color) !important;
    color: var(--accent-text) !important;
    border-radius: 10px !important;
    font-weight: 600 !important;
    min-height: 44px !important;
    padding: 0.5rem 0.78rem !important;
    justify-content: flex-start !important;
    box-shadow: none !important;
}}

section[data-testid="stSidebar"] .stButton > button[kind="primary"] p,
section[data-testid="stSidebar"] .stButton > button[kind="primary"] span {{
    color: var(--accent-text) !important;
}}

section[data-testid="stSidebar"] .stButton > button[kind="primary"]:hover {{
    background-color: var(--accent-soft) !important;
    border-color: var(--accent-color) !important;
    color: var(--accent-text) !important;
}}

/* Accessible keyboard focus indicators in both Light & Dark modes */
button:focus-visible,
input:focus-visible,
textarea:focus-visible,
select:focus-visible,
[role="tab"]:focus-visible {{
    outline: 2px solid var(--accent-color) !important;
    outline-offset: 2px !important;
}}

button:disabled,
button[data-testid="stBaseButton-secondary"]:disabled,
button[data-testid="stBaseButton-primary"]:disabled {{
    background-color: var(--bg-panel) !important;
    border-color: var(--border-color) !important;
    color: var(--text-muted) !important;
    opacity: 0.65 !important;
    cursor: not-allowed !important;
}}

button:disabled p,
button:disabled span {{
    color: var(--text-muted) !important;
}}

/* Popovers */
div[data-testid="stPopover"] > button,
button[data-testid="stPopoverButton"] {{
    background-color: var(--bg-card) !important;
    color: var(--heading) !important;
    border: 1px solid var(--border-strong) !important;
    border-radius: 9px !important;
    font-size: 0.78rem !important;
    font-weight: 500 !important;
    padding: 0.3rem 0.62rem !important;
    min-height: 2.0rem !important;
    justify-content: center !important;
}}

div[data-testid="stPopover"] > button p,
div[data-testid="stPopover"] > button span,
div[data-testid="stPopover"] > button svg {{
    color: var(--heading) !important;
    fill: var(--heading) !important;
}}

div[data-testid="stPopoverBody"],
div[data-baseweb="popover"] > div {{
    background-color: {t['popover_bg']} !important;
    border: 1px solid var(--border-strong) !important;
    color: var(--text-primary) !important;
    border-radius: 12px !important;
}}

/* Inputs, selects & placeholders — single clean border on outer flex container */
.stTextInput [data-baseweb="input"],
.stNumberInput [data-baseweb="input"],
div[data-baseweb="select"] > div {{
    background-color: var(--input-bg) !important;
    color: var(--heading) !important;
    border: 1px solid var(--border-strong) !important;
    border-radius: 10px !important;
    font-size: 0.88rem !important;
    align-items: center !important;
    overflow: hidden !important;
}}

.stTextInput [data-baseweb="input"] input,
.stNumberInput [data-baseweb="input"] input {{
    background-color: transparent !important;
    color: var(--heading) !important;
    border: none !important;
    box-shadow: none !important;
    outline: none !important;
}}

.stTextArea > div > div > textarea {{
    background-color: var(--input-bg) !important;
    color: var(--heading) !important;
    border: 1px solid var(--border-strong) !important;
    border-radius: 10px !important;
    font-size: 0.88rem !important;
}}

.stTextInput input::placeholder,
.stTextArea textarea::placeholder {{
    color: var(--text-muted) !important;
    opacity: 1 !important;
}}

/* Password focus & visibility eye toggle button (matches Light & Dark inputs) */
.stTextInput [data-baseweb="input"]:focus-within,
.stTextArea > div > div > textarea:focus {{
    border-color: var(--accent-color) !important;
    box-shadow: 0 0 0 2px var(--accent-soft) !important;
}}

[data-baseweb="input"] button,
button[aria-label*="password" i],
.stTextInput button {{
    background-color: transparent !important;
    color: var(--text-secondary) !important;
    border: none !important;
    border-left: 1px solid var(--border-color) !important;
    border-radius: 0 !important;
    margin: 0 !important;
    padding: 0 0.65rem !important;
    height: 100% !important;
    box-shadow: none !important;
}}

[data-baseweb="input"] button svg,
button[aria-label*="password" i] svg,
.stTextInput button svg {{
    fill: var(--text-secondary) !important;
    stroke: var(--text-secondary) !important;
    color: var(--text-secondary) !important;
}}

div[data-baseweb="select"] span,
div[data-baseweb="select"] input,
div[data-baseweb="select"] svg {{
    color: var(--heading) !important;
    fill: var(--heading) !important;
}}

ul[role="listbox"] {{
    background-color: {t['popover_bg']} !important;
    border: 1px solid var(--border-strong) !important;
}}

ul[role="listbox"] li {{
    color: var(--text-primary) !important;
}}

ul[role="listbox"] li:hover {{
    background-color: var(--accent-soft) !important;
    color: var(--heading) !important;
}}

/* File uploader */
[data-testid="stFileUploader"] section {{
    background-color: var(--input-bg) !important;
    border: 1px dashed var(--border-strong) !important;
    border-radius: 12px !important;
    padding: 0.7rem 0.65rem !important;
}}

[data-testid="stFileUploader"] section:hover {{
    border-color: var(--accent-color) !important;
}}

[data-testid="stFileUploader"] section button {{
    background-color: var(--bg-card) !important;
    color: var(--heading) !important;
    border: 1px solid var(--border-strong) !important;
    border-radius: 8px !important;
    font-weight: 500 !important;
    font-size: 0.79rem !important;
}}

[data-testid="stFileUploader"] section button span,
[data-testid="stFileUploader"] section button p,
[data-testid="stFileUploader"] section button svg {{
    color: var(--heading) !important;
    stroke: var(--heading) !important;
}}

[data-testid="stFileUploader"] small,
[data-testid="stFileUploaderDropzoneInstructions"] span,
[data-testid="stFileUploaderDropzoneInstructions"] small,
[data-testid="stFileUploaderDropzoneInstructions"] div {{
    color: var(--text-muted) !important;
}}

/* Expanders */
div[data-testid="stExpander"] {{
    background-color: var(--bg-panel) !important;
    border: 1px solid var(--border-color) !important;
    border-radius: 12px !important;
    box-shadow: var(--shadow-sm) !important;
}}

div[data-testid="stExpander"] summary,
div[data-testid="stExpander"] summary p,
div[data-testid="stExpander"] summary span,
div[data-testid="stExpander"] summary svg {{
    color: var(--heading) !important;
    fill: var(--heading) !important;
    font-weight: 600 !important;
    font-size: 0.85rem !important;
}}

/* Tabs */
.stTabs [data-baseweb="tab-list"] {{
    gap: 0.25rem;
    background-color: {t['tab_bg']};
    padding: 0.24rem;
    border-radius: 10px;
    border: 1px solid var(--border-color);
}}

.stTabs [data-baseweb="tab"] {{
    border-radius: 8px;
    padding: 0.4rem 0.95rem;
    font-weight: 500;
    font-size: 0.84rem;
    color: var(--text-muted) !important;
}}

.stTabs [data-baseweb="tab"] p,
.stTabs [data-baseweb="tab"] span {{
    color: inherit !important;
}}

.stTabs [aria-selected="true"] {{
    background-color: var(--bg-card) !important;
    color: var(--heading) !important;
    font-weight: 600 !important;
    box-shadow: var(--shadow-sm);
}}

.stTabs [data-baseweb="tab-highlight"] {{
    display: none !important;
}}

/* Radio controls (fixes solid black unselected dot in Light Mode!) */
div[data-testid="stRadio"] > div[role="radiogroup"] > label {{
    background-color: var(--bg-card);
    border: 1px solid var(--border-color);
    border-radius: 10px;
    padding: 0.68rem 0.95rem;
    margin-bottom: 0.42rem;
    cursor: pointer;
    transition: border-color 140ms ease, background-color 140ms ease;
    color: var(--heading) !important;
    box-shadow: var(--shadow-sm);
}}

div[data-testid="stRadio"] > div[role="radiogroup"] > label:hover {{
    border-color: var(--accent-color);
    background-color: var(--card-hover);
}}

div[data-testid="stRadio"] > div[role="radiogroup"] > label:has(input:checked) {{
    border-color: var(--accent-color);
    background-color: var(--accent-soft);
}}

/* Fix Light Mode radio unselected circle (override dark BaseWeb inner span) */
div[data-testid="stRadio"] label > div:first-child,
div[data-testid="stRadio"] label > div:first-child > div {{
    background-color: {t['radio_bg']} !important;
    border-color: {t['radio_ring']} !important;
}}

div[data-testid="stRadio"] label:has(input:checked) > div:first-child {{
    background-color: var(--btn-primary) !important;
    border-color: var(--btn-primary) !important;
}}

div[data-testid="stRadio"] label:has(input:checked) > div:first-child > div {{
    background-color: #FFFFFF !important;
    border-color: #FFFFFF !important;
}}

/* Alerts & Security info box — explicit WCAG AA contrast in BOTH themes */
[data-testid="stAlert"] {{
    background-color: var(--info-bg) !important;
    border: 1px solid var(--info-border) !important;
    border-radius: 10px !important;
    color: var(--info-text) !important;
}}

[data-testid="stAlert"] p,
[data-testid="stAlert"] span,
[data-testid="stAlert"] div,
[data-testid="stAlert"] strong {{
    color: var(--info-text) !important;
}}

[data-testid="stAlert"][data-baseweb="notification"] svg {{
    fill: var(--accent-color) !important;
}}

/* Clean custom security notice box (always crystal clear on Auth page) */
.security-note {{
    background-color: var(--info-bg);
    border: 1px solid var(--info-border);
    border-radius: 10px;
    padding: 0.72rem 0.9rem;
    margin-top: 0.85rem;
    font-size: 0.79rem;
    line-height: 1.5;
    color: var(--info-text);
}}

.security-note strong {{
    color: var(--heading);
}}

/* Metrics */
div[data-testid="stMetric"] {{
    background-color: var(--bg-card);
    border: 1px solid var(--border-color);
    border-radius: 12px;
    padding: 0.74rem 0.92rem;
    box-shadow: var(--shadow-sm);
}}

div[data-testid="stMetricLabel"],
div[data-testid="stMetricLabel"] p {{
    color: var(--text-muted) !important;
    font-size: 0.72rem !important;
    font-weight: 600 !important;
    text-transform: uppercase;
    letter-spacing: 0.04em;
}}

div[data-testid="stMetricValue"] {{
    color: var(--heading) !important;
    font-size: 1.35rem !important;
    font-weight: 700 !important;
}}

/* Chat bubbles & composer */
.stChatMessage {{
    background-color: {t['assistant_bubble']} !important;
    border: 1px solid var(--border-color) !important;
    border-radius: 12px !important;
    padding: 0.9rem 1.1rem !important;
    margin-bottom: 0.65rem !important;
    box-shadow: var(--shadow-sm);
}}

.stChatMessage[data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-user"]) {{
    background-color: {t['user_bubble']} !important;
}}

[data-testid="stChatInput"] > div {{
    background-color: var(--bg-card) !important;
    border: 1px solid var(--border-strong) !important;
    border-radius: 12px !important;
    box-shadow: var(--shadow-sm) !important;
}}

[data-testid="stChatInput"] textarea {{
    color: var(--heading) !important;
}}

[data-testid="stChatInput"] textarea::placeholder {{
    color: var(--text-muted) !important;
    opacity: 1 !important;
}}

[data-testid="stChatInputSubmitButton"] {{
    background-color: var(--accent-soft) !important;
    border: 1px solid var(--border-color) !important;
    border-radius: 8px !important;
}}

[data-testid="stChatInputSubmitButton"] svg {{
    fill: var(--accent-color) !important;
    color: var(--accent-color) !important;
}}

/* Progress bar */
div[data-testid="stProgress"] > div > div {{
    background-color: var(--border-color) !important;
}}

div[data-testid="stProgress"] > div > div > div {{
    background-color: var(--btn-primary) !important;
}}

/* Checkbox label */
[data-testid="stCheckbox"] label span,
[data-testid="stCheckbox"] label p {{
    color: var(--text-primary) !important;
    font-size: 0.81rem !important;
}}

hr {{
    border-color: var(--border-color) !important;
    opacity: 1 !important;
}}

/* Brand mark */
.saas-brand {{
    display: flex;
    align-items: center;
    gap: 0.58rem;
    padding: 0.08rem 0.1rem 0.32rem 0.1rem;
}}

.saas-logo {{
    width: 30px;
    height: 30px;
    border-radius: 8px;
    background: var(--btn-primary);
    color: #FFFFFF;
    font-weight: 800;
    font-size: 0.9rem;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}}

.saas-brand-title {{
    font-size: 1.04rem;
    font-weight: 800;
    letter-spacing: -0.025em;
    color: var(--heading);
    line-height: 1.1;
}}

.saas-section-label {{
    display: block;
    font-size: 0.66rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--text-muted) !important;
    margin: 0.55rem 0 0.72rem 0.1rem;
    padding-bottom: 0.15rem;
    line-height: 1.35;
}}

section[data-testid="stSidebar"] [data-testid="stElementContainer"]:has(.saas-section-label) {{
    margin-bottom: 0.48rem !important;
}}

/* Sidebar Logout button keeps a crisp visible border */
section[data-testid="stSidebar"] [data-testid="stElementContainer"]:last-of-type .stButton > button {{
    background-color: var(--bg-card) !important;
    border: 1px solid var(--border-strong) !important;
    color: var(--heading) !important;
    justify-content: center !important;
}}

.sidebar-user {{
    background-color: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-radius: 10px;
    padding: 0.56rem 0.72rem;
    margin: 0.25rem 0 0.2rem 0;
}}

.sidebar-user-name {{
    font-weight: 600;
    font-size: 0.83rem;
    color: var(--heading);
}}

.sidebar-user-handle {{
    font-size: 0.7rem;
    color: var(--text-muted);
    margin-top: 0.1rem;
}}

.status-pill-live {{
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    background-color: var(--success-soft);
    border: 1px solid var(--success);
    color: var(--success-text) !important;
    font-size: 0.67rem;
    font-weight: 600;
    padding: 0.15rem 0.52rem;
    border-radius: 999px;
    margin-top: 0.2rem;
}}

.status-pill-preview {{
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    background-color: var(--warning-soft);
    border: 1px solid var(--warning);
    color: var(--warning-text) !important;
    font-size: 0.67rem;
    font-weight: 600;
    padding: 0.15rem 0.52rem;
    border-radius: 999px;
    margin-top: 0.2rem;
}}

/* Auth screen: ultra-clean minimal commercial styling */
.auth-brand-only {{
    text-align: center;
    font-size: 2.05rem;
    font-weight: 800;
    letter-spacing: -0.03em;
    color: var(--heading);
    margin: 0.5rem 0 1.25rem 0;
    line-height: 1.1;
}}

.auth-or {{
    text-align: center;
    color: var(--text-muted);
    font-size: 0.76rem;
    font-weight: 600;
    margin: 0.65rem 0 0.55rem 0;
}}

/* Page Headers */
.hero-banner, .saas-page-header {{
    background-color: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-radius: 14px;
    padding: 1.15rem 1.4rem;
    margin-bottom: 1rem;
    box-shadow: var(--shadow-sm);
}}

.hero-banner h1, .saas-page-header h1 {{
    margin: 0 !important;
    font-size: 1.38rem !important;
    font-weight: 700 !important;
    color: var(--heading) !important;
}}

.hero-banner p, .saas-page-header p {{
    margin: 0.25rem 0 0 0 !important;
    font-size: 0.87rem !important;
    color: var(--text-secondary) !important;
}}

.nb-welcome {{
    background-color: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-radius: 14px;
    padding: 1.1rem 1.3rem;
    margin-bottom: 0.9rem;
    box-shadow: var(--shadow-sm);
}}

.nb-welcome h2 {{
    margin: 0.35rem 0 0.2rem 0 !important;
    font-size: 1.24rem !important;
    font-weight: 700 !important;
    color: var(--heading) !important;
}}

.nb-welcome p {{
    margin: 0 !important;
    font-size: 0.84rem !important;
    color: var(--text-secondary) !important;
}}

/* Cards */
.info-card {{
    background-color: var(--bg-card);
    border: 1px solid var(--border-color);
    border-radius: 12px;
    padding: 0.92rem 1.08rem;
    margin-bottom: 0.62rem;
    color: var(--text-primary);
    box-shadow: var(--shadow-sm);
}}

.studio-card {{
    background-color: var(--bg-card);
    border: 1px solid var(--border-color);
    border-radius: 12px;
    padding: 0.72rem 0.86rem;
    margin-bottom: 0.25rem;
    box-shadow: var(--shadow-sm);
    transition: border-color 140ms ease, background-color 140ms ease, transform 140ms ease, box-shadow 140ms ease;
}}

.studio-card-hub {{
    background-color: var(--bg-card);
    border: 1px solid var(--btn-primary);
    border-left: 3px solid var(--btn-primary);
    border-radius: 12px;
    padding: 1rem 1.1rem;
    margin-bottom: 0.35rem;
    min-height: 92px;
    display: flex;
    align-items: center;
    box-shadow: var(--shadow-sm);
    transition: border-color 140ms ease, background-color 140ms ease, transform 140ms ease, box-shadow 140ms ease;
}}

.studio-card-hub:hover {{
    background-color: var(--card-hover);
    border-color: var(--accent-color);
    box-shadow: var(--shadow);
    transform: translateY(-1px);
}}

.studio-card.active {{
    border-color: var(--accent-color);
    background-color: var(--accent-soft);
}}

.studio-card-head {{
    display: flex;
    align-items: center;
    gap: 0.52rem;
}}

.studio-icon-box {{
    width: 28px;
    height: 28px;
    border-radius: 8px;
    background-color: var(--accent-soft);
    color: var(--accent-text);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}}

.studio-icon-box.secondary {{
    background-color: var(--secondary-soft);
    color: var(--secondary-text);
}}

.studio-card-title {{
    font-size: 0.85rem;
    font-weight: 600;
    color: var(--heading);
    margin: 0;
    line-height: 1.2;
}}

.studio-card-sub {{
    font-size: 0.73rem;
    color: var(--text-muted);
    margin: 0.14rem 0 0 0;
    line-height: 1.3;
}}

.kpi-card {{
    background-color: var(--bg-card);
    border: 1px solid var(--border-color);
    border-radius: 12px;
    padding: 0.92rem 1.04rem;
    min-height: 106px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    box-shadow: var(--shadow-sm);
    border-top: 2px solid var(--accent-color);
}}

.kpi-card.teal {{ border-top-color: var(--success); }}
.kpi-card.navy {{ border-top-color: var(--secondary); }}
.kpi-card.sky {{ border-top-color: var(--accent-color); }}

.kpi-label {{
    font-size: 0.69rem;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    font-weight: 600;
    color: var(--text-muted);
}}

.kpi-value {{
    font-size: clamp(1.3rem, 1.85vw, 1.7rem);
    font-weight: 700;
    color: var(--heading);
    line-height: 1.1;
    white-space: nowrap;
}}

.kpi-sub {{
    font-size: 0.74rem;
    color: var(--text-secondary);
}}

.q-card {{
    background-color: var(--bg-card);
    border: 1px solid var(--border-color);
    border-radius: 12px;
    padding: 1.25rem 1.4rem;
    box-shadow: var(--shadow-sm);
    margin-bottom: 0.85rem;
}}

.q-card h3 {{
    margin: 0.42rem 0 0 0 !important;
    font-size: 1.08rem !important;
    font-weight: 600 !important;
    color: var(--heading) !important;
    line-height: 1.45;
}}

.review-card {{
    background-color: var(--bg-card);
    border: 1px solid var(--border-color);
    border-left: 3px solid var(--text-muted);
    border-radius: 12px;
    padding: 0.95rem 1.12rem;
    margin-bottom: 0.72rem;
    color: var(--text-primary);
    box-shadow: var(--shadow-sm);
}}

.review-card.correct {{ border-left-color: var(--success); }}
.review-card.incorrect {{ border-left-color: var(--danger); }}
.review-card.unanswered {{ border-left-color: var(--text-muted); }}

.extracted-box {{
    background-color: var(--input-bg);
    border: 1px solid var(--border-color);
    border-radius: 12px;
    padding: 1rem 1.15rem;
    max-height: 380px;
    overflow-y: auto;
    white-space: pre-wrap;
    font-size: 0.87rem;
    line-height: 1.62;
    color: var(--text-primary);
}}

/* Badges */
.badge {{
    display: inline-block;
    padding: 0.16rem 0.54rem;
    border-radius: 6px;
    font-size: 0.67rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    margin-right: 0.28rem;
}}

.badge-easy {{ background: var(--success-soft); color: var(--success-text); }}
.badge-medium {{ background: var(--accent-soft); color: var(--accent-text); }}
.badge-hard {{ background: var(--danger-soft); color: var(--danger-text); }}
.badge-openrouter {{ background: var(--secondary-soft); color: var(--secondary-text); }}
.badge-ai {{ background: var(--accent-soft); color: var(--accent-text); }}
.badge-local {{ background: var(--success-soft); color: var(--success-text); }}
.badge-sample {{ background: var(--warning-soft); color: var(--warning-text); }}
.badge-topic {{ background: var(--bg-panel); border: 1px solid var(--border-color); color: var(--text-secondary); }}
.badge-correct {{ background: var(--success-soft); color: var(--success-text); }}
.badge-incorrect {{ background: var(--danger-soft); color: var(--danger-text); }}
.badge-unanswered {{ background: var(--bg-panel); border: 1px solid var(--border-color); color: var(--text-muted); }}

.timer-box {{
    background-color: var(--bg-card);
    border: 1px solid var(--accent-color);
    color: var(--heading);
    border-radius: 12px;
    padding: 0.55rem 0.95rem;
    text-align: center;
    box-shadow: var(--shadow-sm);
}}

.timer-box.urgent {{
    background-color: var(--danger-soft);
    border-color: var(--danger);
    color: var(--danger-text);
}}

.timer-label {{
    font-size: 0.65rem;
    letter-spacing: 0.07em;
    text-transform: uppercase;
    color: var(--text-muted);
    font-weight: 600;
}}

.timer-value {{
    font-size: 1.4rem;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
}}

.preview-notice {{
    background-color: var(--warning-soft);
    border: 1px solid var(--warning);
    border-left: 3px solid var(--warning);
    color: var(--warning-text);
    border-radius: 10px;
    padding: 0.78rem 1rem;
    margin-bottom: 0.85rem;
    font-size: 0.85rem;
}}

.score-hero {{
    background-color: var(--bg-panel);
    border: 1px solid var(--border-color);
    border-top: 3px solid var(--accent-color);
    color: var(--heading);
    border-radius: 14px;
    padding: 1.5rem 1.75rem;
    text-align: center;
    box-shadow: var(--shadow);
    margin-bottom: 1rem;
}}

.score-hero-pct {{
    font-size: 2.8rem;
    font-weight: 800;
    color: var(--accent-text);
    line-height: 1.08;
}}

.score-hero-grade {{
    display: inline-block;
    margin-top: 0.45rem;
    background-color: var(--accent-soft);
    border: 1px solid var(--accent-color);
    color: var(--accent-text);
    padding: 0.22rem 0.85rem;
    border-radius: 999px;
    font-weight: 600;
    font-size: 0.82rem;
}}

.ref-chip,
[data-testid="stMarkdownContainer"] .ref-chip,
[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] span.ref-chip {{
    display: inline-flex !important;
    align-items: center;
    background-color: var(--accent-soft) !important;
    border: 1px solid var(--border-strong) !important;
    color: var(--accent-text) !important;
    border-radius: 6px;
    padding: 0.16rem 0.56rem;
    font-size: 0.72rem;
    font-weight: 600;
    margin: 0.22rem 0.24rem 0 0;
}}

.empty-state {{
    background-color: var(--bg-panel);
    border: 1px dashed var(--border-strong);
    border-radius: 12px;
    padding: 2rem 1.4rem;
    text-align: center;
    color: var(--text-muted);
}}

.empty-state-title {{
    font-size: 0.96rem;
    font-weight: 600;
    color: var(--heading);
    margin: 0.45rem 0 0.25rem 0;
}}

.empty-state-sub {{
    font-size: 0.83rem;
    color: var(--text-secondary);
    margin: 0;
}}

/* Responsive desktop, tablet & mobile rules */
@media (max-width: 900px) {{
    .block-container {{
        padding-left: 0.95rem !important;
        padding-right: 0.95rem !important;
        padding-top: 2rem !important;
    }}
    .hero-banner h1, .saas-page-header h1 {{
        font-size: 1.24rem !important;
    }}
}}

@media (max-width: 640px) {{
    .block-container {{
        padding-left: 0.65rem !important;
        padding-right: 0.65rem !important;
    }}
    .kpi-card {{
        min-height: 92px;
        padding: 0.75rem 0.85rem;
    }}
    .kpi-value {{
        font-size: 1.25rem !important;
    }}
    .auth-brand-only {{
        font-size: 1.7rem;
    }}
}}
</style>
"""


def inject_css(theme: str | None = None) -> None:
    """Inject global SaaS theme CSS for the active Dark or Light theme."""
    active = (theme or get_active_theme()).strip().lower()
    st.markdown(build_css(active), unsafe_allow_html=True)


def style_altair_chart(chart: Any, theme: str | None = None) -> Any:
    """Apply matching Dark or Light SaaS styling to an Altair chart."""
    t = get_theme_tokens(theme)
    return (
        chart.configure(background="transparent")
        .configure_view(strokeWidth=0)
        .configure_axis(
            labelColor=t["text_secondary"],
            titleColor=t["muted"],
            gridColor=t["chart_grid"],
            domainColor=t["chart_domain"],
            labelFont="Inter",
            titleFont="Inter",
        )
    )


def render_hero(title: str, subtitle: str) -> None:
    st.markdown(
        f"""
        <div class="hero-banner">
            <h1>{html.escape(title)}</h1>
            <p>{html.escape(subtitle)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(label: str, value: str, sub: str = "", accent: str = "blue") -> None:
    accent_class = accent if accent in ("teal", "navy", "sky") else ""
    st.markdown(
        f"""
        <div class="kpi-card {accent_class}">
            <div class="kpi-label">{html.escape(label)}</div>
            <div class="kpi-value">{html.escape(str(value))}</div>
            <div class="kpi-sub">{html.escape(sub)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_empty_state(icon_name: str, title: str, subtitle: str) -> None:
    t = get_theme_tokens()
    st.markdown(
        f"""
        <div class="empty-state">
            {svg_icon(icon_name, size=24, color=t["accent"])}
            <div class="empty-state-title">{html.escape(title)}</div>
            <p class="empty-state-sub">{html.escape(subtitle)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_preview_banner(message: str | None = None) -> None:
    text = message or (
        "Sample Preview Mode is active because no live AI provider is configured. "
        "Sample quizzes contain curated built-in demo questions — they are NOT AI-generated from your uploaded document."
    )
    st.markdown(
        f"""
        <div class="preview-notice">
            <strong>Sample Preview Mode:</strong> {html.escape(text)}
        </div>
        """,
        unsafe_allow_html=True,
    )


def difficulty_badge_html(difficulty: str) -> str:
    d = (difficulty or "medium").lower()
    cls = {"easy": "badge-easy", "medium": "badge-medium", "hard": "badge-hard"}.get(
        d, "badge-medium"
    )
    return f'<span class="badge {cls}">{html.escape(d.title())}</span>'


def source_badge_html(source: str) -> str:
    if source in ("openrouter_ai", "gemini_ai", "local_ai"):
        return '<span class="badge badge-ai">AI Generated</span>'
    return '<span class="badge badge-sample">Sample Preview</span>'


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    mins, secs = divmod(seconds, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"
