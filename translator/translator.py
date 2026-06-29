from typing import Mapping

from translator.cache import TranslationCache
from translator.llm_backend import LLMBackend
from translator.llm_service import LLMService
from translator.worker_pool import WorkerPool


class Translator:
    """Game-agnostic translation facade.

    Wires a backend, cache, LLM service and worker pool together behind a single
    ``translate`` call. Callers are responsible for any game-specific
    pre/post-processing (tokenization, extraction, patching); this object only
    sees plain ``{source_text: ""}`` dicts and returns ``{source_text: translation}``.

    Optional context:
    - ``game_context``: free text appended to every prompt.
    - ``character_info``: ``name -> description``; a character's description is
      appended only to batches that mention its name (case-insensitive substring).
    """

    def __init__(
        self,
        backend: LLMBackend,
        cache: TranslationCache,
        *,
        game_context: str | None = None,
        character_info: Mapping[str, str] | None = None,
        n_workers: int = 8,
        batch_size: int = 40,
        placeholder_pattern: str = LLMService.DEFAULT_PLACEHOLDER_PATTERN,
    ):
        self._cache = cache
        self._service = LLMService(backend, placeholder_pattern=placeholder_pattern)
        self._pool = WorkerPool(
            self._service,
            cache,
            n_workers=n_workers,
            batch_size=batch_size,
            game_context=game_context,
            character_info=character_info,
        )

    def translate(self, texts: Mapping[str, str]) -> dict[str, str]:
        """Translate ``texts`` (keys are source strings) -> ``{source: translation}``."""
        return self._pool.run(texts)
