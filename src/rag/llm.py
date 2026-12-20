import requests


OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen3.5:4b"


class OllamaGenerationError(RuntimeError):
    """A local model request did not produce a usable answer."""


def generate_response(prompt):
    try:
        response = requests.post(
            OLLAMA_URL,
            json={
                "model": MODEL_NAME,
                "prompt": prompt,
                "stream": False,
                "think": False,
                "options": {
                    "num_ctx": 4096,
                    "num_batch": 128,
                    "num_predict": 384,
                    "temperature": 0.2,
                },
            },
            # CPU inference can take several minutes for a full retrieval context.
            timeout=(5, 300),
        )
        response.raise_for_status()
        data = response.json()
    except requests.Timeout as error:
        raise OllamaGenerationError("Ollama timed out. Wait for the local model to finish loading and try again.") from error
    except requests.ConnectionError as error:
        raise OllamaGenerationError("Start Ollama on this PC and try again.") from error
    except requests.HTTPError as error:
        if response.status_code == 404:
            message = f"Ollama could not find {MODEL_NAME}. Install the model and try again."
        elif response.status_code >= 500:
            message = f"Ollama could not run {MODEL_NAME}. Check the Ollama log for runner or memory errors."
        else:
            message = f"Ollama rejected the request (HTTP {response.status_code})."
        raise OllamaGenerationError(message) from error
    except (ValueError, requests.RequestException) as error:
        raise OllamaGenerationError("Ollama returned an unreadable response. Check its local log and try again.") from error

    if not isinstance(data, dict) or data.get("model") != MODEL_NAME:
        raise OllamaGenerationError(f"Ollama did not confirm that {MODEL_NAME} answered this request.")
    if data.get("done_reason") == "length":
        raise OllamaGenerationError("The answer reached its length limit. Try a narrower question.")
    answer = data.get("response")
    if not data.get("done") or not isinstance(answer, str) or not answer.strip():
        raise OllamaGenerationError("Ollama did not return a final answer. Try again.")
    return answer.strip()
