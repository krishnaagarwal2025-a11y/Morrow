import os
import re
import tempfile
from html import escape
from pathlib import Path

import streamlit as st

from src.database.ingest_document import ingest_document
from src.database.repository import (
    get_all_documents,
    delete_document
)
from src.file_watcher.watcher import WatcherManager
from src.rag.llm import OllamaGenerationError
from src.rag.rag_pipeline import RAGPipeline
from src.ui.branding import load_editorial_styles


# ==================================================
# CACHED RAG PIPELINE
# ==================================================

@st.cache_resource
def get_rag_pipeline():
    return RAGPipeline(
        top_k=5,
        min_similarity=0.2554
    )


@st.cache_resource
def get_watcher_manager():
    documents_folder = Path(__file__).resolve().parents[2] / "documents"
    return WatcherManager(documents_folder)


def list_subfolders(folder_path):
    try:
        return sorted(
            [
                entry
                for entry in Path(folder_path).iterdir()
                if entry.is_dir() and not entry.name.startswith(".")
            ],
            key=lambda p: p.name.lower()
        )
    except OSError:
        return []


def apply_watched_folder(watcher, target_path):
    cleaned = str(target_path).strip().strip('"').strip("'")
    watcher.set_folder(cleaned)
    new_path = str(watcher.folder_path)
    st.session_state["pending_watcher_folder"] = new_path
    st.session_state["browse_current_dir"] = new_path
    st.session_state["show_folder_browser"] = False
    st.session_state["watcher_notice"] = (
        "info",
        f"Watched folder updated to: {watcher.folder_path}"
    )
    st.rerun()


def render_answer(result):
    sources = result["sources"]

    def link_citation(match):
        number = int(match[1])
        label = match[0]
        if number > len(sources):
            return label
        return f"[{label}](#morrow-source-{number})"

    answer = re.sub(r"\[Source ([1-9]\d{0,3})\]", link_citation, result["answer"])
    st.markdown(answer)
    if not sources:
        st.caption("No supporting sources were found.")
        return

    st.subheader("Sources")
    for number, source in enumerate(sources, start=1):
        filename = escape(source["filename"])
        page = source["page_number"]
        location = f"Page {page}" if page is not None else "Page unknown"
        excerpt = escape(source.get("excerpt") or "The passage is unavailable.")
        score = source.get("rrf_score")
        metadata = [f"Chunk {source['chunk_id']}"]
        if score is not None:
            metadata.append(f"RRF {score:.6f}")
        for key in ("vector_rank", "keyword_rank"):
            rank = source.get(key)
            if rank is not None:
                metadata.append(f"{key.replace('_', ' ').capitalize()} {rank}")
        st.html(
            f'<details class="morrow-citation"><summary>'
            f'<span>Source {number}</span> {filename} <small>{escape(location)}</small>'
            f'</summary><blockquote id="morrow-source-{number}" tabindex="-1">{excerpt}</blockquote>'
            f'<p class="morrow-citation-meta">{escape(" · ".join(metadata))}</p></details>'
        )


st.set_page_config(layout="wide")
load_editorial_styles()
st.html(Path(__file__).with_name("workspace.html"))

with st.container(key="morrow_intro"):
    st.page_link("src/ui/home.py", label="Back to Morrow home")
    st.caption("LOCAL DOCUMENT SEARCH")
    st.title("Morrow workspace")
    st.write("Ask your files a question and check the passages behind the answer.")

question_column, intake_column = st.columns([3, 2], gap="medium")
with question_column, st.container(key="morrow_question", border=True):
    st.header("Ask Morrow")
    with st.form("ask_morrow", border=False):
        question = st.text_input(
            "Question about your indexed documents",
            placeholder="When does the pilot end?",
        )
        submitted = st.form_submit_button("Ask Morrow", type="primary")

    if submitted:
        st.session_state.pop("workspace_answer", None)
        if not question.strip():
            st.warning("Please enter a question.")
        else:
            try:
                with st.spinner("Searching your files and generating an answer…"):
                    result = get_rag_pipeline().answer(question.strip())
                st.session_state["workspace_answer"] = (question.strip(), result)
            except OllamaGenerationError as error:
                st.error(str(error))
            except Exception:
                st.error("Could not generate an answer. Check the local database, embedding model, and Ollama, then try again.")

    if "workspace_answer" in st.session_state:
        answered_question, result = st.session_state["workspace_answer"]
        with st.container(key="morrow_answer", border=True):
            st.subheader("Answer")
            st.text(answered_question)
            render_answer(result)

            if "retrieved_context" in result:
                with st.expander("Retrieved context"):
                    st.text(result["retrieved_context"])

