import threading

MODEL_NAME = "all-MiniLM-L6-v2"

_embedder_instance = None
_embedder_lock = threading.Lock()


class Embedder:

    def __init__(self, allow_download=True):
        from sentence_transformers import SentenceTransformer

        try:
            self.model = SentenceTransformer(
                MODEL_NAME,
                local_files_only=True
            )
        except Exception:
            if not allow_download:
                raise
            # Only download on first run if the model is not cached locally yet.
            self.model = SentenceTransformer(MODEL_NAME)

    def embed_text(self, text):
        return self.model.encode(
            text,
            convert_to_numpy=True
        )

    def embed_texts(self, texts):
        return self.model.encode(
            texts,
            convert_to_numpy=True
        )


def get_embedder():
    """Return a shared, thread-safe Embedder instance so the model loads once."""
    global _embedder_instance

    if _embedder_instance is None:
        with _embedder_lock:
            if _embedder_instance is None:
                _embedder_instance = Embedder()

    return _embedder_instance
