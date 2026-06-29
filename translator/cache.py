import json
from pathlib import Path


class TranslationCache:
    """Generic str -> str cache with atomic, crash-safe persistence."""

    def __init__(self, path: Path):
        self.path = path
        self._data: dict[str, str] = {}

        if path.exists():
            try:
                self._data = json.loads(path.read_text(encoding="utf8"))
            except Exception:
                self._data = {}

    def get(self, key: str) -> str | None:
        return self._data.get(key)

    def set(self, key: str, value: str) -> None:
        self._data[key] = value

    def bulk_set(self, mapping: dict[str, str]) -> None:
        self._data.update(mapping)

    def save(self) -> None:
        tmp_path = self.path.with_suffix(".tmp")

        tmp_path.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2),
            encoding="utf8",
        )

        tmp_path.replace(self.path)
