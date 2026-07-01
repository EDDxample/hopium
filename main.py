import json
import logging
import os
import re
from pathlib import Path
from typing import TypeAliasType

from dotenv import load_dotenv

from translator import CloudflareWorkerBackend, TranslationCache, Translator

TokenizedString = TypeAliasType("TokenizedString", tuple[str, list[str]])

logging.basicConfig(
    level=logging.DEBUG,
    format='[%(levelname)-7s/%(threadName)-11s/%(name)s] "%(message)s"',
)
for noisy in ("urllib3", "urllib3.connectionpool", "requests"):
    logging.getLogger(noisy).setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

LANG_FILE = Path("lang/lang_en.json")

# Optional context handed to the (game-agnostic) translator library.
GAME_CONTEXT: str | None = (
    "Deltarune is a quirky RPG by Toby Fox. The tone is playful and irreverent, "
    "with lots of wordplay. Keep character names untranslated.\n"
    "Some NPCs have quirky ways of speaking, like 'snaketalk', special word endings, etc. "
    "Do your best to keep these quirks in the translated version."
)
CHARACTER_INFO: dict[str, str] = {
    # "Kris": "The silent human protagonist.",
    # "Susie": "A tough, sarcastic monster girl who acts rough but has a soft side.",
    # "Ralsei": "A gentle, polite prince who speaks kindly and a bit formally.",
    # "Lancer": "An excitable young 'bad guy' who is endearingly clumsy.",
}


def main(input_file: Path) -> None:
    if not input_file.exists():
        raise FileNotFoundError(input_file)

    output_file = input_file.with_suffix(".translated" + input_file.suffix)
    cache_file = input_file.with_suffix(".cache" + input_file.suffix)
    cache = TranslationCache(cache_file)

    try:
        translatable = _load_translatable_values(LANG_FILE)
        strings_dict = _load_strings(input_file, translatable)
        translated_strings = _translate(strings_dict, cache)

        original_strings = _load_original_strings(input_file)
        patched_strings = _patch_strings(original_strings, translated_strings)
        _save_strings(output_file, patched_strings)
        logger.info(f"Wrote {output_file}")

    except Exception as e:
        logger.error("ERROR: %s", repr(e), exc_info=True)
    finally:
        cache.save()


def _translate(
    strings_dict: dict[str, TokenizedString], cache: TranslationCache
) -> dict[str, TokenizedString]:
    """Translate the (game-specific) tokenized strings via the library.

    Game-dependent decisions live here: dedup by tokenized text, skip token-only
    strings, and re-apply each string's own token list after translation.
    """
    # Unique tokenized texts worth translating (skip placeholder-only ones).
    unique_texts: dict[str, str] = {}
    for mapped, _tokens in strings_dict.values():
        if _is_full_placeholders(mapped):
            continue
        if not mapped:
            continue
        if mapped[0] == "-" and mapped[-1] == "-":
            continue
        unique_texts.setdefault(mapped, "")

    backend = _create_backend()
    translator = Translator(
        backend,
        cache,
        game_context=GAME_CONTEXT,
        character_info=CHARACTER_INFO,
    )
    translations = translator.translate(unique_texts)

    output: dict[str, TokenizedString] = {}
    for string_id, (mapped, tokens) in strings_dict.items():
        output[string_id] = (translations.get(mapped, mapped), tokens)
    return output


def _create_backend() -> CloudflareWorkerBackend:
    load_dotenv(".env")
    return CloudflareWorkerBackend(
        account_id=os.environ["CF_ACCOUNT_ID"],
        model=os.environ["CF_MODEL"],
        api_token=os.environ["CF_API_TOKEN"],
    )


def _load_original_strings(input_file: Path) -> list[str]:
    with input_file.open("r", encoding="utf8") as r:
        return json.load(r)["Strings"]


def _load_translatable_values(lang_file: Path) -> set[str]:
    """Every English text value from the lang map; this is the translate whitelist."""
    with lang_file.open("r", encoding="utf8") as r:
        data = json.load(r)
    return set(data.values())


def _load_strings(
    input_file: Path, translatable: set[str]
) -> dict[str, TokenizedString]:
    """Tokenize each array entry whose raw value is in the translatable whitelist.

    Keyed by raw value, which also dedups repeated entries.
    """
    with input_file.open("r", encoding="utf8") as r:
        data = json.load(r)

    output: dict[str, TokenizedString] = {}
    for raw in data["Strings"]:
        if raw in translatable:
            output[raw] = _preprocess(raw)

    return output


def _save_strings(output_file: Path, patched_strings: list[str]) -> None:
    with output_file.open("w", encoding="utf8") as w:
        json.dump({"Strings": patched_strings}, w, ensure_ascii=False, indent=4)


def _patch_strings(
    original_strings: list[str], translated_strings: dict[str, TokenizedString]
) -> list[str]:
    output: list[str] = []
    for raw in original_strings:
        string = translated_strings.get(raw)
        if string is not None:
            processed = _postprocess(string)
            output.append(processed if processed else raw)
        else:
            output.append(raw)

    return output


def _preprocess(text: str) -> TokenizedString:
    token_regex = re.compile(r"""(?:\\+[A-Za-z]+\d*|\^1%|\^\d+|[%/&#"\t])+""")

    tokens = []

    def __replace_tokens(match: re.Match):
        idx = len(tokens)
        tokens.append(match.group(0))
        return f"__{idx}__"

    mapped = token_regex.sub(__replace_tokens, text)
    return mapped, tokens


def _postprocess(string: TokenizedString) -> str:
    text, tokens = string
    for i, token in enumerate(tokens):
        text = text.replace(f"__{i}__", token)
    return text


def _is_full_placeholders(text: str) -> bool:
    """True when the tokenized text is only placeholders + ignorable chars."""
    without_tokens = re.sub(r"__\d+__", "", text)
    return len(re.sub(r"[\s…\.]+", "", without_tokens)) == 0


if __name__ == "__main__":
    input_file = Path("strings.json")
    main(input_file)
