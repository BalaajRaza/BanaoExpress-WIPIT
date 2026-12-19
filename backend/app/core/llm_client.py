import os
import json
import logging
import shutil
import subprocess
import time
from typing import Dict, Any, List, Optional
import httpx
from app.config import get_settings, OllamaSettings

logger = logging.getLogger("wipit.llm_client")


_last_autostart_attempt: float = 0.0

# The embedding model is only needed in short bursts; unloading it quickly keeps RAM free for the chat model.
EMBED_KEEP_ALIVE = "30s"


def try_start_ollama_daemon(timeout: int = 4) -> bool:
    """Attempt to silently boot 'ollama serve' as a detached background daemon if installed."""
    global _last_autostart_attempt
    now = time.time()
    # Rate limit auto-start attempts to once every 60 seconds
    if now - _last_autostart_attempt < 60.0:
        return False
    _last_autostart_attempt = now

    if not shutil.which("ollama"):
        return False

    logger.info("Ollama is not running. Attempting to start 'ollama serve' in background...")
    try:
        creationflags = 0
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            creationflags |= subprocess.CREATE_NO_WINDOW
        if hasattr(subprocess, "DETACHED_PROCESS"):
            creationflags |= subprocess.DETACHED_PROCESS

        subprocess.Popen(
            ["ollama", "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags
        )

        start = time.time()
        while time.time() - start < timeout:
            try:
                with httpx.Client(timeout=0.5) as client:
                    res = client.get("http://localhost:11434/api/tags")
                    if res.status_code == 200:
                        logger.info("Ollama background service successfully started.")
                        return True
            except Exception:
                pass
            time.sleep(0.3)
    except Exception as e:
        logger.warning(f"Failed to auto-start Ollama: {e}")

    return False


class OllamaClientError(Exception):
    """Base exception for Ollama client interactions."""
    pass


class OllamaConnectionError(OllamaClientError):
    """Raised when Ollama server cannot be reached."""
    pass


class OllamaTimeoutError(OllamaClientError):
    """Raised when Ollama request exceeds timeout limit."""
    pass


class OllamaResponseError(OllamaClientError):
    """Raised when Ollama returns an error status code or malformed output."""
    pass


class OllamaMemoryError(OllamaClientError):
    """The model would not fit in free RAM; loading it could freeze the machine."""


class _SchemaRejected(Exception):
    """This Ollama version could not use the JSON schema (internal: triggers the plain-JSON retry)."""


class OllamaTruncatedError(OllamaResponseError):
    """The model hit the output-token cap; retrying the same request would only repeat it."""


class OllamaClient:
    def __init__(self, settings: Optional[OllamaSettings] = None):
        if settings is None:
            settings = get_settings().ollama
        self.settings = settings
        self.base_url = self.settings.base_url.rstrip("/")
        self.timeout = self.settings.request_timeout_seconds
        self.last_stats: Dict[str, Any] = {}   # Ollama's own timing for the latest call

    def is_alive(self, auto_start: bool = True) -> bool:
        """Check if Ollama server is reachable and running (with optional auto-start)."""
        if os.environ.get("WIPIT_TESTING") == "1":
            return False
        if not self.settings.enabled:
            return False  # cloud-only server: never contact or auto-start a local model

        try:
            with httpx.Client(timeout=0.4) as client:
                res = client.get(f"{self.base_url}/api/tags")
                if res.status_code == 200:
                    return True
        except Exception:
            pass

        # Only attempt to auto-start if target URL is standard local port 11434
        if auto_start and "11434" in self.base_url:
            if try_start_ollama_daemon():
                try:
                    with httpx.Client(timeout=0.5) as client:
                        res = client.get(f"{self.base_url}/api/tags")
                        return res.status_code == 200
                except Exception:
                    return False

        return False

    def _offline_reason(self) -> str:
        if not self.settings.enabled:
            return "Local AI is turned off on this server (cloud AI only)"
        return f"Failed to connect to Ollama at {self.base_url}"

    def list_models(self) -> List[str]:
        """List all models currently installed in Ollama."""
        if not self.settings.enabled:
            return []
        try:
            with httpx.Client(timeout=5.0) as client:
                res = client.get(f"{self.base_url}/api/tags")
                if res.status_code != 200:
                    raise OllamaResponseError(f"Failed to list models: {res.text}")
                data = res.json()
                return [m.get("name", "") for m in data.get("models", [])]
        except (httpx.ConnectError, httpx.NetworkError) as e:
            raise OllamaConnectionError(f"Cannot connect to Ollama at {self.base_url}") from e
        except Exception as e:
            raise OllamaClientError(f"Error listing models: {e}") from e

    # ------------------------------------------------------------------ memory safety
    def _installed_size_gb(self, model: str) -> Optional[float]:
        try:
            with httpx.Client(timeout=2.0) as client:
                res = client.get(f"{self.base_url}/api/tags")
                for m in res.json().get("models", []):
                    if m.get("name") == model or m.get("model") == model:
                        return float(m.get("size", 0)) / 1024 ** 3
        except Exception:
            pass
        return None

    def _is_loaded(self, model: str) -> bool:
        try:
            with httpx.Client(timeout=2.0) as client:
                res = client.get(f"{self.base_url}/api/ps")
                return any(m.get("name") == model or m.get("model") == model for m in res.json().get("models", []))
        except Exception:
            return False

    def check_memory(self, model: str) -> None:
        """
        Refuse to load a model the machine cannot hold, instead of letting Windows page everything out and freeze.
        Skipped when the model is already in memory, when Ollama is remote, or when RAM cannot be measured.
        """
        need_headroom = self.settings.min_free_ram_gb
        if not need_headroom or "localhost" not in self.base_url and "127.0.0.1" not in self.base_url:
            return
        try:
            import psutil
        except ImportError:
            return
        if self._is_loaded(model):
            return
        size = self._installed_size_gb(model)
        if size is None:
            return
        # The weights are memory-mapped from disk, so Windows can keep part of them out of RAM and page them in
        # as needed (slower, but it works: phi4-mini ran with only 1.8 GB free, bottoming out at 0.8 GB). What must
        # really be free is the working memory: the context cache plus headroom for the OS and the app.
        # Measured, not guessed: an earlier guard that demanded room for the whole model refused a model that runs.
        kv_gb = self.settings.num_ctx * 0.00013
        required = kv_gb + need_headroom
        available = psutil.virtual_memory().available / 1024 ** 3
        if available < required:
            raise OllamaMemoryError(
                f"not enough free memory to run {model}: {available:.1f} GB is free and at least {required:.1f} GB is needed "
                f"(the model itself is {size:.1f} GB). Close other programs, or choose a smaller model"
            )

    # ------------------------------------------------------------------ generation
    @staticmethod
    def _thinking_toggle(model: str) -> bool:
        """Hybrid reasoning models (Qwen3 and similar) think by default, which is far too slow on a CPU."""
        name = model.lower()
        return name.startswith("qwen3") and "instruct" not in name and "thinking" not in name

    def generate(
        self,
        prompt: str,
        system: Optional[str] = None,
        model: Optional[str] = None,
        format_json: bool = False,
        temperature: float = 0.1,
        max_retries: int = 1,
        max_tokens: Optional[int] = None,
        raise_on_truncation: bool = False,
        json_schema: Optional[Dict[str, Any]] = None,
        on_progress: Optional[Any] = None,
    ) -> str:
        """
        Generate completion text from Ollama.

        The answer is streamed. `request_timeout_seconds` is the longest the model may stay silent, and
        `max_total_seconds` caps the whole call, so a slow model that keeps writing is never cut off early
        and a stuck one is never waited on forever. `json_schema` constrains the shape of the output
        (falling back to plain JSON mode if this Ollama version rejects the schema).
        """
        if not self.is_alive(auto_start=False):
            raise OllamaConnectionError(self._offline_reason())
        target_model = model or self.settings.chat_model
        self.check_memory(target_model)

        options: Dict[str, Any] = {"temperature": temperature, "num_ctx": self.settings.num_ctx}
        if self.settings.num_thread:
            options["num_thread"] = int(self.settings.num_thread)
        if max_tokens:
            options["num_predict"] = int(max_tokens)
        payload: Dict[str, Any] = {
            "model": target_model,
            "prompt": prompt,
            "stream": True,
            "keep_alive": self.settings.keep_alive,
            "options": options,
        }
        if system:
            payload["system"] = system
        if self._thinking_toggle(target_model):
            payload["think"] = False
        if json_schema:
            payload["format"] = json_schema
        elif format_json:
            payload["format"] = "json"

        last_error: Optional[Exception] = None
        tries = 0
        while tries <= max_retries:
            tries += 1
            try:
                return self._stream_once(payload, raise_on_truncation, on_progress)
            except OllamaTruncatedError:
                raise
            except _SchemaRejected:
                # Not the model's fault and not a real attempt: switch to plain JSON mode and go again.
                logger.info("Ollama rejected the JSON schema; retrying in plain JSON mode")
                payload["format"] = "json"
                tries -= 1
            except OllamaClientError as e:
                last_error = e
                if isinstance(e, (OllamaMemoryError, OllamaTimeoutError)):
                    raise
            except httpx.TimeoutException:
                last_error = OllamaTimeoutError(
                    f"Ollama produced no output for {self.timeout:.0f}s (the model is stalled or the machine is overloaded)"
                )
            except (httpx.ConnectError, httpx.NetworkError):
                last_error = OllamaConnectionError(
                    f"Failed to connect to Ollama server at {self.base_url}. Ensure 'ollama serve' is running."
                )
            except Exception as e:
                last_error = OllamaClientError(f"Ollama request error: {e}")

        raise last_error or OllamaClientError("Generation failed")

    def _stream_once(self, payload: Dict[str, Any], raise_on_truncation: bool, on_progress: Optional[Any]) -> str:
        timeout = httpx.Timeout(connect=5.0, read=self.timeout, write=30.0, pool=5.0)
        started = time.monotonic()
        parts: List[str] = []
        final: Dict[str, Any] = {}
        with httpx.Client(timeout=timeout) as client:
            with client.stream("POST", f"{self.base_url}/api/generate", json=payload) as res:
                if res.status_code != 200:
                    body = res.read().decode("utf-8", "replace")
                    if res.status_code == 400 and isinstance(payload.get("format"), dict):
                        raise _SchemaRejected(body)
                    raise OllamaResponseError(f"Ollama returned HTTP {res.status_code}: {body}")
                for line in res.iter_lines():
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                    except ValueError:
                        continue
                    if chunk.get("error"):
                        raise OllamaResponseError(f"Ollama error: {chunk['error']}")
                    parts.append(chunk.get("response", ""))
                    if on_progress:
                        try:
                            on_progress(len(parts))
                        except Exception:
                            pass
                    if chunk.get("done"):
                        final = chunk
                        break
                    if time.monotonic() - started > self.settings.max_total_seconds:
                        raise OllamaTimeoutError(
                            f"Ollama was still writing after {self.settings.max_total_seconds:.0f}s, so the call was stopped"
                        )
        ns = 1e9
        self.last_stats = {
            "load_s": round(final.get("load_duration", 0) / ns, 1),
            "prompt_tokens": final.get("prompt_eval_count"),
            "prompt_s": round(final.get("prompt_eval_duration", 0) / ns, 1),
            "output_tokens": final.get("eval_count"),
            "output_s": round(final.get("eval_duration", 0) / ns, 1),
            "total_s": round(final.get("total_duration", 0) / ns, 1),
        }
        if not final:
            # The connection closed before Ollama's closing message: what we have is a fragment, not an answer.
            raise OllamaResponseError("Ollama stopped sending before the answer was complete")
        if raise_on_truncation and final.get("done_reason") == "length":
            # Output hit the token cap: the JSON is incomplete, so don't pretend it's usable.
            raise OllamaTruncatedError(
                f"output truncated at {final.get('eval_count')} tokens (model too verbose for this input)"
            )
        return "".join(parts).strip()

    def get_embedding(
        self,
        text: str,
        model: Optional[str] = None
    ) -> List[float]:
        """
        Generate dense vector embedding for input text.
        Compatible with /api/embeddings and /api/embed endpoints.
        """
        if not self.is_alive(auto_start=False):
            raise OllamaConnectionError(self._offline_reason())
        target_model = model or self.settings.embed_model
        payload = {
            "model": target_model,
            "prompt": text,
            "keep_alive": EMBED_KEEP_ALIVE,
        }

        try:
            with httpx.Client(timeout=self.timeout) as client:
                res = client.post(
                    f"{self.base_url}/api/embeddings",
                    json=payload
                )
                if res.status_code == 200:
                    data = res.json()
                    embedding = data.get("embedding", [])
                    if embedding:
                        return embedding
                
                # Fallback to newer /api/embed format if /api/embeddings fails
                embed_payload = {
                    "model": target_model,
                    "input": text,
                    "keep_alive": EMBED_KEEP_ALIVE,
                }
                res2 = client.post(f"{self.base_url}/api/embed", json=embed_payload)
                if res2.status_code == 200:
                    data2 = res2.json()
                    embeddings = data2.get("embeddings", [])
                    if embeddings and len(embeddings) > 0:
                        return embeddings[0]

                raise OllamaResponseError(
                    f"Ollama embedding failed ({res.status_code}): {res.text}"
                )
        except httpx.TimeoutException as e:
            raise OllamaTimeoutError(f"Ollama embedding timed out after {self.timeout}s") from e
        except (httpx.ConnectError, httpx.NetworkError) as e:
            raise OllamaConnectionError(
                f"Failed to connect to Ollama at {self.base_url}"
            ) from e
        except Exception as e:
            raise OllamaClientError(f"Error generating embedding: {e}") from e

    def get_embeddings_batch(
        self,
        texts: List[str],
        model: Optional[str] = None
    ) -> List[List[float]]:
        """
        Generate dense vector embeddings for a batch of texts.
        Uses Ollama's /api/embed array input, with individual fallback.
        """
        if not texts:
            return []

        if not self.is_alive(auto_start=False):
            raise OllamaConnectionError(self._offline_reason())

        target_model = model or self.settings.embed_model

        try:
            with httpx.Client(timeout=self.timeout) as client:
                res = client.post(
                    f"{self.base_url}/api/embed",
                    json={"model": target_model, "input": texts, "keep_alive": EMBED_KEEP_ALIVE}
                )
                if res.status_code == 200:
                    data = res.json()
                    embeddings = data.get("embeddings", [])
                    if len(embeddings) == len(texts):
                        return embeddings

                return [self.get_embedding(t, model=target_model) for t in texts]
        except Exception:
            return [self.get_embedding(t, model=target_model) for t in texts]

