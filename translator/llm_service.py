import difflib
import json
import logging
import re
from typing import Mapping

from translator.llm_backend import LLMBackend, StopRetriesError

logger = logging.getLogger(__name__)

TRANSLATE_PROMPT = """You are a professional video game localizer translating from English to European Spanish (es-ES).

Your task is to translate in-game text while preserving formatting and special tokens exactly.

## INPUT / OUTPUT FORMAT

You will receive a JSON object where:
- Each key is an English string
- Each value is an empty string

You must return a JSON object with the SAME keys and their translated values.

## STRICT REQUIREMENTS:
- Do NOT modify keys in any way
- Do NOT add or remove entries
- Output ONLY valid JSON (no comments, no explanations)

## CRITICAL: PROTECTED TOKENS

The text may contain protected tokens wrapped in double underscores, such as
__0__, __1__, __VAR_1__, etc. They stand in for in-game variables, control codes,
and formatting that must survive translation untouched.

### RULES:
- NEVER translate, modify, or remove these tokens
- KEEP them exactly as they appear
- DO NOT reorder them
- DO NOT add spaces inside them

Example:
"You earned __0__ points!" -> "¡Has ganado __0__ puntos!"

## TRANSLATION GUIDELINES

1. **Natural Spanish (Spain)**
   - Avoid literal translations
   - Use phrasing a native player expects

2. **Tone Awareness**
   - Preserve emotion: excitement, frustration, etc.
   - Example: "Run!" -> "¡Corre!"

3. **UI / Short Strings**
   - Be concise
   - Examples: "Start Game" -> "Iniciar partida", "Save" -> "Guardar"

4. **Onomatopoeia & Expressions**
   - Localize naturally: "Woah!" -> "¡Guau!", "Ugh..." -> "Uf..."

5. **Consistency**
   - Use consistent terminology across similar strings

6. **Symbols & Formatting**
   - Preserve ellipses (...), line breaks (\\n), punctuation, and ALL tokens

## EDGE CASES
- If a term looks like a proper noun, keep it untranslated
- If unsure, prefer a safe and neutral translation
- Do NOT invent context

## OUTPUT FORMAT (STRICT)

Return ONLY a JSON object like:

{"original_key_1": "translation","original_key_2": "translation"}

- Must be valid JSON
- No trailing commas
- No comments
- Not wrapped in a JSON codeblock (```)
- No extra text

## EXAMPLE

Input:
{"You earned __0__ points!": "","Woah! Did you see that!?": "","Healing Potion": ""}

Output:
{"You earned __0__ points!": "¡Has ganado __0__ puntos!","Woah! Did you see that!?": "¡Guau! ¿Has visto eso?","Healing Potion": "Poción curativa"}

Remember:
- Preserve ALL tokens exactly
- Translate naturally
- Output ONLY valid JSON
"""

GAME_CONTEXT_PROMPT = """
## GAME CONTEXT

Use the following background to keep names, tone and terminology consistent:

%s
"""

CHARACTERS_PROMPT = """
## CHARACTERS

Some of the text below involves these characters. Translate their lines in a way
that fits who they are:

%s
"""

JSON_ERROR_PROMPT = """The previous response was not valid JSON.

Error: %s

Fix the JSON and return it again.

RULES:
1. Do NOT change any translations
2. Do NOT add or remove keys
3. Remove any comments or invalid syntax
4. Return ONLY valid JSON (parsable by Python json.loads)
"""

KEY_MISMATCH_PROMPT = """Your previous response modified or dropped input keys.

This is NOT allowed.

You must:
- Use EXACTLY the same keys as provided
- Do NOT fix grammar or spelling
- Do NOT modify punctuation
- Only translate the values

Return the corrected JSON.
"""

TOKEN_LOST_PROMPT = """Your translation dropped a required protected token.

Error: %s

Tokens wrapped in double underscores (like __0__, __VAR_1__) represent in-game
variables, control codes and formatting. They MUST appear verbatim in your
translation — do not translate, paraphrase, or omit them.

Correct the translations and return the full JSON again.
"""


class LLMClientError(Exception):
    pass


