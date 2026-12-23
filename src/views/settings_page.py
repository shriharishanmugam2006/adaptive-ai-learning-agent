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
        "Personalise your workspace appearance, colour themes, AI provider routing, and account.",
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
    # AI PROVIDER MANAGER & ACCOUNT
    # ------------------------------------------------------------------
    col_left, col_right = st.columns([1.15, 1.0], gap="medium")

    with col_left:
        st.markdown("#### AI Provider Manager")
        summary = get_providers_summary(timeout=0.8)
        cfg_check = validate_ai_configuration()
        current_mode = get_effective_provider_mode(st.session_state.get("ai_provider_mode"))

        mode_labels = {
            PROVIDER_AUTO: "Automatic Mode (Gemini → OpenRouter fallback)",
            PROVIDER_GEMINI: "Gemini Mode (Primary only)",
            PROVIDER_OPENROUTER: "OpenRouter Mode (Secondary only)",
            PROVIDER_LOCAL: "Local AI Mode (Ollama)",
        }
        chosen_mode = st.selectbox(
            "Active routing mode",
            options=[PROVIDER_AUTO, PROVIDER_GEMINI, PROVIDER_OPENROUTER, PROVIDER_LOCAL],
            index=[PROVIDER_AUTO, PROVIDER_GEMINI, PROVIDER_OPENROUTER, PROVIDER_LOCAL].index(
                current_mode
            ),
            format_func=lambda m: mode_labels[m],
            key="settings_ai_mode",
            help="Automatic mode tries Gemini first and switches to OpenRouter on rate limit, quota, or temporary errors.",
        )
        st.session_state["ai_provider_mode"] = chosen_mode

        if chosen_mode == PROVIDER_GEMINI:
            cur_prov = "Gemini AI"
            cur_model = summary["gemini"]["model"]
            fb_status = "Disabled (manual mode)"
        elif chosen_mode == PROVIDER_OPENROUTER:
            cur_prov = "OpenRouter AI"
            cur_model = summary["openrouter"]["model"]
            fb_status = "Disabled (manual mode)"
        elif chosen_mode == PROVIDER_LOCAL:
            cur_prov = "Local AI (Ollama)"
            cur_model = summary["local"]["selected_model"]
            fb_status = "Disabled (manual mode)"
        else:
            if summary["gemini"]["available"]:
                cur_prov = "Gemini AI (Primary)"
                cur_model = summary["gemini"]["model"]
                fb_status = (
                    "Enabled (Gemini → OpenRouter)"
                    if summary["openrouter"]["available"]
                    else "Inactive (OpenRouter key not configured)"
                )
            elif summary["openrouter"]["available"]:
                cur_prov = "OpenRouter AI"
                cur_model = summary["openrouter"]["model"]
                fb_status = "Gemini key missing"
            else:
                cur_prov = "Sample Preview Mode"
                cur_model = "None"
                fb_status = "Unavailable"

        g_badge = '<span class="badge badge-easy">Configured</span>' if summary["gemini"]["available"] else '<span class="badge badge-sample">Not set</span>'
        o_badge = '<span class="badge badge-easy">Configured</span>' if summary["openrouter"]["available"] else '<span class="badge badge-sample">Not set</span>'

        st.markdown(
            f"""
            <div class="info-card">
                <div style="display:grid; grid-template-columns:1fr 1fr; gap:0.75rem; font-size:0.84rem;">
                    <div>
                        <div style="color:var(--muted); font-size:0.72rem; text-transform:uppercase; font-weight:600;">Current Provider</div>
                        <div style="color:var(--heading); font-weight:600; margin-top:0.15rem;">{html.escape(cur_prov)}</div>
                    </div>
                    <div>
                        <div style="color:var(--muted); font-size:0.72rem; text-transform:uppercase; font-weight:600;">Selected Model</div>
                        <div style="color:var(--heading); font-weight:600; margin-top:0.15rem;">{html.escape(cur_model)}</div>
                    </div>
                    <div>
                        <div style="color:var(--muted); font-size:0.72rem; text-transform:uppercase; font-weight:600;">Fallback Status</div>
                        <div style="color:var(--heading); font-weight:500; margin-top:0.15rem;">{html.escape(fb_status)}</div>
                    </div>
                    <div>
                        <div style="color:var(--muted); font-size:0.72rem; text-transform:uppercase; font-weight:600;">API Keys</div>
                        <div style="color:var(--body); margin-top:0.15rem;">Stored securely in <code>.env</code></div>
                    </div>
                </div>
                <hr style="margin:0.75rem 0;" />
                <div style="display:flex; justify-content:space-between; align-items:center; font-size:0.83rem; margin-bottom:0.35rem;">
                    <span><strong style="color:var(--heading);">Google Gemini</strong> · <code>{html.escape(summary['gemini']['model'])}</code></span>
                    {g_badge}
                </div>
                <div style="display:flex; justify-content:space-between; align-items:center; font-size:0.83rem;">
                    <span><strong style="color:var(--heading);">OpenRouter</strong> · <code>{html.escape(summary['openrouter']['model'])}</code></span>
                    {o_badge}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        for warn in cfg_check["warnings"]:
            st.warning(warn)

    with col_right:
        st.markdown("#### Account Profile")
        provider_text = {
            "google": "Google Account (OIDC)",
            "local+google": "Email/Password + Google",
        }.get(user.get("auth_provider", "local"), "Email / Password")
        st.markdown(
            f"""
            <div class="info-card">
                <div style="font-size:1.0rem; font-weight:700; color:var(--heading);">{html.escape(user['full_name'])}</div>
                <div style="font-size:0.82rem; color:var(--muted); margin-top:0.18rem;">@{html.escape(user['username'])} · {html.escape(user['email'])}</div>
                <div style="margin-top:0.55rem;">
                    <span class="badge badge-medium">{html.escape(provider_text)}</span>
                    <span class="badge badge-easy">Isolated SQLite Data</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown("#### Usage & Cache Summary")
        snap = get_api_status_snapshot(user["id"])
        tel = snap["telemetry"]
        q_stats = quiz_job_queue.queue_stats()
        pool = db.get_question_cache_stats()
        m1, m2 = st.columns(2)
        m1.metric("API Calls Saved", str(tel["estimated_api_calls_saved"]))
        m2.metric("Shared Pool Qs", str(pool["total_cached_questions"]))
        m3, m4 = st.columns(2)
        m3.metric("Queue Waiting", str(q_stats["queued"]))
        m4.metric("Errors / Limits", str(tel["rate_limited"] + tel["quota_errors"] + tel["transient_errors"]))

        recent_logs = get_recent_ai_logs(limit=8)
        with st.expander("Recent AI Request Logs (no secrets)", expanded=False):
            if not recent_logs:
                st.caption("No AI requests logged in this session yet.")
            else:
                for entry in recent_logs:
                    fb = " · fallback" if entry["fallback_used"] else ""
                    st.caption(
                        f"`{entry['timestamp']}` · **{entry['feature']}** · `{entry['provider']}` · "
                        f"{entry['status']}{fb} · {entry['latency_ms']}ms"
                    )
