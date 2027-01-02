import json
import logging
import re
import threading
from typing import Any, Iterator, Optional

from app.core import ai_writes, concurrency, timings
from app.llm import models_store
from app.llm.config import EAGER_TASKS, TASKS, ModelCantLoad, model_path

logger = logging.getLogger("budget_tracker.llm")

_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL)


def _text_of(message) -> str:
    """The words in one streamed piece: a Message with Text contents, or a dict."""
    if isinstance(message, dict):
        return "".join(b.get("text") or "" for b in message.get("content", []) if isinstance(b, dict))
    return "".join(getattr(c, "text", "") or "" for c in getattr(message, "contents", None) or [])

try:
    import litert_lm  # pyright: ignore[reportMissingImports] - optional, and not installed on GitHub
    _IMPORT_ERROR: Optional[Exception] = None
except Exception as exc:  # pragma: no cover - missing package, or Python < 3.10
    litert_lm = None
    _IMPORT_ERROR = exc
    logger.warning("The AI runtime (litert_lm) couldn't load: %s", exc)

# The screen's words for it: the reason itself is in the log.
AI_RUNTIME_MISSING = "The AI runtime (LiteRT-LM) couldn't load on this computer. The details are in the app's log."


class LLMRouter:
    """Routes an AI task to whichever local model is configured for it
    on the Admin page (app/llm/models_store.py), loading each referenced model's Engine
    once and reusing it for every request. `warm_up()` loads every configured
    model eagerly (call at app startup) so the first real request isn't the
    one that pays the multi-second model-load cost; without it, a model loads
    lazily on its first use."""

    def __init__(self):
        self._engines: dict[str, "litert_lm.Engine"] = {}
        # Whichever backend actually ended up serving each model - not
        # necessarily settings.llm_backend, since a GPU engine that fails at
        # inference time gets swapped for a CPU one for the rest of the
        # process (see _raw_complete's fallback). Exposed via backend_for()
        # so callers (e.g. the benchmark script) can see when that happened.
        self._engine_backend: dict[str, str] = {}
        # Models whose own chat template can't take a system message (one
        # Qwen3 4B build fails with "Failed to apply template" on every call
        # that has one): their instructions go at the start of the question.
        self._no_system: set[str] = set()
        self._lock = threading.Lock()  # guards _locks
        # One model answers one question at a time, but two models don't wait
        # for each other: a training round on a big model doesn't hold up Ask.
        self._locks: dict[int, threading.Lock] = {}

    def ready(self, task: str) -> bool:
        """The features needing this task are on: the runtime, and a model set for it."""
        return litert_lm is not None and self.model_for(task) is not None

    @property
    def available(self) -> bool:
        """Any AI feature is on."""
        return any(self.ready(task) for task in TASKS)

    def reason(self, task: Optional[str] = None) -> Optional[str]:
        if litert_lm is None:
            return AI_RUNTIME_MISSING
        if (self.ready(task) if task else self.available):
            return None
        return "No AI model is set for this yet: add one on the Admin page and choose it for this feature."

    def model_for(self, task: str) -> Optional[str]:
        """The model set for the task on the Admin page, if its file is there."""
        wanted = models_store.task_model(task)
        return wanted if wanted and model_path(wanted).exists() else None

    def unload(self, model_key: str) -> None:
        """Before its file is removed: Windows can't delete a file in use."""
        engine = self._engines.pop(model_key, None)
        self._engine_backend.pop(model_key, None)
        self._no_system.discard(model_key)  # a new file may take one
        if engine is not None:
            try:
                engine.close()
            except Exception:
                logger.exception("Error closing engine for %r", model_key)

    def backend_for(self, model_key: str) -> Optional[str]:
        return self._engine_backend.get(model_key)

    def _create_engine(self, path, backend: str):
        native_backend = litert_lm.Backend.GPU() if backend == "gpu" else litert_lm.Backend.CPU()
        return litert_lm.Engine(str(path), backend=native_backend)

    def _engine_for_model(self, model_key: str, backend: Optional[str] = None):
        """Returns the cached engine for this model, (re)creating it if
        there's none yet or the requested backend differs from whichever one
        is currently cached (the GPU-failed-so-fall-back-to-CPU path)."""
        # Each model's own choice on the Admin page (models_store.runs_on), else LLM_BACKEND.
        backend = backend or models_store.runs_on(model_key)
        if model_key in self._engines and self._engine_backend.get(model_key) == backend:
            return self._engines[model_key]

        path = model_path(model_key)
        if not path.exists():
            raise RuntimeError(f"Model file not found: {path}")
        logger.info("Loading LLM model %r from %s (backend=%s)", model_key, path, backend)
        try:
            engine = self._create_engine(path, backend)
        except Exception as e:
            # GPU engine CREATION failing outright is the easy case to catch
            # here - the harder one (creation succeeds, later send_message()
            # calls fail) is handled per-call in _raw_complete instead, since
            # construction alone can't detect it.
            if backend != "gpu":
                raise ModelCantLoad(model_key, backend, e) from e
            logger.exception("GPU engine creation failed for %r - falling back to CPU", model_key)
            try:
                engine = self._create_engine(path, "cpu")
            except Exception as cpu_error:
                raise ModelCantLoad(model_key, "gpu", cpu_error) from cpu_error
            backend = "cpu"

        old = self._engines.get(model_key)
        if old is not None and old is not engine:
            try:
                old.close()
            except Exception:
                logger.exception("Error closing previous engine for %r", model_key)
        self._engines[model_key] = engine
        self._engine_backend[model_key] = backend
        return engine

    def check_loads(self, model_key: str) -> Optional[str]:
        """Before a model is chosen for a task: start it as the app will run it.
        None when it starts (it stays loaded, so its first use is quick), else
        why not, for the screen. Nothing to check without the runtime."""
        if litert_lm is None:
            return None
        try:
            self._engine_for_model(model_key)
        except ModelCantLoad as e:
            logger.warning("Model %r can't be started: %s", model_key, e.cause)
            return str(e)
        return None

    def warm_up(self) -> None:
        if not self.available:
            logger.warning("LLM features disabled: %s", self.reason())
            return
        for task in EAGER_TASKS:
            model_key = self.model_for(task)
            if not model_key:
                continue
            try:
                self._engine_for_model(model_key)
            except Exception:
                logger.exception("Failed to load model %r for task %r", model_key, task)

    def is_loaded(self, task: str) -> bool:
        """Whether the model backing `task` has already been loaded into
        memory - lets a caller (e.g. the Ask page) show a "loading model"
        state up front instead of the first real question silently taking
        up to a minute."""
        model_key = self.model_for(task)
        return bool(model_key) and model_key in self._engines

    def warm_up_task(self, task: str) -> None:
        """Eagerly load the model for one task on demand, outside the fixed
        EAGER_TASKS set - e.g. triggered from the frontend the moment a user
        opens a chat-style page, rather than waiting for their first message."""
        if not self.ready(task):
            raise RuntimeError(f"LLM features unavailable: {self.reason(task)}")
        model_key = self.model_for(task)
        if not model_key:
            raise ValueError(f"No model configured for task {task!r}")
        self._engine_for_model(model_key)

    def _send_message(self, engine, prompt: str, *, system_message, max_output_tokens: int,
                       enable_thinking: bool, constrained_decoding_config, response_format):
        # Serialize calls per model (engine) - safe without relying on the native
        # lib's concurrency across conversations of one engine - while different
        # models run side by side.
        with self._lock:
            lock = self._locks.setdefault(id(engine), threading.Lock())
        with lock:
            conversation = engine.create_conversation(
                system_message=system_message,
                max_output_tokens=max_output_tokens,
                thinking_config=litert_lm.ThinkingConfig(enable_thinking=enable_thinking),
                constrained_decoding_config=constrained_decoding_config,
            )
            try:
                return conversation.send_message(prompt, response_format=response_format)
            finally:
                conversation.close()

    def _send(self, model_key: str, engine, prompt: str, *, system_message, **rest):
        """One message, with the instructions as a system message, or at the
        start of the question for a model whose template refuses one. Found out
        on its first refusal, then remembered, so it costs one failed try."""
        if system_message and model_key in self._no_system:
            prompt, system_message = f"{system_message}\n\n{prompt}", None
        try:
            return self._send_message(engine, prompt, system_message=system_message, **rest)
        except Exception as e:
            if not system_message or "apply template" not in str(e):
                raise
            logger.warning("Model %r can't take a system message (%s): its instructions go in the question", model_key, e)
            self._no_system.add(model_key)
            return self._send_message(engine, f"{system_message}\n\n{prompt}", system_message=None, **rest)

    def _raw_complete(
        self, task: str, prompt: str, *, system_message: Optional[str], max_output_tokens: int,
        enable_thinking: bool, response_format=None,
    ) -> str:
        if not self.ready(task):
            raise RuntimeError(f"LLM features unavailable: {self.reason(task)}")
        concurrency.before_model(task)
        ai_writes.model_answering()
        model_key = self.model_for(task)
        if not model_key:
            raise ValueError(f"No model configured for task {task!r}")

        if not enable_thinking:
            # Reasoning models (Qwen3) burn their whole token budget on a
            # <think>...</think> block before ever answering unless told not
            # to - ThinkingConfig(enable_thinking=False) alone did NOT
            # suppress it in testing, but Qwen3's documented "/no_think"
            # turn-level directive does. Kept as a system-message suffix so
            # callers don't need to know this is model-specific.
            system_message = f"{system_message}\n/no_think" if system_message else "/no_think"

        constrained_decoding_config = None
        if response_format is not None:
            constrained_decoding_config = litert_lm.ConstrainedDecodingConfig(
                enable=True, provider=litert_lm.LiteRtLmConstraintProviderType.LL_GUIDANCE,
            )

        # Speed and errors on the Admin page: per feature and model.
        with timings.timed("ai", f"{task} · {model_key}"):
            engine = self._engine_for_model(model_key)
            try:
                response = self._send(
                    model_key, engine, prompt, system_message=system_message, max_output_tokens=max_output_tokens,
                    enable_thinking=enable_thinking, constrained_decoding_config=constrained_decoding_config,
                    response_format=response_format,
                )
            except Exception:
                if self._engine_backend.get(model_key) != "gpu":
                    raise
                # The documented GPU failure mode: engine CREATION succeeded but
                # this actual inference call failed outright. Retry once on a
                # fresh CPU engine for this model - _engine_for_model() replaces
                # the cached GPU engine with it, so every later call for this
                # model skips GPU entirely instead of paying this failure again.
                logger.exception("GPU inference failed for model %r - falling back to CPU", model_key)
                engine = self._engine_for_model(model_key, backend="cpu")
                response = self._send(
                    model_key, engine, prompt, system_message=system_message, max_output_tokens=max_output_tokens,
                    enable_thinking=enable_thinking, constrained_decoding_config=constrained_decoding_config,
                    response_format=response_format,
                )

        for block in response.get("content", []):
            if isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text") or ""
                text = _THINK_BLOCK.sub("", text).strip()
                # U+FFFD shows up when the native decoder's output was cut
                # mid multi-byte UTF-8 sequence (e.g. an em dash split across
                # a token boundary) - never surface that mangled glyph to a user.
                return text.replace("�", "-")
        return ""

    def complete_stream(self, task: str, prompt: str, *, system_message: Optional[str] = None,
                        max_output_tokens: int = 64) -> Iterator[str]:
        """Like complete(), a piece at a time as the model writes it, so the words
        show as they come (Ask). Only the answer: an empty thinking block first
        is left out. The model answers nothing else meanwhile (its own lock)."""
        if not self.ready(task):
            raise RuntimeError(f"LLM features unavailable: {self.reason(task)}")
        concurrency.before_model(task)
        ai_writes.model_answering()
        model_key = self.model_for(task)
        if not model_key:
            raise ValueError(f"No model configured for task {task!r}")
        # As in _raw_complete: without it Qwen3 thinks its whole budget away.
        system_message = f"{system_message}\n/no_think" if system_message else "/no_think"
        with timings.timed("ai", f"{task} · {model_key}"):
            engine = self._engine_for_model(model_key)
            folded = model_key in self._no_system
            for attempt in range(2):
                sent = False
                try:
                    for piece in self._stream(engine, prompt, None if folded else system_message, max_output_tokens,
                                              folded_system=system_message if folded else None):
                        sent = True
                        yield piece
                    return
                except Exception as e:
                    # A template that refuses the system message, found out before a word
                    # was sent: the same words in the question, as _send does.
                    if attempt or sent or folded or "apply template" not in str(e):
                        raise
                    logger.warning("Model %r can't take a system message (%s): its instructions go in the question", model_key, e)
                    self._no_system.add(model_key)
                    folded = True

    def _stream(self, engine, prompt: str, system_message: Optional[str], max_output_tokens: int, *,
                folded_system: Optional[str]) -> Iterator[str]:
        if folded_system:
            prompt = f"{folded_system}\n\n{prompt}"
        with self._lock:
            lock = self._locks.setdefault(id(engine), threading.Lock())
        assert litert_lm is not None  # ready() said so
        with lock:
            conversation = engine.create_conversation(
                system_message=system_message, max_output_tokens=max_output_tokens,
                thinking_config=litert_lm.ThinkingConfig(enable_thinking=False),
            )
            try:
                shown, held = False, ""
                for message in conversation.send_message_stream(prompt):
                    held += _text_of(message)
                    if not shown:
                        # Hold back until past an empty <think></think> (or there is none),
                        # then start at the first word.
                        if "<think>" in held and "</think>" not in held:
                            continue
                        held = _THINK_BLOCK.sub("", held).lstrip()
                        if not held:
                            continue
                        shown = True
                    if held:
                        yield held.replace("\ufffd", "-")
                        held = ""
            finally:
                conversation.close()

    def complete(
        self, task: str, prompt: str, *, system_message: Optional[str] = None, max_output_tokens: int = 64,
        enable_thinking: bool = False,
    ) -> str:
        return self._raw_complete(
            task, prompt, system_message=system_message, max_output_tokens=max_output_tokens,
            enable_thinking=enable_thinking,
        )

    def complete_json(
        self, task: str, prompt: str, *, schema: dict[str, Any], system_message: Optional[str] = None,
        max_output_tokens: int = 150,
    ) -> dict[str, Any]:
        """Like complete(), but constrains decoding to JSON matching `schema`
        (JSON Schema dict) via the model's grammar-guided decoding - reliable
        structured output from a small model, instead of hoping it produces
        parseable JSON on its own."""
        text = self._raw_complete(
            task, prompt, system_message=system_message, max_output_tokens=max_output_tokens,
            enable_thinking=False, response_format=litert_lm.ResponseFormat.json(schema),
        )
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            # Some builds end the reply early despite the grammar (a Gemma web build
            # left off its last field and the closing brace): what was written is
            # kept, the callers check every value and default what's missing.
            closed = _close_json(text)
            if closed is None:
                raise
            logger.info("Model %r ended its JSON early: read what it wrote", self.model_for(task))
            return json.loads(closed)

    def shutdown(self) -> None:
        for engine in self._engines.values():
            try:
                engine.close()
            except Exception:
                logger.exception("Error closing LLM engine")
        self._engines.clear()



def _close_json(text: str) -> Optional[str]:
    """JSON cut off after a whole value, closed: its open lists and objects,
    a dangling comma dropped. None when it stops inside a string, mid-key or
    after a colon, where there's nothing whole to keep."""
    closers, in_string, escaped = [], False, False
    for ch in text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch in "{[":
            closers.append("}" if ch == "{" else "]")
        elif ch in "}]" and closers:
            closers.pop()
    if in_string or not closers:
        return None
    body = text.rstrip().removesuffix(",")
    closed = body + "".join(reversed(closers))
    try:
        json.loads(closed)
    except json.JSONDecodeError:
        return None
    return closed

llm_router = LLMRouter()
