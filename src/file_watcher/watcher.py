import threading
import time
from datetime import datetime
from pathlib import Path

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

from ..database.ingest_document import (
    ingest_document,
    calculate_file_hash
)

from ..database.connection import get_connection
from ..database.repository import (
    delete_document,
    delete_document_by_path,
    find_document_by_hash,
    find_document_by_path,
    get_all_documents,
    update_document_path,
)


SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".docx",
    ".txt",
    ".md"
}

DEBOUNCE_SECONDS = 1.0


class DocumentEventHandler(FileSystemEventHandler):

    def __init__(self, watched_folder):
        super().__init__()
        self.watched_folder = Path(watched_folder).resolve()
        self.last_event_times = {}      

    def _is_supported_file(self, file_path):
        return (
            Path(file_path).suffix.lower()
            in SUPPORTED_EXTENSIONS
        )

    def _is_inside_watched_folder(self, file_path):
        try:
            Path(file_path).resolve().relative_to(
                self.watched_folder
            )
            return True
        except ValueError:
            return False

    def _is_file_ready(self, file_path, retries=5, delay=0.5):
        path = Path(file_path)

        for _ in range(retries):
            if not path.exists() or not path.is_file():
                return False

            try:
                if path.stat().st_size == 0:
                    time.sleep(delay)
                    continue

                with open(path, "rb") as file:
                    file.read(1)

                return True

            except (PermissionError, OSError):
                time.sleep(delay)

        return False

    def _should_process(self, file_path):
        now = time.time()
        key = str(Path(file_path).resolve())

        last_event = self.last_event_times.get(key)

        if (
            last_event is not None
            and now - last_event < DEBOUNCE_SECONDS
        ):
            return False

        self.last_event_times[key] = now
        return True

    def _delete_document(self, document_id):
        delete_document(document_id)

    def index_file(self, file_path):
        file_path = Path(file_path)

        if not self._is_file_ready(file_path):
            print(
                f"Skipped {file_path.name}: "
                "file is empty or unavailable."
            )
            return False

        try:
            document_id = ingest_document(
                str(file_path),
                original_filename=file_path.name
            )

            print(
                f"Successfully indexed "
                f"{file_path.name} "
                f"(Document ID: {document_id})"
            )
            return True

        except ValueError as error:
            print(
                f"Skipped {file_path.name}: {error}"
            )
            return False

        except Exception as error:
            print(
                f"Failed to index "
                f"{file_path.name}: {type(error).__name__}: {error}"
            )
            return False

    def sync_modified_file(self, file_path):
        file_path = Path(file_path)

        if not self._is_file_ready(file_path):
            return "skipped"

        try:
            resolved_path = str(file_path.resolve())

            existing_document = find_document_by_path(
                resolved_path
            )

            if existing_document is None:
                print(
                    "No existing database record found. "
                    "Indexing as a new document."
                )

                return "indexed" if self.index_file(file_path) else "skipped"

            new_hash = calculate_file_hash(
                str(file_path)
            )

            if new_hash == existing_document["file_hash"]:
                print(
                    f"No content change detected "
                    f"for {file_path.name}. "
                    "Skipping re-indexing."
                )
                return "unchanged"

            print(
                f"Content changed for "
                f"{file_path.name}. "
                f"Removing old version..."
            )

            self._delete_document(
                existing_document["id"]
            )

            return "updated" if self.index_file(file_path) else "skipped"

        except Exception as error:
            print(
                f"Failed to process modified file "
                f"{file_path.name}: {type(error).__name__}: {error}"
            )
            return "skipped"

    def on_created(self, event):
        if event.is_directory:
            return

        file_path = Path(event.src_path)

        if not self._is_supported_file(file_path):
            return

        if not self._should_process(file_path):
            return

        print(
            f"\nNew document detected: "
            f"{file_path.name}"
        )

        self.index_file(file_path)

    def on_modified(self, event):
        if event.is_directory:
            return

        file_path = Path(event.src_path)

        if not self._is_supported_file(file_path):
            return

        if not self._should_process(file_path):
            return

        print(
            f"\nDocument modified: "
            f"{file_path.name}"
        )

        self.sync_modified_file(file_path)

    def on_deleted(self, event):
        if event.is_directory:
            return

        file_path = Path(event.src_path)

        if not self._is_supported_file(file_path):
            return

        print(
            f"\nDocument deleted: "
            f"{file_path.name}"
        )

        try:
            resolved_path = str(file_path.resolve())

            deleted_document = delete_document_by_path(
                resolved_path
            )

            if deleted_document is None:
                print(
                    f"No database record found for "
                    f"{file_path.name}. Nothing to remove."
                )
                return

            print(
                f"Removed "
                f"{deleted_document['filename']} "
                f"from Morrow "
                f"(Document ID: "
                f"{deleted_document['id']})"
            )

        except Exception as error:
            print(
                f"Failed to remove deleted document "
                f"{file_path.name}: {error}"
            )

    def on_moved(self, event):
        if event.is_directory:
            return

        source_path = Path(event.src_path)
        destination_path = Path(event.dest_path)

        source_inside = self._is_inside_watched_folder(source_path)
        destination_inside = self._is_inside_watched_folder(destination_path)

        # File moved from outside into the watched folder.
        # This is normally handled as a creation event, but
        # keeping this case here makes the handler robust.
        if not source_inside and destination_inside:

            if not self._is_supported_file(destination_path):
                return

            if not self._should_process(destination_path):
                return

            print(
                f"\nDocument moved into watched folder: "
                f"{destination_path.name}"
            )

            self.index_file(destination_path)
            return

        # File moved from the watched folder to somewhere else.
        if source_inside and not destination_inside:

            if not self._is_supported_file(source_path):
                return

            print(
                f"\nDocument moved out of watched folder: "
                f"{source_path.name}"
            )

            try:
                resolved_source = str(source_path.resolve())

                deleted_document = delete_document_by_path(
                    resolved_source
                )

                if deleted_document is None:
                    print(
                        f"No database record found for "
                        f"{source_path.name}. Nothing to remove."
                    )
                    return

                print(
                    f"Removed "
                    f"{deleted_document['filename']} "
                    f"from Morrow because it left the watched folder "
                    f"(Document ID: "
                    f"{deleted_document['id']})"
                )

            except Exception as error:
                print(
                    f"Failed to remove moved document "
                    f"{source_path.name}: {error}"
                )

            return

        # File moved from one location to another inside
        # the watched folder.
        if source_inside and destination_inside:

            if not self._is_supported_file(source_path):
                return

            if not self._is_supported_file(destination_path):
                print(
                    f"\nDocument moved to unsupported format: "
                    f"{destination_path.name}"
                )

                try:
                    deleted_document = delete_document_by_path(
                        str(source_path.resolve())
                    )

                    if deleted_document is not None:
                        print(
                            f"Removed "
                            f"{deleted_document['filename']} "
                            f"from Morrow."
                        )

                except Exception as error:
                    print(
                        f"Failed to remove moved document "
                        f"{source_path.name}: {error}"
                    )

                return

            print(
                f"\nDocument moved: "
                f"{source_path.name} → "
                f"{destination_path.name}"
            )

            try:
                resolved_source = str(source_path.resolve())
                resolved_destination = str(
                    destination_path.resolve()
                )

                existing_document = find_document_by_path(
                    resolved_source
                )

                if existing_document is None:
                    print(
                        f"No database record found for "
                        f"{source_path.name}. "
                        f"Indexing destination as a new document."
                    )

                    self.index_file(destination_path)
                    return

                existing_destination = find_document_by_path(
                    resolved_destination
                )

                if existing_destination is not None:
                    print(
                        f"Destination already has a database record: "
                        f"{destination_path.name}"
                    )

                    print(
                        f"Removing old source record: "
                        f"{source_path.name}"
                    )

                    delete_document_by_path(
                        resolved_source
                    )

                    return

                update_document_path(
                    document_id=existing_document["id"],
                    file_path=resolved_destination,
                    filename=destination_path.name
                )

                print(
                    f"Updated Morrow path: "
                    f"{source_path.name} → "
                    f"{destination_path.name} "
                    f"(Document ID: "
                    f"{existing_document['id']})"
                )

            except Exception as error:
                print(
                    f"Failed to process moved document "
                    f"{source_path.name}: {error}"
                )