with intake_column, st.container(key="morrow_intake", border=True):
    st.header("Add a document")
    st.caption("PDF, Word, Markdown, or plain text")
    if "upload_notice" in st.session_state:
        st.success(st.session_state.pop("upload_notice"))

    uploaded_file = st.file_uploader(
        "Upload a document",
        type=["pdf", "docx", "txt", "md"]
    )


    if uploaded_file is not None:

        st.success(
            f"File selected: {uploaded_file.name}"
        )

        st.write(
            f"File size: {uploaded_file.size:,} bytes"
        )

        if st.button("Index Document", width="stretch"):

            try:

                # Preserve original file extension
                suffix = Path(
                    uploaded_file.name
                ).suffix

                # Create temporary file
                with tempfile.NamedTemporaryFile(
                    delete=False,
                    suffix=suffix
                ) as temp_file:

                    temp_file.write(
                        uploaded_file.getbuffer()
                    )

                    temp_path = temp_file.name

                # Index document
                try:
                    with st.spinner(
                        "Indexing document..."
                    ):

                        document_id = ingest_document(
                            temp_path,
                            original_filename=uploaded_file.name
                        )
                finally:
                    Path(temp_path).unlink(missing_ok=True)

                st.session_state["upload_notice"] = f"Document indexed. ID {document_id}."

                # Refresh page so document list updates
                st.rerun()

            except ValueError as error:

                # Duplicate document
                st.warning(
                    f"⚠️ {error}"
                )

            except Exception:
                st.error("Could not index the document. Check the file and your local database and embedding setup.")

with st.container(key="morrow_library", border=True):
    st.header("Indexed Documents")
    if "library_notice" in st.session_state:
        level, message = st.session_state.pop("library_notice")
        getattr(st, level)(message)

    try:

        with st.spinner("Loading the local document index…"):
            documents = get_all_documents(connect_timeout=4)

        if not documents:

            st.info(
                "No documents have been indexed yet."
            )

        else:

            for document in documents:

                document_id = document["id"]
                filename = document["filename"]
                file_type = document["file_type"]
                created_at = document["created_at"]
                chunk_count = document.get("chunk_count", 0)

                with st.container(key=f"morrow_document_{document_id}"):

                    col1, col2 = st.columns(
                        [4, 1]
                    )

                    with col1:

                        st.text(filename)

                        st.caption(
                            f"Type: {file_type}  |  "
                            f"Chunks: {chunk_count}  |  "
                            f"Document ID: {document_id}  |  "
                            f"Indexed: {created_at}"
                        )

                    with col2:

                        delete_key = (
                            f"delete_{document_id}"
                        )

                        if st.button(
                            "Delete",
                            key=delete_key
                        ):

                            st.session_state[
                                f"confirm_delete_{document_id}"
                            ] = True

                    # ------------------------------------------
                    # Delete confirmation
                    # ------------------------------------------

                    if st.session_state.get(
                        f"confirm_delete_{document_id}",
                        False
                    ):

                        st.warning(
                            f"Are you sure you want to remove "
                            f"{filename} from Morrow?"
                        )

                        confirm_col1, confirm_col2 = st.columns(
                            2
                        )

                        with confirm_col1:

                            if st.button(
                                "Yes, delete",
                                key=f"confirm_{document_id}"
                            ):

                                try:

                                    deleted_filename = (
                                        delete_document(
                                            document_id
                                        )
                                    )

                                    if deleted_filename:

                                        st.session_state["library_notice"] = (
                                            "success", f"Removed {deleted_filename} from the index."
                                        )

                                    else:

                                        st.session_state["library_notice"] = (
                                            "warning", "Document was not found."
                                        )

                                    st.session_state[
                                        f"confirm_delete_{document_id}"
                                    ] = False

                                    st.rerun()

                                except Exception:
                                    st.error("Could not remove the document from the local index.")

                        with confirm_col2:

                            if st.button(
                                "Cancel",
                                key=f"cancel_{document_id}"
                            ):

                                st.session_state[
                                    f"confirm_delete_{document_id}"
                                ] = False

                                st.rerun()

    except Exception:
        st.error("The local document index is unavailable. Check PostgreSQL and the Morrow database setup, then try again.")
        st.button("Retry library", key="retry_library")

