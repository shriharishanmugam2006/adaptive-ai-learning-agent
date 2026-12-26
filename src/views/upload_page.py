"""Document upload, validation, text extraction, and viewer page."""

from __future__ import annotations

import html
import streamlit as st

from src.config import MAX_UPLOAD_SIZE_MB, SAMPLE_DOCS_DIR
from src.database import Database
from src.document_processor import DocumentProcessingError, process_uploaded_bytes
from src.styles import render_hero


def render_upload_page(db: Database, user: dict) -> None:
    """Allow users to upload PDF/TXT files, inspect extracted text, and manage saved docs."""
    render_hero(
        "Document Upload & Extraction",
        "Upload PDF or TXT study materials. We validate, extract, and store clean text ready for quiz generation.",
    )

    col_up, col_sample = st.columns([2.2, 1.0], gap="medium")

    with col_up:
        st.markdown("#### Upload a New Study Document")
        uploaded = st.file_uploader(
            f"Choose a PDF or TXT file (max {MAX_UPLOAD_SIZE_MB} MB)",
            type=["pdf", "txt"],
            help="Scanned image-only PDFs and encrypted PDFs cannot be extracted without OCR.",
            key="doc_uploader",
        )
        if uploaded is not None:
            file_bytes = uploaded.getvalue()
            if st.button("Extract & Save Document", type="primary", key="btn_extract_save"):
                try:
                    with st.spinner(f"Extracting text from {uploaded.name}…"):
                        extracted = process_uploaded_bytes(uploaded.name, file_bytes)
                    doc_id = db.save_document(
                        user_id=user["id"],
                        filename=extracted.filename,
                        file_type=extracted.file_type,
                        file_size_bytes=extracted.file_size_bytes,
                        page_count=extracted.page_count,
                        extracted_text=extracted.text,
                        sha256_hash=extracted.sha256_hash,
                    )
                    st.session_state["selected_doc_id"] = doc_id
                    cur_sel = list(st.session_state.get("selected_source_ids") or [])
                    if doc_id not in cur_sel:
                        cur_sel.append(doc_id)
                    st.session_state["selected_source_ids"] = cur_sel
                    st.session_state[f"ws_src_chk_{doc_id}"] = True
                    st.session_state[f"src_chk_{doc_id}"] = True
                    st.success(
                        f"Saved **{extracted.filename}** — extracted {extracted.word_count:,} words "
                        f"({extracted.char_count:,} characters)."
                    )
                    st.rerun()
                except DocumentProcessingError as exc:
                    st.error(str(exc))
                except Exception as exc:
                    st.error(f"Unexpected error while processing file: {exc}")

    with col_sample:
        sample_path = SAMPLE_DOCS_DIR / "machine_learning_notes.txt"
        st.markdown(
            """
            <div class="info-card">
                <h4 style="margin:0 0 0.4rem 0; color:var(--heading);">Quick Demo File</h4>
                <p style="font-size:0.86rem; color:var(--body); margin:0 0 0.65rem 0;">
                    Need a file for a quick mentor demo? Load our bundled Machine Learning study notes (.txt).
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if sample_path.exists():
            if st.button("Load Sample Study Notes", use_container_width=True, key="btn_load_sample_doc"):
                raw = sample_path.read_bytes()
                try:
                    extracted = process_uploaded_bytes(sample_path.name, raw)
                    doc_id = db.save_document(
                        user_id=user["id"],
                        filename=extracted.filename,
                        file_type=extracted.file_type,
                        file_size_bytes=extracted.file_size_bytes,
                        page_count=extracted.page_count,
                        extracted_text=extracted.text,
                        sha256_hash=extracted.sha256_hash,
                    )
                    st.session_state["selected_doc_id"] = doc_id
                    cur_sel = list(st.session_state.get("selected_source_ids") or [])
                    if doc_id not in cur_sel:
                        cur_sel.append(doc_id)
                    st.session_state["selected_source_ids"] = cur_sel
                    st.session_state[f"ws_src_chk_{doc_id}"] = True
                    st.session_state[f"src_chk_{doc_id}"] = True
                    st.success("Loaded **machine_learning_notes.txt**!")
                    st.rerun()
                except DocumentProcessingError as exc:
                    st.error(str(exc))

    st.divider()
    docs = db.get_user_documents(user["id"], include_text=False)
    st.markdown(f"#### Saved Documents ({len(docs)})")

    if not docs:
        st.info("No documents uploaded yet. Upload a PDF or TXT file above to inspect its extracted content.")
        return

    doc_options = {d["id"]: f"{d['filename']} ({d['word_count']:,} words · {d['file_type'].upper()})" for d in docs}
    default_id = st.session_state.get("selected_doc_id")
    if default_id not in doc_options:
        default_id = docs[0]["id"]

    selected_id = st.selectbox(
        "Select a document to view extracted text",
        options=list(doc_options.keys()),
        index=list(doc_options.keys()).index(default_id),
        format_func=lambda i: doc_options[i],
        key="doc_selector",
    )
    st.session_state["selected_doc_id"] = selected_id
    doc = db.get_document(user["id"], selected_id)
    if not doc:
        st.error("Selected document could not be loaded.")
        return

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("File Type", doc["file_type"].upper())
    m2.metric("Word Count", f"{doc['word_count']:,}")
    m3.metric("Characters", f"{doc['char_count']:,}")
    m4.metric("Pages", str(doc["page_count"]) if doc["page_count"] else "N/A")

    a1, a2, a3, a4 = st.columns([1.3, 1.3, 1.3, 0.9])
    with a1:
        if st.button(
            "Open in AI Workspace",
            type="primary",
            use_container_width=True,
            key="btn_doc_to_workspace",
        ):
            cur_sel = list(st.session_state.get("selected_source_ids") or [])
            if doc["id"] not in cur_sel:
                cur_sel.append(doc["id"])
            st.session_state["selected_source_ids"] = cur_sel
            st.session_state["selected_doc_id"] = doc["id"]
            st.session_state[f"ws_src_chk_{doc['id']}"] = True
            st.session_state.pop("active_studio_artifact", None)
            st.session_state["page"] = "workspace"
            st.rerun()
    with a2:
        if st.button(
            "Generate Quiz from This Document",
            use_container_width=True,
            key="btn_doc_to_gen",
        ):
            st.session_state["selected_doc_id"] = doc["id"]
            st.session_state["page"] = "generate"
            st.rerun()
    with a3:
        st.download_button(
            "Download Extracted Text (.txt)",
            data=doc["extracted_text"].encode("utf-8"),
            file_name=f"{doc['filename']}_extracted.txt",
            mime="text/plain",
            use_container_width=True,
        )
    with a4:
        if st.button("Delete Document", use_container_width=True, key=f"del_doc_{doc['id']}"):
            db.delete_document(user["id"], doc["id"])
            st.session_state.pop("selected_doc_id", None)
            st.session_state["selected_source_ids"] = [
                x for x in (st.session_state.get("selected_source_ids") or []) if x != doc["id"]
            ]
            st.session_state.pop(f"ws_src_chk_{doc['id']}", None)
            st.toast("Document deleted.")
            st.rerun()

    st.markdown("##### Extracted Content Preview")
    search_term = st.text_input(
        "Filter lines by keyword (optional)",
        placeholder="Type a keyword to inspect matching excerpts…",
        key="doc_search_filter",
    )
    display_text = doc["extracted_text"]
    if search_term.strip():
        needle = search_term.strip().lower()
        matches = [line for line in display_text.splitlines() if needle in line.lower()]
        if matches:
            display_text = "\n\n".join(matches)
            st.caption(f"Showing {len(matches)} matching line(s) for '{search_term.strip()}'.")
        else:
            st.warning(f"No lines matched '{search_term.strip()}'.")

    st.markdown(
        f'<div class="extracted-box">{html.escape(display_text)}</div>',
        unsafe_allow_html=True,
    )