def initial_scan(folder_path, event_handler):
    folder = Path(folder_path).resolve()

    print("\nPerforming initial folder scan...")

    files_found = 0
    files_indexed = 0
    files_updated = 0
    files_removed = 0
    paths_updated = 0
    disk_paths = set()

    for file_path in folder.iterdir():

        if not file_path.is_file():
            continue

        if not event_handler._is_supported_file(file_path):
            continue

        files_found += 1

        resolved_path = str(file_path.resolve())
        disk_paths.add(resolved_path)

        # First check whether this exact path is already known.
        existing_document = find_document_by_path(
            resolved_path
        )

        if existing_document is not None:
            if event_handler.sync_modified_file(file_path) == "updated":
                files_updated += 1
            continue

        # If the path is unknown, check whether the
        # same file content was previously indexed.
        try:
            file_hash = calculate_file_hash(
                str(file_path)
            )

            existing_by_hash = find_document_by_hash(
                file_hash
            )

            if existing_by_hash is not None:
                update_document_path(
                    document_id=existing_by_hash["id"],
                    file_path=resolved_path,
                    filename=file_path.name
                )

                print(
                    f"Updated existing record: "
                    f"{file_path.name} "
                    f"(Document ID: "
                    f"{existing_by_hash['id']})"
                )

                paths_updated += 1
                continue

        except Exception as error:
            print(
                f"Failed to check existing hash "
                f"for {file_path.name}: {type(error).__name__}: {error}"
            )
            continue

        # No path match and no hash match:
        # this is genuinely a new document.
        print(
            f"Found unindexed document: "
            f"{file_path.name}"
        )

        if event_handler.index_file(file_path):
            files_indexed += 1

    # Prune DB records belonging directly to this folder that no longer exist on disk.
    for document in get_all_documents():
        doc_path = Path(document["file_path"]).resolve()
        if doc_path.parent == folder and str(doc_path) not in disk_paths:
            try:
                removed_name = delete_document(document["id"])
                if removed_name:
                    print(
                        f"Removed missing watched document: "
                        f"{removed_name} (Document ID: {document['id']})"
                    )
                    files_removed += 1
            except Exception as error:
                print(
                    f"Failed to prune deleted document "
                    f"{document['filename']}: {type(error).__name__}: {error}"
                )

    print(
        f"Initial scan complete: "
        f"{files_found} supported files found, "
        f"{files_indexed} indexed, "
        f"{files_updated} updated, "
        f"{files_removed} removed, "
        f"{paths_updated} existing paths updated."
    )

    return {
        "files_found": files_found,
        "files_indexed": files_indexed,
        "files_updated": files_updated,
        "files_removed": files_removed,
        "paths_updated": paths_updated,
    }


