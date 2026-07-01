import logging
import threading
from math import ceil
from queue import Empty, Queue
from typing import Mapping

from translator.cache import TranslationCache
from translator.llm_service import LLMService

logger = logging.getLogger(__name__)

Batch = tuple[int, list[str]]


class WorkerPool:
    """Spam N workers at the backend, each translating a batch of source texts.

    Works on already-preprocessed source strings (no game-specific logic). Each
    worker pulls a batch off the queue, asks the service to translate it, and
    writes whatever valid results come back into the shared cache. Because the
    service retries only the malformed entries internally, a batch rarely fails
    wholesale.
    """

    def __init__(
        self,
        service: LLMService,
        cache: TranslationCache,
        *,
        n_workers: int = 8,
        batch_size: int = 40,
        game_context: str | None = None,
        character_info: Mapping[str, str] | None = None,
    ):
        self._service = service
        self._cache = cache
        self._n_workers = n_workers
        self._batch_size = batch_size
        self._game_context = game_context
        self._character_info = character_info

    def run(self, texts: Mapping[str, str]) -> dict[str, str]:
        pending = self._filter_texts(texts)
        queue = self._create_queue(pending)
        self._run_workers(queue, total=len(pending))
        self._cache.save()
        return self._build_output(texts)

    def _filter_texts(self, texts: Mapping[str, str]) -> list[str]:
        # Deduplicate and drop anything already in the cache.
        out: list[str] = []
        seen: set[str] = set()
        for key in texts:
            if key in seen or self._cache.get(key) is not None:
                continue
            seen.add(key)
            out.append(key)

        cache_hits = len(texts) - len(out)
        logger.info(f"Processing {len(out)} out of {len(texts)} ({cache_hits=})")
        return out

    def _create_queue(self, keys: list[str]) -> Queue[Batch]:
        n_batches = ceil(len(keys) / self._batch_size) if keys else 0
        queue: Queue[Batch] = Queue(maxsize=max(n_batches, 1))

        for batch_id in range(n_batches):
            start = batch_id * self._batch_size
            queue.put((batch_id, keys[start : start + self._batch_size]))

        return queue

    def _run_workers(self, queue: Queue[Batch], total: int) -> None:
        cache_lock = threading.Lock()
        shutdown_event = threading.Event()
        progress = {"done": 0}

        def __worker() -> None:
            while not shutdown_event.is_set():
                try:
                    batch_id, batch = queue.get_nowait()
                except Empty:
                    break  # queue exhausted, exit cleanly

                try:
                    self._process_batch(batch_id, batch, cache_lock, progress, total)
                except Exception as e:
                    logger.error(
                        f"Error processing batch {batch_id}: {e}", exc_info=True
                    )
                finally:
                    queue.task_done()

            logger.info("Shut down")

        threads = [
            threading.Thread(target=__worker, name=f"WorkThread{i}", daemon=True)
            for i in range(self._n_workers)
        ]

        for t in threads:
            t.start()

        try:
            # queue.join() is not interruptible by KeyboardInterrupt on its own,
            # so the main thread waits on it but stays responsive to Ctrl+C.
            queue.join()
        except KeyboardInterrupt:
            logger.warning("Keyboard interrupt received — signalling workers to stop")
            shutdown_event.set()
            queue.join()

        for t in threads:
            t.join()

    def _process_batch(
        self,
        batch_id: int,
        batch: list[str],
        cache_lock: threading.Lock,
        progress: dict[str, int],
        total: int,
    ) -> None:
        to_translate = dict.fromkeys(batch, "")

        logger.info(f"Translating batch {batch_id} ({len(batch)} entries)")

        translated = self._service.translate(
            to_translate,
            game_context=self._game_context,
            character_info=self._character_info,
        )

        with cache_lock:
            progress["done"] += len(batch)
            logger.info(
                f"Batch {batch_id} done: {progress['done']}/{total} lines translated"
            )

            if not translated:
                logger.warning(f"Batch {batch_id} produced no valid translations")
                return

            for key, value in translated.items():
                self._cache.set(key, value)
            self._cache.save()

    def _build_output(self, texts: Mapping[str, str]) -> dict[str, str]:
        output: dict[str, str] = {}
        for key in texts:
            cached = self._cache.get(key)
            if cached is not None:
                output[key] = cached
            else:
                logger.error(f"KEY NOT IN CACHE: {key!r}")
        return output