with st.container(key="morrow_watcher", border=True):
    st.header("Folder Watcher")

    watcher = get_watcher_manager()
    is_watching = watcher.is_running()

    if "pending_watcher_folder" in st.session_state:
        st.session_state["watcher_folder_input"] = st.session_state.pop(
            "pending_watcher_folder"
        )
    elif "watcher_folder_input" not in st.session_state:
        st.session_state["watcher_folder_input"] = str(watcher.folder_path)

    path_col, browse_col, apply_col = st.columns([4, 1, 1], vertical_alignment="bottom")

    with path_col:
        folder_input = st.text_input(
            "Folder to watch",
            key="watcher_folder_input"
        )

    with browse_col:
        if st.button("Browse..."):
            st.session_state["show_folder_browser"] = not st.session_state.get(
                "show_folder_browser",
                False
            )
            st.session_state.setdefault(
                "browse_current_dir",
                str(watcher.folder_path)
            )

    with apply_col:
        if st.button("Set Folder"):
            try:
                apply_watched_folder(watcher, folder_input)
            except Exception as error:
                st.error(f"Invalid folder: {error}")

    if st.session_state.get("show_folder_browser", False):
        current_dir = Path(
            st.session_state.get("browse_current_dir", str(watcher.folder_path))
        )
        if not current_dir.exists() or not current_dir.is_dir():
            current_dir = watcher.folder_path

        with st.container(border=True):
            st.write(f"**Browsing:** `{current_dir}`")

            nav_col1, nav_col2, nav_col3 = st.columns([1, 2, 2])

            with nav_col1:
                if st.button("⬆️ Up", disabled=(current_dir.parent == current_dir)):
                    st.session_state["browse_current_dir"] = str(current_dir.parent)
                    st.rerun()

            with nav_col2:
                drives = os.listdrives() if hasattr(os, "listdrives") else []
                if drives:
                    current_drive = current_dir.anchor
                    drive_index = (
                        drives.index(current_drive)
                        if current_drive in drives
                        else 0
                    )
                    chosen_drive = st.selectbox(
                        "Drive",
                        drives,
                        index=drive_index,
                        label_visibility="collapsed"
                    )
                    if chosen_drive != current_drive:
                        st.session_state["browse_current_dir"] = chosen_drive
                        st.rerun()

            with nav_col3:
                if st.button("✅ Select This Folder"):
                    try:
                        apply_watched_folder(watcher, current_dir)
                    except Exception as error:
                        st.error(f"Invalid folder: {error}")

            subfolders = list_subfolders(current_dir)
            if subfolders:
                sub_col1, sub_col2 = st.columns([4, 1], vertical_alignment="bottom")
                with sub_col1:
                    chosen_sub = st.selectbox(
                        "Subfolders",
                        subfolders,
                        format_func=lambda p: f"📁 {p.name}"
                    )
                with sub_col2:
                    if st.button("Open"):
                        st.session_state["browse_current_dir"] = str(chosen_sub)
                        st.rerun()
            else:
                st.caption("No subfolders in this directory.")

    st.caption(f"Active watched folder: `{watcher.folder_path}`")
    st.write(
        f"Status: {'Running' if is_watching else 'Stopped'}"
    )

    watch_col1, watch_col2 = st.columns(2)

    with watch_col1:
        if is_watching:
            if st.button("Stop Watcher"):
                try:
                    watcher.stop()
                    st.session_state["watcher_notice"] = (
                        "info",
                        "Folder watcher stopped."
                    )
                    st.rerun()
                except Exception as error:
                    st.error(f"Failed to stop watcher: {error}")
        else:
            if st.button("Start Watcher"):
                try:
                    with st.spinner("Starting watcher and scanning folder..."):
                        watcher.start()
                    st.session_state["watcher_notice"] = (
                        "success",
                        "Folder watcher started."
                    )
                    st.rerun()
                except Exception as error:
                    st.error(f"Failed to start watcher: {error}")

    with watch_col2:
        if st.button("Rescan Folder"):
            try:
                with st.spinner("Scanning watched folder..."):
                    watcher.rescan()
                st.session_state["watcher_notice"] = (
                    "success",
                    "Folder rescan complete."
                )
                st.rerun()
            except Exception as error:
                st.error(f"Failed to rescan folder: {error}")

    if "watcher_notice" in st.session_state:
        notice_level, notice_text = st.session_state.pop("watcher_notice")
        getattr(st, notice_level)(notice_text)

    if watcher.last_scan_summary is not None:
        summary = watcher.last_scan_summary
        st.caption(
            f"Last scan ({watcher.last_scan_time}): "
            f"{summary['files_found']} supported found | "
            f"{summary['files_indexed']} newly indexed | "
            f"{summary.get('files_updated', 0)} updated | "
            f"{summary.get('files_removed', 0)} removed | "
            f"{summary['paths_updated']} paths updated"
        )
