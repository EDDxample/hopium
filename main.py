import json
from pathlib import Path


def main(input_file: Path) -> None:
    if not input_file.exists():
        raise FileNotFoundError(input_file)

    output_file = input_file.with_suffix(".translated" + input_file.suffix)
    cache_file = input_file.with_suffix(".cache" + input_file.suffix)
    cache = _init_cache(cache_file)

    try:
        _ = output_file
    except Exception as e:
        print("ERROR:", repr(e))
    finally:
        _save_cache(cache_file, cache)


def _init_cache(cache_file: Path) -> dict:
    if cache_file.exists():
        with cache_file.open("r", encoding="utf-8") as r:
            return json.load(r)
    return {}


def _save_cache(cache_file: Path, cache: dict) -> None:
    with cache_file.open("w", encoding="utf-8") as w:
        json.dump(cache, w, ensure_ascii=False)


if __name__ == "__main__":
    input_file = Path("strings.json")
    main(input_file)
