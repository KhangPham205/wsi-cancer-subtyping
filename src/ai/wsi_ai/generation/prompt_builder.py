"""Versioned prompts plus message building (D-21, D-22).

The five prompt files follow GENERATION 6.1-6.4 verbatim, with ``{{PLACEHOLDER}}``
slots. Substitution is single-pass (inserted values are never re-scanned) and a
leftover placeholder raises. Exactly one ``<grounded_input>`` block holds all
untrusted content: the grounded JSON is passed through the shared
:func:`~wsi_ai.generation.safety.normalize.neutralise_markup` helper (the same
one the 13-01 builder uses), so forged tags cannot break out.

``build_messages`` returns ``[system, user]`` and has no history parameter, so
follow-ups are stateless. A repair at attempt ``k`` sends
``[system, user, assistant(raw_{k-1}), user(repair)]``, carrying only the latest
failed output. The treatment route selects ``followup_treatment.v1``.

``PROMPT_SET_SHA256`` covers every prompt file plus the EN-only rule-keyed
repair messages and is audited downstream.

stdlib plus PyYAML plus :mod:`wsi_ai.generation` modules only; importing this
module must not import torch.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from importlib import resources
from typing import Any, Mapping

import yaml

from wsi_ai.generation.provider import ChatMessage
from wsi_ai.generation.safety.normalize import neutralise_markup

__all__ = [
    "LANGUAGE_NAMES",
    "PROMPT_IDS",
    "PROMPT_SET_SHA256",
    "PROMPT_SET_VERSION",
    "PromptSet",
    "PromptError",
    "build_messages",
    "build_repair_turn",
    "load_prompt_set",
    "load_repair_messages",
    "substitute",
]

#: The prompt-set version (D-21; prompts-1.1.0 in 13-10: EN DX steering
#: framing plus per-intent exemplars plus the repair rewrite guidance).
PROMPT_SET_VERSION = "prompts-1.1.0"

#: Prompt ids in set-sha order.
PROMPT_IDS: tuple[str, ...] = (
    "system.v1",
    "report.v1",
    "followup.v1",
    "followup_treatment.v1",
    "repair.v1",
)

#: Repair-messages version (EN only, model-facing, keyed by rule id).
REPAIR_MESSAGES_VERSION = "repair_messages.v1"

#: Output-language names used for ``{{LANGUAGE_NAME}}`` (D-21: the system prompt
#: is English and names the output language).
LANGUAGE_NAMES: dict[str, str] = {
    "en": "English",
    "vi": "Vietnamese (Tiếng Việt)",
}

#: Single-pass placeholder pattern (D-21).
_PLACEHOLDER_RE = re.compile(r"\{\{([A-Z_]+)\}\}")


class PromptError(ValueError):
    """A prompt file is missing/invalid, or substitution left a placeholder."""


def _prompt_bytes(name: str) -> bytes:
    resource = resources.files("wsi_ai.generation") / "prompts" / name
    try:
        return resource.read_bytes()
    except (FileNotFoundError, OSError) as exc:
        raise PromptError(f"prompt file {name!r} is not packaged") from exc


def load_repair_messages() -> dict[str, str]:
    """Load ``repair_messages.v1.yaml`` (EN only, keyed by rule id)."""
    raw = _prompt_bytes(f"{REPAIR_MESSAGES_VERSION}.yaml")
    try:
        data = yaml.safe_load(raw.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise PromptError(f"repair messages could not be parsed: {exc}") from exc
    if not isinstance(data, dict):
        raise PromptError("repair messages must hold a mapping at the top level")
    if data.get("schema") != "repair-messages/1.0":
        raise PromptError("repair messages schema must be 'repair-messages/1.0'")
    if data.get("version") != REPAIR_MESSAGES_VERSION:
        raise PromptError(f"repair messages version must be {REPAIR_MESSAGES_VERSION!r}")
    if data.get("language") != "en":
        raise PromptError("repair messages must be English-only (model-facing)")
    messages = data.get("messages")
    if not isinstance(messages, dict) or not messages:
        raise PromptError("repair messages.messages must be a non-empty mapping")
    out: dict[str, str] = {}
    for rule_id, message in messages.items():
        if not isinstance(rule_id, str) or not rule_id:
            raise PromptError("repair message keys must be non-empty rule ids")
        if not isinstance(message, str) or not message.strip():
            raise PromptError(f"repair message {rule_id!r} must be a non-empty string")
        out[rule_id] = message
    return out


@dataclass(frozen=True)
class PromptSet:
    """The loaded prompt set: texts, per-file shas, repair messages, set sha."""

    version: str
    texts: dict[str, str]
    shas: dict[str, str]
    repair_messages: dict[str, str]
    repair_messages_sha256: str
    set_sha256: str


def _compute_set_sha(texts_raw: dict[str, bytes], repair_raw: bytes) -> str:
    digest = hashlib.sha256()
    for prompt_id in PROMPT_IDS:
        digest.update(prompt_id.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(texts_raw[prompt_id])
        digest.update(b"\x00")
    digest.update(REPAIR_MESSAGES_VERSION.encode("utf-8"))
    digest.update(b"\x00")
    digest.update(repair_raw)
    return digest.hexdigest()


def load_prompt_set() -> PromptSet:
    """Load every prompt file plus the repair messages (ids ``system.v1`` …)."""
    texts_raw = {prompt_id: _prompt_bytes(f"{prompt_id}.txt") for prompt_id in PROMPT_IDS}
    repair_raw = _prompt_bytes(f"{REPAIR_MESSAGES_VERSION}.yaml")
    texts: dict[str, str] = {}
    for prompt_id, raw in texts_raw.items():
        try:
            texts[prompt_id] = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise PromptError(f"prompt {prompt_id!r} is not valid UTF-8") from exc
    repair_messages = load_repair_messages()
    shas = {prompt_id: hashlib.sha256(raw).hexdigest() for prompt_id, raw in texts_raw.items()}
    repair_sha = hashlib.sha256(repair_raw).hexdigest()
    return PromptSet(
        version=PROMPT_SET_VERSION,
        texts=texts,
        shas=shas,
        repair_messages=repair_messages,
        repair_messages_sha256=repair_sha,
        set_sha256=_compute_set_sha(texts_raw, repair_raw),
    )


def _default_set_sha() -> str:
    texts_raw = {prompt_id: _prompt_bytes(f"{prompt_id}.txt") for prompt_id in PROMPT_IDS}
    return _compute_set_sha(texts_raw, _prompt_bytes(f"{REPAIR_MESSAGES_VERSION}.yaml"))


#: sha256 over every prompt file plus the repair messages (D-21, audited as
#: ``prompt_set_sha256``). Computed once at import from the packaged bytes.
PROMPT_SET_SHA256: str = _default_set_sha()


def substitute(template: str, values: Mapping[str, str]) -> str:
    """Single-pass ``{{NAME}}`` substitution; unknown or leftover names raise.

    Inserted values are never re-scanned, so a value that itself contains
    ``{{...}}`` is kept literally. Every placeholder present in the template
    must have a value; otherwise :class:`PromptError` is raised.
    """
    names = set(_PLACEHOLDER_RE.findall(template))
    missing = sorted(names - set(values))
    if missing:
        raise PromptError(f"prompt placeholders have no value: {missing}")

    def _replace(match: re.Match[str]) -> str:
        name = match.group(1)
        value = values[name]
        if not isinstance(value, str):
            raise PromptError(f"prompt value {name!r} must be a string")
        return value

    return _PLACEHOLDER_RE.sub(_replace, template)


def build_messages(
    kind: str,
    grounded: str,
    glossary: str,
    schema: str,
    route: Any = None,
    *,
    language: str,
) -> list[ChatMessage]:
    """Build ``[system, user]`` for one request (no history parameter).

    *kind* is ``"report"`` or ``"followup"``. A follow-up whose route has
    ``category == "treatment"`` selects ``followup_treatment.v1``. *grounded* is
    the grounded-input JSON string; it is passed through the shared markup
    helper so forged tags collapse to guillemets and exactly one
    ``<grounded_input>`` block survives.
    """
    if kind not in ("report", "followup"):
        raise PromptError(f"kind must be 'report' or 'followup', got {kind!r}")
    try:
        language_name = LANGUAGE_NAMES[language]
    except KeyError:
        raise PromptError(f"language must be one of {sorted(LANGUAGE_NAMES)}, got {language!r}") from None
    prompt_set = load_prompt_set()
    user_id = "report.v1"
    if kind == "followup":
        category = getattr(route, "category", None)
        user_id = "followup_treatment.v1" if category == "treatment" else "followup.v1"
    safe_grounded = neutralise_markup(grounded)
    system = substitute(prompt_set.texts["system.v1"], {"LANGUAGE_NAME": language_name})
    user = substitute(
        prompt_set.texts[user_id],
        {
            "GROUNDED_INPUT_JSON": safe_grounded,
            "GLOSSARY_BLOCK": glossary,
            "SCHEMA_JSON": schema,
            "LANGUAGE_NAME": language_name,
        },
    )
    return [ChatMessage(role="system", content=system), ChatMessage(role="user", content=user)]


def build_repair_turn(
    messages: list[ChatMessage],
    raw_output: str,
    feedback_lines: str,
) -> list[ChatMessage]:
    """Append only the latest failed output plus the feedback turn.

    Takes the original ``[system, user]`` pair and returns
    ``[system, user, assistant(raw_{k-1}), user(repair)]`` for KV-prefix reuse.
    """
    if len(messages) != 2 or messages[0].role != "system" or messages[1].role != "user":
        raise PromptError("repair builds on exactly the original [system, user] pair")
    if not raw_output:
        raise PromptError("repair needs the latest failed output")
    if not feedback_lines.strip():
        raise PromptError("repair needs non-empty feedback lines")
    prompt_set = load_prompt_set()
    repair = substitute(prompt_set.texts["repair.v1"], {"FEEDBACK_LINES": feedback_lines})
    return [
        messages[0],
        messages[1],
        ChatMessage(role="assistant", content=raw_output),
        ChatMessage(role="user", content=repair),
    ]
