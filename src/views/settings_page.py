"""Settings page: Appearance, 8 Colour Presets, Custom Colour Pickers, AI Provider Manager & Account."""

from __future__ import annotations

import html
import streamlit as st

from src.api_manager import get_api_status_snapshot
from src.database import Database
from src.job_queue import quiz_job_queue
from src.provider_manager import (
    PROVIDER_AUTO,
    PROVIDER_GEMINI,
    PROVIDER_LOCAL,
    PROVIDER_OPENROUTER,
    get_effective_provider_mode,
    get_providers_summary,
    get_recent_ai_logs,
    validate_ai_configuration,
)
from src.styles import (
    THEME_PRESETS,
    _contrast_ink,
    get_active_theme,
    get_active_theme_config,
    get_theme_tokens,
    render_hero,
)


def _apply_theme_config(
    db: Database,
    user_id: int,
    *,
    mode: str | None = None,
    preset: str | None = None,
    custom: dict | None = None,
    clear_custom: bool = False,
) -> None:
    """Persist theme preferences for this student only and update session immediately."""
    updated = db.update_user_theme_config(
        user_id,
        mode=mode,
        preset=preset,
        custom=custom,
        clear_custom=clear_custom,
    )
    st.session_state["ui_theme"] = updated["mode"]
    st.session_state["ui_theme_config"] = updated
    if "user" in st.session_state and isinstance(st.session_state["user"], dict):
        st.session_state["user"]["theme_preference"] = updated["mode"]
        st.session_state["user"]["theme_preset"] = updated["preset"]