class WatcherManager:
    """Manages a background watchdog Observer and scan state for the UI."""

    def __init__(self, folder_path):
        self.folder_path = Path(folder_path).resolve()
        self._lock = threading.Lock()
        self.observer = None
        self.event_handler = None
        self.last_scan_summary = None
        self.last_scan_time = None

    def is_running(self):
        return self.observer is not None and self.observer.is_alive()

    def _ensure_folder(self):
        if not self.folder_path.exists() or not self.folder_path.is_dir():
            raise ValueError(
                f"Folder does not exist or is not a directory: {self.folder_path}"
            )

    def set_folder(self, new_folder_path):
        if not str(new_folder_path).strip():
            raise ValueError("Please enter or select a valid folder path.")

        resolved = Path(new_folder_path).expanduser().resolve()
        if not resolved.exists() or not resolved.is_dir():
            raise ValueError(
                f"Folder does not exist or is not a directory: {resolved}"
            )

        with self._lock:
            if self.is_running():
                self.observer.stop()
                self.observer.join(timeout=5)
                self.observer = None

            self.folder_path = resolved
            self.event_handler = None
            self.last_scan_summary = None
            self.last_scan_time = None

    def rescan(self):
        with self._lock:
            self._ensure_folder()
            handler = self.event_handler or DocumentEventHandler(self.folder_path)
            summary = initial_scan(self.folder_path, handler)
            self.last_scan_summary = summary
            self.last_scan_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            return summary

    def start(self):
        with self._lock:
            if self.is_running():
                return
            self._ensure_folder()
            self.event_handler = DocumentEventHandler(self.folder_path)
            self.last_scan_summary = initial_scan(
                self.folder_path,
                self.event_handler
            )
            self.last_scan_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.observer = Observer()
            self.observer.schedule(
                self.event_handler,
                str(self.folder_path),
                recursive=False
            )
            self.observer.start()

    def stop(self):
        with self._lock:
            if self.observer is not None:
                self.observer.stop()
                self.observer.join(timeout=5)
                self.observer = None


def start_watcher(folder_path):
    folder = Path(folder_path)

    if not folder.exists():
        folder.mkdir(
            parents=True,
            exist_ok=True
        )

    if not folder.is_dir():
        raise ValueError(
            f"Watcher path is not a directory: {folder}"
        )

    event_handler = DocumentEventHandler(folder)

    # First synchronize files that already exist.
    initial_scan(
        folder,
        event_handler
    )

    observer = Observer()

    observer.schedule(
        event_handler,
        str(folder),
        recursive=False
    )

    observer.start()

    print("\n" + "=" * 60)
    print("MORROW DOCUMENT WATCHER")
    print("=" * 60)
    print(f"Watching: {folder.resolve()}")
    print(
        "Supported: "
        ".pdf, .docx, .txt, .md"
    )
    print(
        f"Debounce: "
        f"{DEBOUNCE_SECONDS} seconds"
    )
    print("\nWaiting for document changes...")
    print("Press Ctrl+C to stop.")

    try:
        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        print("\nStopping watcher...")
        observer.stop()

    observer.join()

    print("Watcher stopped.")


if __name__ == "__main__":
    documents_folder = (
        Path(__file__).resolve().parents[2]
        / "documents"
    )

    start_watcher(documents_folder)