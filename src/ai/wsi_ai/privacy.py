"""Public-payload leak scanner (DATA-06, R-28, D-56).

stdlib only; imported by the API process through ``slide_identity``; pattern
changes must be additive -- Phase 13 hashes this file.

The scanner answers one question: does a JSON-like payload that is about to be
shown to a user, written to a public artifact or sent to an LLM carry a TCGA
barcode, a GDC file UUID, a filesystem path, a stray URL or (optionally) an
internal id?  It never reports the matched text: a :class:`PrivacyFinding` holds
a JSON pointer and a kind, so logging or raising a finding cannot re-leak it.

Design notes
------------
* There is deliberately no bare "contains ``/``" rule: ``LUAD/LUSC``, ``1/2``,
  ``and/or`` and the app-relative route ``/api/slides/slide_<hex>/slide.dzi`` are
  all legitimate in public text.  :data:`PATH_LIKE` is anchored instead.
* Barcodes and UUIDs use ASCII alphanumeric lookarounds rather than ``\\b``:
  ``\\b`` does not fire after ``_``, so ``slide_TCGA-..`` would slip through
  (RESEARCH C4).
* The scan keeps no state beyond the compiled module-level patterns, so it is
  safe to call from several threads.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass

# --------------------------------------------------------------------------- patterns
#: A TCGA participant barcode prefix ``TCGA-<TSS>-<participant>``.  The project ids
#: ``TCGA-LUAD`` / ``TCGA-LUSC`` do not match (the third group is not ``-``-separated).
TCGA_BARCODE = re.compile(
    r"(?<![A-Za-z0-9])TCGA-[A-Z0-9]{2}-[A-Z0-9]{4}(?![A-Za-z0-9])",
    re.IGNORECASE,
)

#: A GDC file UUID.
GDC_UUID = re.compile(
    r"(?<![A-Za-z0-9])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?![A-Za-z0-9])",
    re.IGNORECASE,
)

#: Opaque ids that API bodies legitimately carry but public artifacts must not.
INTERNAL_ID = re.compile(r"(?<![A-Za-z0-9])(?:slide|inf|job|ext|feat)_[0-9a-f]{16}(?![A-Za-z0-9])")

#: Helper: a URL or a DOI.  Allowed only inside ``url_fields``.
URL_OR_DOI = re.compile(r"https?://\S+|doi:\s*10\.\d{4,9}/\S+", re.IGNORECASE)

_SEG = r"[A-Za-z0-9._~@%+-]+"

#: Anchored filesystem-path detector (no bare "contains /" rule).  ``B`` is a token
#: boundary: start of text, or a preceding whitespace / quote / ``(`` / ``=`` / ``,`` / ``;``.
PATH_LIKE = re.compile(
    rf"""
    (?:^|(?<=[\s"'(=,;]))/(?!api/){_SEG}(?:/{_SEG})+           # absolute POSIX root, >= 2 segments
  | (?<![A-Za-z0-9])[A-Za-z]:[\\/]                               # Windows drive root (not the s:/ of https://)
  | (?:^|(?<=[\s"'(=,;]))\\\\[^\s\\/]+\\                         # UNC share (a comment must not end in a backslash)
  | (?:^|(?<=[\s"'(=,;]))~/                                      # home
  | (?:^|(?<=[\s"'(=,;]))(?:data|tcga_nsclc)/                    # repo data roots
  | [A-Za-z0-9._~@%+-]\.(?:svs|csv|h5|pt|safetensors)(?![A-Za-z0-9])  # slide / table / tensor file names
    """,
    re.IGNORECASE | re.VERBOSE,
)

FINDING_KINDS = (
    "PATH_LIKE",
    "TCGA_BARCODE",
    "GDC_UUID",
    "INTERNAL_ID",
    "URL_OUTSIDE_ALLOWED_FIELD",
    "PATIENT_KEY",
    "ARTIFACT_REF",
)


# --------------------------------------------------------------------------- results
@dataclass(frozen=True)
class PrivacyFinding:
    """One leak: where (JSON pointer) and what kind.  Never the matched text."""

    pointer: str
    kind: str


class PrivacyLeakError(ValueError):
    """Raised by :func:`assert_public_payload_clean`; the message lists ``pointer:kind`` pairs only."""

    def __init__(self, findings: list[PrivacyFinding]) -> None:
        self.findings = list(findings)
        pairs = ", ".join(f"{f.pointer or '(root)'}:{f.kind}" for f in self.findings)
        super().__init__(f"public payload leaks identifiers: {pairs}")


# --------------------------------------------------------------------------- scanning
def _pointer_token(token: object) -> str:
    return str(token).replace("~", "~0").replace("/", "~1")


def _scan_string(text: str, field: str | None, url_fields: frozenset[str], forbid_internal_ids: bool) -> list[str]:
    """Kinds found in one string (with duplicates removed, order stable)."""
    kinds: list[str] = []
    if TCGA_BARCODE.search(text):
        kinds.append("TCGA_BARCODE")
    if GDC_UUID.search(text):
        kinds.append("GDC_UUID")
    stripped = text
    if URL_OR_DOI.search(text):
        if field is None or field not in url_fields:
            kinds.append("URL_OUTSIDE_ALLOWED_FIELD")
        stripped = URL_OR_DOI.sub(" ", text)
    if PATH_LIKE.search(stripped):
        kinds.append("PATH_LIKE")
    if forbid_internal_ids and INTERNAL_ID.search(stripped):
        kinds.append("INTERNAL_ID")
    return kinds


def scan_public_payload(
    obj: object,
    *,
    url_fields: Collection[str] = (),
    forbid_internal_ids: bool = False,
) -> list[PrivacyFinding]:
    """Scan a JSON-like payload for identifier leaks.

    Walks dicts (keys *and* values), lists and tuples; other scalars are ignored.
    URLs and DOIs are allowed only in a value whose nearest enclosing key is in
    ``url_fields``; elsewhere they are ``URL_OUTSIDE_ALLOWED_FIELD``.
    ``INTERNAL_ID`` is reported only with ``forbid_internal_ids=True``.

    Findings carry a JSON pointer and a kind only.  A dict key that itself leaks is
    rendered as ``*key<n>`` (its 0-based position) in every pointer under it, so no
    pointer contains leaked text.  The result is de-duplicated and sorted.
    """
    allowed = frozenset(url_fields)
    found: set[tuple[str, str]] = set()

    def walk(node: object, pointer: str, field: str | None) -> None:
        if isinstance(node, str):
            for kind in _scan_string(node, field, allowed, forbid_internal_ids):
                found.add((pointer, kind))
        elif isinstance(node, dict):
            for position, (key, value) in enumerate(node.items()):
                token = _pointer_token(key)
                if isinstance(key, str):
                    key_kinds = _scan_string(key, None, allowed, forbid_internal_ids)
                    if key_kinds:
                        token = f"*key{position}"
                        for kind in key_kinds:
                            found.add((f"{pointer}/{token}", kind))
                walk(value, f"{pointer}/{token}", key if isinstance(key, str) else None)
        elif isinstance(node, (list, tuple)):
            for index, value in enumerate(node):
                walk(value, f"{pointer}/{index}", field)

    walk(obj, "", None)
    return [PrivacyFinding(pointer, kind) for pointer, kind in sorted(found)]


def assert_public_payload_clean(
    obj: object,
    *,
    url_fields: Collection[str] = (),
    forbid_internal_ids: bool = False,
) -> None:
    """Raise :class:`PrivacyLeakError` if :func:`scan_public_payload` finds anything."""
    findings = scan_public_payload(obj, url_fields=url_fields, forbid_internal_ids=forbid_internal_ids)
    if findings:
        raise PrivacyLeakError(findings)