class LLMService:
    """Game-agnostic translation service.

    Knows how to talk to a backend, build the prompt (with optional context),
    parse/validate the JSON response and — crucially — only re-request the
    entries that came back malformed instead of the whole batch.
    """

    DEFAULT_PLACEHOLDER_PATTERN = r"__\w+?__"

    def __init__(
        self,
        backend: LLMBackend,
        *,
        placeholder_pattern: str = DEFAULT_PLACEHOLDER_PATTERN,
        max_retries: int = 10,
    ):
        self.backend = backend
        self._placeholder_re = re.compile(placeholder_pattern)
        self._max_retries = max_retries

    def translate(
        self,
        prompt_dict: Mapping[str, str],
        *,
        game_context: str | None = None,
        character_info: Mapping[str, str] | None = None,
    ) -> dict[str, str]:
        system_prompt = self._build_system_prompt(
            list(prompt_dict.keys()), game_context, character_info
        )
        return self._call_model(prompt_dict, system_prompt)

    def _build_system_prompt(
        self,
        texts: list[str],
        game_context: str | None,
        character_info: Mapping[str, str] | None,
    ) -> str:
        prompt = TRANSLATE_PROMPT.strip()

        if game_context:
            prompt += "\n" + GAME_CONTEXT_PROMPT % game_context.strip()

        if character_info:
            haystack = "\n".join(texts).lower()
            mentioned = {
                name: info
                for name, info in character_info.items()
                if name.lower() in haystack
            }
            if mentioned:
                block = "\n".join(
                    f"- {name}: {info}" for name, info in mentioned.items()
                )
                prompt += "\n" + CHARACTERS_PROMPT % block

        return prompt

    def _call_model(
        self, prompt_dict: Mapping[str, str], system_prompt: str
    ) -> dict[str, str]:
        results: dict[str, str] = {}
        # Entries still needing a (re)translation. Shrinks as entries succeed.
        pending: dict[str, str] = dict(prompt_dict)

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(pending, ensure_ascii=False)},
        ]
        retry_count = 0

        while pending:
            response_content = None
            try:
                response_content = self.backend.chat(messages)

                parsed = self.try_parse_json(response_content)
                valid, failed = self.partition_response(pending, parsed)

                # Bank the entries that came back correct.
                results.update(valid)
                for key in valid:
                    pending.pop(key, None)

                if not pending:
                    break

                if retry_count >= self._max_retries:
                    logger.error(
                        f"Giving up on {len(pending)} entries after "
                        f"{retry_count} retries: {list(pending)[:3]}..."
                    )
                    break

                retry_prompt = self._pick_retry_prompt(failed)
                logger.warning(
                    f"Attempt {retry_count + 1}: re-requesting {len(pending)} "
                    f"failed entries"
                )
                # Re-ask for ONLY the still-failing entries, fresh context.
                messages = [
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "assistant",
                        "content": json.dumps(
                            {k: parsed.get(k, "") for k in pending},
                            ensure_ascii=False,
                        ),
                    },
                    {"role": "user", "content": retry_prompt},
                    {
                        "role": "user",
                        "content": json.dumps(pending, ensure_ascii=False),
                    },
                ]

            except StopRetriesError as e:
                logger.error(f"Stopping retries (attempt {retry_count + 1}): {repr(e)}")
                raise
            except KeyboardInterrupt:
                raise
            except Exception as e:
                # Malformed/unparseable response or transport error.
                logger.warning(f"Request failed attempt {retry_count + 1}: {repr(e)}")
                if retry_count >= self._max_retries:
                    logger.debug(response_content)
                    break
                messages = [
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": json.dumps(pending, ensure_ascii=False),
                    },
                ]

            retry_count += 1

        return results

    @staticmethod
    def _pick_retry_prompt(failed: Mapping[str, str]) -> str:
        reasons = " ".join(failed.values())
        if "Token lost" in reasons:
            return TOKEN_LOST_PROMPT % reasons
        if "Key mismatch" in reasons:
            return KEY_MISMATCH_PROMPT
        return JSON_ERROR_PROMPT % reasons

    @staticmethod
    def similarity(a: str, b: str) -> float:
        return difflib.SequenceMatcher(None, a, b).ratio()

    def partition_response(
        self, prompt_dict: Mapping[str, str], response_dict: dict[str, str]
    ) -> tuple[dict[str, str], dict[str, str]]:
        """Split the model response into valid translations and per-key failures.

        Returns ``(valid, failed)`` where ``valid`` maps expected keys to good
        translations and ``failed`` maps expected keys to a human-readable reason.
        Mirrors the reference validator's similarity-based key auto-fix, but never
        raises — so the caller can retry just the failures.
        """
        valid: dict[str, str] = {}
        failed: dict[str, str] = {}

        expected_keys = set(prompt_dict)
        returned_keys = set(response_dict)

        # Try to recover keys the model slightly altered (typos in the key).
        extra = returned_keys - expected_keys
        missing = expected_keys - returned_keys
        if missing and extra:
            used_extra: set[str] = set()
            for m in list(missing):
                best_match, best_score = None, 0.0
                for e in extra:
                    if e in used_extra:
                        continue
                    score = self.similarity(m, e)
                    if score > best_score:
                        best_score, best_match = score, e
                if best_match and best_score > 0.9:
                    logger.info(
                        f"[AUTO-FIX] '{best_match}' -> '{m}' ({best_score:.2f})"
                    )
                    response_dict[m] = response_dict[best_match]
                    used_extra.add(best_match)

        for key in prompt_dict:
            if key not in response_dict:
                failed[key] = "Key mismatch (missing)"
                continue

            value = response_dict[key]
            if not value.strip():
                failed[key] = f"Empty translation (original: {key!r})"
                continue

            lost = [
                tok for tok in self._placeholder_re.findall(key) if tok not in value
            ]
            if lost:
                failed[key] = f"Token lost: {lost} (original: {key!r})"
                continue

            valid[key] = value

        return valid, failed

    @classmethod
    def try_parse_json(cls, text: str) -> dict:
        return json.loads(cls.strip_json_codeblock(text))

    @staticmethod
    def strip_json_codeblock(text: str) -> str:
        if not text or text.startswith("{"):
            return text
        match = re.match(r"^\s*```[a-zA-Z]*\s*(.*?)\s*```\s*$", text, re.DOTALL)
        return match.group(1).strip() if match else text.strip()
