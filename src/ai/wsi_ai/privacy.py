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
  all legitimate in public text.  :data:`PATH_LIKE` is anchored instead: every alternative
  needs a token boundary (start of text, whitespace, a quote, or one of ``( = , ; : [ { < > |``
  and the backtick) so ``label:/abs/path`` and ``[/abs/path]`` are caught, and the repo-root
  alternatives also fire after a path separator (``../../data/raw``, ``foo/data/x``).
* The walker is fail-closed (06-REVIEW WR-03): it inspects every Mapping, list, tuple, set,
  frozenset and bytes value it is handed and raises :class:`TypeError` for any other non-scalar
  type, because reporting "clean" for data that was never inspected is false assurance.
* Barcodes and UUIDs use ASCII alphanumeric lookarounds rather than ``\\b``:
  ``\\b`` does not fire after ``_``, so ``slide_TCGA-..`` would slip through
  (RESEARCH C4).
* The scan keeps no state beyond the compiled module-level patterns, so it is
  safe to call from several threads.

Artifact policy (R-43, XR-09, D-56)
-----------------------------------
One module, two profiles; every writer of a JSON artifact uses exactly one and checks
**before** writing.

* *Committed JSON* (tracked in git: benchmarks, pilot summaries, spike results) uses
  :func:`assert_committed_json_clean`: role labels, aggregates, sha256 digests and
  :func:`artifact_ref` citations only.
* *Git-ignored registries* (``data/splits/**``, ``experiments/runs/**``) use
  :func:`assert_public_payload_clean` with the default ``forbid_internal_ids=False``.

Committed JSON cites a git-ignored artifact only through :func:`artifact_ref`, never by path.
"""

from __future__ import annotations

import numbers
import re
from collections.abc import Callable, Collection, Mapping, Set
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

#: Token boundary for :data:`PATH_LIKE`: start of text, or a preceding whitespace / quote / ``(`` /
#: ``=`` / ``,`` / ``;`` / ``:`` / ``[`` / ``{`` / ``<`` / ``>`` / ``|`` / backtick.
_B = r"""(?:^|(?<=[\s"'(=,;:\[{<>|`]))"""
#: Boundary that also accepts a path separator (repo-root segments inside a longer path).
_BS = r"""(?:^|(?<=[\s"'(=,;:\[{<>|`/\\]))"""

#: Anchored filesystem-path detector (no bare "contains /" rule).  Alternatives, in order: absolute
#: POSIX root (>= 2 segments, never ``/api/``), Windows drive, UNC share, ``~``/``~user`` home,
#: ``$HOME/`` and ``%VAR%`` forms, ``file://``, ``./`` and ``../`` relative paths, a repo-root
#: segment (``data/``, ``tcga_nsclc/``, ``experiments/runs/``) after any boundary or separator,
#: and slide / table / tensor file names.  Names and flags are an additive contract (Phase 13).
PATH_LIKE = re.compile(
    rf"""
    {_B}/(?!api/){_SEG}(?:/{_SEG})+                              # absolute POSIX root, >= 2 segments
  | (?<![A-Za-z0-9])[A-Za-z]:[\\/]                               # Windows drive root (not the s:/ of https://)
  | {_B}\\\\[^\s\\/]+\\                                       # UNC share (a comment must not end in a backslash)
  | {_B}~(?:[A-Za-z_][A-Za-z0-9._-]*)?/                          # home, ~user (not the ~3/4 of prose)
  | (?<![A-Za-z0-9])file://                                      # file URL
  | (?<![A-Za-z0-9])\$HOME/                                      # $HOME form
  | (?<![A-Za-z0-9])%\w+%[\\/]                                    # %VAR%\\ or %VAR%/ form
  | {_BS}\.{{1,2}}/{_SEG}                                        # ./x and ../x relative paths
  | {_BS}(?:data|tcga_nsclc|experiments/runs)/                   # repo roots, also after a path separator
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


#: R-27 patient pseudonym ``pat_<16 hex>``.  Belongs in registries; committed JSON refuses it.
PATIENT_KEY = re.compile(r"(?<![A-Za-z0-9])pat_[0-9a-f]{16}(?![A-Za-z0-9])")

#: The git-ignored run root, written as a path at a token boundary (committed profile only).
#: ``data/`` is already a :data:`PATH_LIKE` anchor, so both registry roots are caught.
_RUNS_PATH = re.compile(r"(?:^|(?<=[\s\"'(=,;]))experiments/runs/", re.IGNORECASE)

#: Logical name of a git-ignored artifact: the file stem, no directory, ``.`` or extension.
#: Use ``fullmatch`` and the :data:`ARTIFACT_NAME_MAX` length bound.
ARTIFACT_NAME = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*")
ARTIFACT_NAME_MAX = 64

#: A sha256 hex digest (``fullmatch``).
ARTIFACT_SHA256 = re.compile(r"[0-9a-f]{64}")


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


def _is_scalar(node: object) -> bool:
    """Values that cannot carry text: None, bool, numbers (incl. numpy scalars) and 0-d numpy scalars."""
    if node is None or isinstance(node, (bool, numbers.Number)):
        return True
    # numpy.bool_ is not a registered Number; recognise numpy scalars without importing numpy.
    return type(node).__module__ == "numpy" and getattr(node, "shape", None) == ()


def _walk_payload(
    obj: object,
    kinds_of: Callable[[str, str | None], list[str]],
    mapping_kinds: Callable[[Mapping], list[str]] | None = None,
) -> list[PrivacyFinding]:
    """Shared walker: strings go through ``kinds_of(text, field)``, mappings through ``mapping_kinds``.

    Both profiles use it, so a pointer means the same thing in either (a key that itself
    leaks is rendered as ``*key<n>``, its 0-based position).  The result is de-duplicated
    and sorted.

    Fail-closed (06-REVIEW WR-03): every Mapping, list, tuple, set, frozenset, str and
    bytes/bytearray is inspected (bytes are decoded as UTF-8 with ``errors="replace"``);
    None, bool and numbers are skipped; any other type raises :class:`TypeError` naming the
    type, never a clean result for data that was not looked at.
    """
    found: set[tuple[str, str]] = set()

    def walk(node: object, pointer: str, field: str | None) -> None:
        if isinstance(node, str):
            for kind in kinds_of(node, field):
                found.add((pointer, kind))
        elif isinstance(node, (bytes, bytearray)):
            for kind in kinds_of(bytes(node).decode("utf-8", errors="replace"), field):
                found.add((pointer, kind))
        elif isinstance(node, Mapping):
            if mapping_kinds is not None:
                for kind in mapping_kinds(node):
                    found.add((pointer, kind))
            for position, (key, value) in enumerate(node.items()):
                walk(value, f"{pointer}/{_key_token(key, position, pointer)}", key if isinstance(key, str) else None)
        elif isinstance(node, (list, tuple)):
            for index, value in enumerate(node):
                walk(value, f"{pointer}/{index}", field)
        elif isinstance(node, Set):
            for index, value in enumerate(sorted(node, key=repr)):
                walk(value, f"{pointer}/{index}", field)
        elif _is_scalar(node):
            return
        else:
            raise TypeError(f"unscannable payload type {type(node).__name__}")

    def _key_token(key: object, position: int, pointer: str) -> str:
        """Scan a mapping key and return its pointer token (``*key<n>`` when the key leaks or is opaque)."""
        if isinstance(key, (str, bytes, bytearray)):
            text = key if isinstance(key, str) else bytes(key).decode("utf-8", errors="replace")
            key_kinds = kinds_of(text, None)
            if key_kinds:
                token = f"*key{position}"
                for kind in key_kinds:
                    found.add((f"{pointer}/{token}", kind))
                return token
            return _pointer_token(text)
        if _is_scalar(key):
            return _pointer_token(key)
        # A tuple / frozenset / other hashable key: inspect it (TypeError if unscannable); never print it.
        token = f"*key{position}"
        walk(key, f"{pointer}/{token}", None)
        return token

    walk(obj, "", None)
    return [PrivacyFinding(pointer, kind) for pointer, kind in sorted(found)]


def scan_public_payload(
    obj: object,
    *,
    url_fields: Collection[str] = (),
    forbid_internal_ids: bool = False,
) -> list[PrivacyFinding]:
    """Scan a JSON-like payload for identifier leaks.

    Walks mappings (keys *and* values), lists, tuples, sets and frozensets, decodes bytes, and skips
    None / bool / numbers; any other type raises :class:`TypeError` (fail-closed, WR-03).
    URLs and DOIs are allowed only in a value whose nearest enclosing key is in
    ``url_fields``; elsewhere they are ``URL_OUTSIDE_ALLOWED_FIELD``.
    ``INTERNAL_ID`` is reported only with ``forbid_internal_ids=True``.

    Findings carry a JSON pointer and a kind only.  A dict key that itself leaks is
    rendered as ``*key<n>`` (its 0-based position) in every pointer under it, so no
    pointer contains leaked text.  The result is de-duplicated and sorted.

    This is the *git-ignored registry* profile with the defaults, and the check for model
    cards, PDFs and LLM prompts with ``forbid_internal_ids=True``.  It never emits
    ``PATIENT_KEY`` or ``ARTIFACT_REF`` (see :func:`scan_committed_json`).
    """
    allowed = frozenset(url_fields)

    def kinds_of(text: str, field: str | None) -> list[str]:
        return _scan_string(text, field, allowed, forbid_internal_ids)

    return _walk_payload(obj, kinds_of)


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


# --------------------------------------------------------------------------- committed-JSON profile (R-43)
def _valid_artifact_name(name: object) -> bool:
    return isinstance(name, str) and len(name) <= ARTIFACT_NAME_MAX and ARTIFACT_NAME.fullmatch(name) is not None


def _valid_artifact_sha256(sha256: object) -> bool:
    return isinstance(sha256, str) and ARTIFACT_SHA256.fullmatch(sha256) is not None


def artifact_ref(name: str, sha256: str) -> dict[str, str]:
    """Return ``{"artifact": name, "sha256": sha256}`` after validating both (D-56).

    Committed JSON refers to a git-ignored artifact only this way, never by path.  Mapping a
    name back to a file is the reading code's job (through ``wsi_ai.runtime.paths``), never
    the JSON's.  Raises :class:`ValueError`; the message never echoes the offending value.
    """
    if not _valid_artifact_name(name):
        raise ValueError(
            f"artifact name must match {ARTIFACT_NAME.pattern} and be at most {ARTIFACT_NAME_MAX} characters"
        )
    if not _valid_artifact_sha256(sha256):
        raise ValueError("artifact sha256 must be 64 lowercase hex characters")
    return {"artifact": name, "sha256": sha256}


def _committed_string_kinds(text: str, field: str | None) -> list[str]:
    kinds = _scan_string(text, field, frozenset(), True)
    if PATIENT_KEY.search(text):
        kinds.append("PATIENT_KEY")
    if _RUNS_PATH.search(text):
        kinds.append("PATH_LIKE")
    return kinds


def _committed_mapping_kinds(mapping: Mapping) -> list[str]:
    if "artifact" not in mapping:
        return []
    well_formed = (
        set(mapping) == {"artifact", "sha256"}
        and _valid_artifact_name(mapping["artifact"])
        and _valid_artifact_sha256(mapping["sha256"])
    )
    return [] if well_formed else ["ARTIFACT_REF"]


def scan_committed_json(obj: object) -> list[PrivacyFinding]:
    """The *committed JSON* profile (R-43): what may be tracked in git.

    Equal to ``scan_public_payload(obj, forbid_internal_ids=True)`` plus three committed-only
    checks: a ``PATIENT_KEY``, ``experiments/runs/`` written as a path (kind ``PATH_LIKE``), and
    every mapping holding an ``artifact`` key being exactly ``{artifact, sha256}`` with a valid
    name and digest (kind ``ARTIFACT_REF``, pointed at the mapping).  Findings carry a pointer and
    a kind only, are sorted and de-duplicated.
    """
    return _walk_payload(obj, _committed_string_kinds, _committed_mapping_kinds)


def assert_committed_json_clean(obj: object) -> None:
    """Raise :class:`PrivacyLeakError` if :func:`scan_committed_json` finds anything."""
    findings = scan_committed_json(obj)
    if findings:
        raise PrivacyLeakError(findings)
