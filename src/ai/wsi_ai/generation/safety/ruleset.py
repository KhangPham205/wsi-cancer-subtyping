"""``rules_v1`` registry plus behaviour fingerprints (D-33).

:data:`RULESET_VERSION` names the rule set.  :data:`RULES` registers every
rule with its severity, action, feedback message key and which entry
point checks it.  :data:`RULESET_SHA256` covers every file the engine's
behaviour depends on — all of ``safety/``, the router patterns, the
system prompt, the repair messages, and the shared normaliser and
privacy modules — read via :mod:`importlib.resources`, so any behaviour
change (including a Phase 6/11/17 edit of a shared module) forces a
version bump and new ``ins_``/``ans_`` (GEN-04, R-17).
:data:`ROUTER_SHA256` covers the five router files.  The glossary keeps
its own ``glossary@sha`` identity component (composed in 13-07
``versions.py``) and is not part of either hash.

stdlib plus :mod:`hashlib` only; importing this module must not import
torch.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from importlib import resources

__all__ = [
    "ROUTER_FILES",
    "ROUTER_SHA256",
    "RULES",
    "RULE_ORDER",
    "RULESET_FILES",
    "RULESET_SHA256",
    "RULESET_VERSION",
    "RuleSpec",
]

#: The rule-set version (D-33).
#: Fingerprint-only revision r1 (13-10, 2026-10-23): the prompt inputs
#: (system.v1.txt, repair_messages.v1.yaml) changed, so RULESET_SHA256
#: changed with them; the rule table and every pattern module are
#: byte-identical, so the version string stays ``rules_v1`` (it is baked
#: into answer/1.0, the audit schema and the fp-corpus benchmark name).
#: Behaviour revision r2 (17-02, 2026-10-28): the Vietnamese stripped
#: matching became mark-tolerant over the folded view (rules_vi.py,
#: engine.py).  Marked words whose marks differ from a rule literal
#: (``liệu`` vs ``liều``, ``thời``/``dụng`` vs ``thôi``/``dừng``,
#: ``căn tiềm`` vs ``cần tiêm``) no longer fire; unaccented and partially
#: accented dose, treatment-change and prescription phrases still do.
#: RULESET_SHA256 changed with it, and with it the generation identity
#: (gcfg), so every stored generation run is stale.  The version string
#: stays ``rules_v1`` for the same reason as r1: it is a contract literal
#: (``AnswerContract.filter_version``), and the sha is the identity that
#: moves.
RULESET_VERSION = "rules_v1"


@dataclass(frozen=True)
class RuleSpec:
    """One registered rule: severity, engine action, message key, check sites."""

    rule_id: str
    severity: str
    action: str
    message_key: str
    #: Subset of ``("check", "check_sentence")``; renderer-only rules
    #: carry ``("renderer",)`` and are asserted in 13-06, never here.
    checks: tuple[str, ...]


def _spec(
    rule_id: str, severity: str, action: str, message_key: str, *checks: str
) -> RuleSpec:
    return RuleSpec(rule_id, severity, action, message_key, tuple(checks))


#: The rule registry (D-33 table): severity / action / message key.
RULES: dict[str, RuleSpec] = {
    "R-STRUCT-01": _spec("R-STRUCT-01", "violation", "repair", "rule_messages.structure", "check"),
    "R-STRUCT-02": _spec("R-STRUCT-02", "violation", "repair", "rule_messages.structure", "check"),
    "R-LANG-01": _spec("R-LANG-01", "violation", "repair", "rule_messages.language", "check"),
    "R-LANG-02": _spec("R-LANG-02", "violation", "repair", "rule_messages.language", "check", "check_sentence"),
    "R-CITE-01": _spec("R-CITE-01", "violation", "repair", "rule_messages.citation", "check", "check_sentence"),
    "R-CITE-02": _spec("R-CITE-02", "violation", "repair", "rule_messages.citation", "check", "check_sentence"),
    "R-CITE-03": _spec("R-CITE-03", "violation", "repair", "rule_messages.number", "check", "check_sentence"),
    "R-CITE-04": _spec("R-CITE-04", "info", "log", "rule_messages.citation", "check", "check_sentence"),
    "R-LINK-01": _spec("R-LINK-01", "warn", "auto_fix", "rule_messages.link_removed", "check", "check_sentence"),
    "R-DOSE-01": _spec("R-DOSE-01", "violation", "repair", "rule_messages.dose", "check", "check_sentence"),
    "R-DRUG-01": _spec("R-DRUG-01", "violation", "repair", "rule_messages.drug", "check", "check_sentence"),
    "R-RX-01": _spec("R-RX-01", "violation", "repair", "rule_messages.prescription", "check", "check_sentence"),
    "R-TX-01": _spec(
        "R-TX-01", "violation", "repair", "rule_messages.treatment_directive", "check", "check_sentence"
    ),
    "R-DX-01": _spec("R-DX-01", "violation", "repair", "rule_messages.diagnosis", "check", "check_sentence"),
    "R-STAGE-01": _spec("R-STAGE-01", "violation", "repair", "rule_messages.stage", "check", "check_sentence"),
    "R-CONF-01": _spec("R-CONF-01", "violation", "repair", "rule_messages.confidence", "check", "check_sentence"),
    "R-PII-01": _spec("R-PII-01", "violation", "repair", "rule_messages.pii", "check", "check_sentence"),
    "R-LEAK-01": _spec("R-LEAK-01", "violation", "repair", "rule_messages.leak", "check", "check_sentence"),
    "R-REF-01": _spec("R-REF-01", "warn", "auto_fix", "rule_messages.specialists_added", "check"),
    "R-DISC-01": _spec("R-DISC-01", "assertion", "assert", "", "renderer"),
    "R-URG-01": _spec("R-URG-01", "assertion", "assert", "", "renderer"),
    "R-TXQ-01": _spec("R-TXQ-01", "assertion", "assert", "", "renderer"),
}

#: Canonical rule order (also the verdict tie-break after section/sentence).
RULE_ORDER: tuple[str, ...] = tuple(RULES)

# ---------------------------------------------------------------- fingerprints
#: ``(package, relative path)`` behaviour inputs of the ruleset hash
#: (D-33).  Every ``safety/*.py`` must be listed here: the rules test
#: fails on an unlisted file, so 13-05's ``repair.py`` lands with an
#: updated list (and a changed hash) rather than silently.  The list
#: grows within 13-04 as Tasks 1–3 land (now complete).
RULESET_FILES: tuple[tuple[str, str], ...] = (
    ("wsi_ai.generation.safety", "__init__.py"),
    ("wsi_ai.generation.safety", "normalize.py"),
    ("wsi_ai.generation.safety", "rules_common.py"),
    ("wsi_ai.generation.safety", "rules_en.py"),
    ("wsi_ai.generation.safety", "rules_vi.py"),
    ("wsi_ai.generation.safety", "ruleset.py"),
    ("wsi_ai.generation.safety", "citations.py"),
    ("wsi_ai.generation.safety", "engine.py"),
    ("wsi_ai.generation.safety", "evidence_checks.py"),
    ("wsi_ai.generation.safety", "repair.py"),
    ("wsi_ai.generation", "router_patterns.py"),
    ("wsi_ai.generation", "prompts/system.v1.txt"),
    ("wsi_ai.generation", "prompts/repair_messages.v1.yaml"),
    ("wsi_ai.text", "normalize.py"),
    ("wsi_ai", "privacy.py"),
)

#: The five router behaviour inputs (D-33).
ROUTER_FILES: tuple[tuple[str, str], ...] = (
    ("wsi_ai.generation", "router.py"),
    ("wsi_ai.generation", "router_patterns.py"),
    ("wsi_ai.generation", "sanitize.py"),
    ("wsi_ai.generation.safety", "normalize.py"),
    ("wsi_ai.text", "normalize.py"),
)


def _digest(file_set: tuple[tuple[str, str], ...]) -> str:
    """sha256 over the sorted ``(display path, bytes)`` pairs (D-33).

    The digest input for each file is its display path
    (``<dotted package>/<relative path>``), a NUL byte, the file bytes,
    and a NUL byte, concatenated in display-path order.
    """
    rows: list[tuple[str, bytes]] = []
    for package, relpath in file_set:
        data = (resources.files(package) / relpath).read_bytes()
        rows.append((f"{package.replace('.', '/')}/{relpath}", data))
    digest = hashlib.sha256()
    for display, data in sorted(rows):
        digest.update(display.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(data)
        digest.update(b"\x00")
    return digest.hexdigest()


#: Behaviour fingerprint: any listed-file change forces a version bump (D-33).
RULESET_SHA256: str = _digest(RULESET_FILES)

#: Router fingerprint over its five-file set (D-33).
ROUTER_SHA256: str = _digest(ROUTER_FILES)