def render_settings_page(db: Database, user: dict) -> None:
    """Render SaaS Settings with full Theme Customisation, AI Provider Manager & Account."""
    render_hero(
        "Settings",
        "Personalise your workspace appearance, colour themes, and account preferences.",
    )

    active_theme = get_active_theme()
    theme_cfg = get_active_theme_config()
    tokens = get_theme_tokens(active_theme)

    # ------------------------------------------------------------------
    # THEME CUSTOMISATION SYSTEM (Full Width)
    # ------------------------------------------------------------------
    st.markdown("#### Theme Customisation")
    st.caption(
        "Choose Dark or Light Mode, pick a colour preset, or customise your own accents. "
        "Preferences are saved privately to your account."
    )

    m_col1, m_col2, m_col3 = st.columns([1.0, 1.0, 1.6], gap="small")
    with m_col1:
        if st.button(
            "☾ Dark Mode" + (" (Active)" if active_theme == "dark" else ""),
            key="settings_theme_dark",
            type="primary" if active_theme == "dark" else "secondary",
            use_container_width=True,
        ):
            _apply_theme_config(db, user["id"], mode="dark")
            st.toast("Switched to Dark Mode.")
            st.rerun()
    with m_col2:
        if st.button(
            "☀ Light Mode" + (" (Active)" if active_theme == "light" else ""),
            key="settings_theme_light",
            type="primary" if active_theme == "light" else "secondary",
            use_container_width=True,
        ):
            _apply_theme_config(db, user["id"], mode="light")
            st.toast("Switched to Light Mode.")
            st.rerun()
    with m_col3:
        if st.button(
            "Reset to Default (Ocean Blue)",
            key="settings_theme_reset",
            use_container_width=True,
        ):
            _apply_theme_config(db, user["id"], preset="ocean_blue", clear_custom=True)
            st.toast("Theme reset to Ocean Blue default.")
            st.rerun()

    st.markdown("<div style='height:0.55rem;'></div>", unsafe_allow_html=True)
    st.markdown("##### Colour Presets")

    preset_keys = list(THEME_PRESETS.keys())
    preset_cols = st.columns(4, gap="small")
    for idx, pkey in enumerate(preset_keys):
        preset = THEME_PRESETS[pkey]
        p_pri = preset[f"{active_theme}_primary"]
        p_sec = preset[f"{active_theme}_secondary"]
        p_btn = preset[f"{active_theme}_button"]
        is_selected = (theme_cfg["preset"] == pkey) and not theme_cfg.get("custom")
        border_style = f"border: 1.5px solid {p_pri};" if is_selected else ""
        with preset_cols[idx % 4]:
            st.markdown(
                f"""
                <div class="info-card" style="padding:0.72rem 0.85rem; margin-bottom:0.32rem; {border_style}">
                    <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:0.35rem;">
                        <span style="font-weight:600; font-size:0.84rem; color:var(--heading);">{html.escape(preset['name'])}</span>
                        <span style="display:inline-flex; gap:4px;">
                            <span style="width:12px;height:12px;border-radius:999px;background:{p_pri};display:inline-block;border:1px solid var(--border-strong);"></span>
                            <span style="width:12px;height:12px;border-radius:999px;background:{p_sec};display:inline-block;border:1px solid var(--border-strong);"></span>
                            <span style="width:12px;height:12px;border-radius:999px;background:{p_btn};display:inline-block;border:1px solid var(--border-strong);"></span>
                        </span>
                    </div>
                    <div style="font-size:0.73rem; color:var(--text-muted);">{html.escape(preset['description'])}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button(
                "Active" if is_selected else "Apply",
                key=f"preset_btn_{pkey}",
                type="primary" if is_selected else "secondary",
                use_container_width=True,
            ):
                _apply_theme_config(db, user["id"], preset=pkey, clear_custom=True)
                st.toast(f"Applied {preset['name']} theme.")
                st.rerun()
            st.markdown("<div style='height:0.35rem;'></div>", unsafe_allow_html=True)

    # Custom Colour Pickers + Live Preview
    st.markdown("##### Custom Colours & Live Preview")
    cp_col, prev_col = st.columns([1.2, 1.0], gap="medium")

    with cp_col:
        c1, c2 = st.columns(2, gap="small")
        with c1:
            custom_primary = st.color_picker(
                "Primary accent colour",
                value=tokens["accent"],
                key=f"cp_primary_{active_theme}_{theme_cfg['preset']}",
            )
            custom_button = st.color_picker(
                "Button colour",
                value=tokens["btn_primary"],
                key=f"cp_button_{active_theme}_{theme_cfg['preset']}",
            )
        with c2:
            custom_secondary = st.color_picker(
                "Secondary accent colour",
                value=tokens["secondary"],
                key=f"cp_secondary_{active_theme}_{theme_cfg['preset']}",
            )
            custom_highlight = st.color_picker(
                "Highlight colour",
                value=theme_cfg.get("custom", {}).get("highlight") or tokens["accent"],
                key=f"cp_highlight_{active_theme}_{theme_cfg['preset']}",
            )

        if st.button(
            "Save & Apply Custom Colours",
            key="btn_apply_custom_colors",
            type="primary",
            use_container_width=True,
        ):
            _apply_theme_config(
                db,
                user["id"],
                custom={
                    "primary": custom_primary,
                    "secondary": custom_secondary,
                    "button": custom_button,
                    "highlight": custom_highlight,
                },
            )
            st.toast("Custom theme colours saved to your account.")
            st.rerun()

    with prev_col:
        btn_ink = _contrast_ink(custom_button)
        st.markdown(
            f"""
            <div class="info-card" style="padding:1rem 1.15rem; border:1px solid {custom_primary}; border-left:3px solid {custom_button};">
                <div style="font-size:0.7rem; text-transform:uppercase; font-weight:700; letter-spacing:0.06em; color:{custom_primary};">
                    Live Theme Preview ({active_theme.title()} Mode)
                </div>
                <div style="font-size:1.05rem; font-weight:700; color:var(--heading); margin:0.28rem 0 0.25rem 0;">
                    Learning Studio Card
                </div>
                <div style="font-size:0.82rem; color:var(--text-secondary); margin-bottom:0.7rem;">
                    Consistent colours across Flashcards, Mind Maps, Study Guides, Quizzes, Infographics &amp; Presentations.
                </div>
                <div style="display:flex; gap:0.5rem; align-items:center; flex-wrap:wrap;">
                    <span style="background:{custom_button}; color:{btn_ink}; font-weight:600; font-size:0.8rem; padding:0.38rem 0.9rem; border-radius:8px; display:inline-block;">
                        Primary Action
                    </span>
                    <span style="background:{custom_secondary}22; color:{custom_secondary}; border:1px solid {custom_secondary}55; font-weight:600; font-size:0.74rem; padding:0.22rem 0.6rem; border-radius:6px; display:inline-block;">
                        Secondary Badge
                    </span>
                    <span style="background:{custom_highlight}22; color:{custom_highlight}; border:1px solid {custom_highlight}55; font-weight:600; font-size:0.74rem; padding:0.22rem 0.6rem; border-radius:6px; display:inline-block;">
                        Highlight
                    </span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.divider()

    # ------------------------------------------------------------------
    # ACCOUNT & WORKSPACE PREFERENCES
    # ------------------------------------------------------------------
    st.markdown("#### Account Profile")
    provider_text = {
        "google": "Google Account",
        "local+google": "Email/Password + Google",
    }.get(user.get("auth_provider", "local"), "Email / Password")
    st.markdown(
        f"""
        <div class="info-card">
            <div style="font-size:1.0rem; font-weight:700; color:var(--heading);">{html.escape(user['full_name'])}</div>
            <div style="font-size:0.82rem; color:var(--muted); margin-top:0.18rem;">@{html.escape(user['username'])} · {html.escape(user['email'])}</div>
            <div style="margin-top:0.55rem;">
                <span class="badge badge-medium">{html.escape(provider_text)}</span>
                <span class="badge badge-easy">Private Study Workspace</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption(
        "Your documents, quizzes, learning history, and theme preferences are stored privately under your account."
    )
