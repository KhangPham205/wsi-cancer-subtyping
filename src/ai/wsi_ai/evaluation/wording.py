"""Small-n comparison wording (09-10; D-33; DR-14, Pitfall 8). Pure functions, no I/O.

Torch-free and numpy-free (stdlib only). One implementation shared by the Phase 9 ablation report, the model card
and the Phase 16 comparisons, so a number can only be turned into a claim by the rules below.

The rules (D-33):

* ``better`` / ``worse`` only for a **confirmatory** comparison whose Holm-adjusted p is below alpha AND whose 95 % CI
  excludes 0 (both conditions). The direction is read from the CI, which must contain the reported delta.
* Any other confirmatory result reads "No detectable difference at this sample size between {a} and {b} (...)".
* A **descriptive** comparison is never worded as better or worse: code ``descriptive``, text "Descriptive only: ...".
  Phase 16 relies on this code.
* A confirmatory comparison with a missing or unusable delta, CI or p is ``undefined`` and the text names why.
* No text this module produces contains a phrase in :data:`BANNED_PHRASES` (case-insensitive); a final check raises
  ``ValueError`` if one ever slips through (defence in depth).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

#: Phrases that claim equality, equivalence, superiority or proof; never produced, tested over a grid.
BANNED_PHRASES = ("no difference", "equivalent", "outperform", "proves")
#: The comparison codes, in D-33 order.
CODES = ("better", "worse", "no_detectable_difference", "descriptive", "undefined")
#: The comparison families: only ``confirmatory`` may ever be worded better or worse.
FAMILIES = ("confirmatory", "descriptive")

CODE_BETTER, CODE_WORSE, CODE_NO_DETECTABLE_DIFFERENCE, CODE_DESCRIPTIVE, CODE_UNDEFINED = CODES
FAMILY_CONFIRMATORY, FAMILY_DESCRIPTIVE = FAMILIES

#: Prefix of every ``descriptive`` text (D-33).
DESCRIPTIVE_PREFIX = "Descriptive only: "
#: The frozen protocol's ``wording.no_difference`` string, kept consistent with the text below.
NO_DETECTABLE_DIFFERENCE_PHRASE = "no detectable difference at this sample size"
#: The a-priori detectable ΔAUROC of VISION §6 (paired SE about 0.02, development n about 120).
A_PRIORI_DETECTABLE_DELTA = 0.04
A_PRIORI_PAIRED_SE = 0.02
A_PRIORI_N_REFERENCE = 120


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _format_delta(delta: float) -> str:
    return f"{delta:+.3f}"


def _format_ci(ci95: Sequence[float]) -> str:
    return f"[{ci95[0]:.3f}, {ci95[1]:.3f}]"


def _format_p(p_adj: float) -> str:
    if p_adj < 0.001:
        return "< 0.001"
    return f"{p_adj:#.3g}"


def _stat_parts(delta: float, ci95: Sequence[float], p_adj: float | None) -> str:
    parts = [f"Δ = {_format_delta(delta)}", f"95 % CI {_format_ci(ci95)}"]
    if p_adj is not None:
        parts.append(f"Holm-adjusted p = {_format_p(p_adj)}")
    return ", ".join(parts)


def _checked(text: str) -> str:
    """Return ``text`` unless it contains a banned phrase (case-insensitive), in which case raise."""
    lowered = text.lower()
    for phrase in BANNED_PHRASES:
        if phrase in lowered:
            raise ValueError(f"wording produced a banned phrase {phrase!r}: {text!r}")
    return text


def _result(code: str, text: str) -> dict[str, str]:
    return {"code": code, "text": _checked(text)}


def _usable_ci(ci95: Any) -> bool:
    if isinstance(ci95, (str, bytes)) or not isinstance(ci95, Sequence) or len(ci95) != 2:
        return False
    return all(_is_number(x) for x in ci95) and ci95[0] <= ci95[1]


def _missing_reasons(delta: Any, ci95: Any, p_adj: Any) -> list[str]:
    reasons = []
    if not _is_number(delta):
        reasons.append("the mean difference (delta) is missing or not finite")
    if ci95 is None:
        reasons.append("the 95 % CI is missing")
    elif not _usable_ci(ci95):
        reasons.append("the 95 % CI is not a finite [low, high] pair with low <= high")
    if p_adj is None:
        reasons.append("the Holm-adjusted p is missing")
    elif not _is_number(p_adj) or not 0.0 <= p_adj <= 1.0:
        reasons.append("the Holm-adjusted p is not a finite value in [0, 1]")
    return reasons


def comparison_wording(
    *,
    a: str,
    b: str,
    metric: str,
    delta: float | None,
    ci95: Sequence[float] | None,
    p_adj: float | None,
    alpha: float,
    family: str,
) -> dict[str, str]:
    """Word the comparison "a versus b" on ``metric`` under the D-33 small-n rules.

    ``delta`` is mean(a) - mean(b); ``ci95`` the corrected 95 % CI of that difference; ``p_adj`` the Holm-adjusted p;
    ``alpha`` the pre-registered level; ``family`` is ``"confirmatory"`` or ``"descriptive"``.
    Returns ``{"code": <one of CODES>, "text": <sentence>}``. Raises ``ValueError`` for an unknown ``family`` or an
    ``alpha`` outside (0, 1); everything else that is unusable is reported as code ``undefined`` with the reason.
    """
    if family not in FAMILIES:
        raise ValueError(f"family must be one of {FAMILIES}, got {family!r}")
    if not _is_number(alpha) or not 0.0 < alpha < 1.0:
        raise ValueError(f"alpha must be a number in (0, 1), got {alpha!r}")

    if family == FAMILY_DESCRIPTIVE:
        parts = []
        if _is_number(delta):
            parts.append(f"Δ = {_format_delta(delta)}")
        if _usable_ci(ci95):
            parts.append(f"95 % CI {_format_ci(ci95)}")
        detail = f" ({', '.join(parts)})" if parts else ""
        return _result(
            CODE_DESCRIPTIVE,
            f"{DESCRIPTIVE_PREFIX}{a} versus {b} on {metric}{detail}; no significance claim is made.",
        )

    reasons = _missing_reasons(delta, ci95, p_adj)
    if not reasons:
        lo, hi = ci95[0], ci95[1]  # type: ignore[index]
        if not lo <= delta <= hi:  # type: ignore[operator]
            reasons.append("the reported delta lies outside its own 95 % CI")
    if reasons:
        return _result(CODE_UNDEFINED, f"Undefined for {a} versus {b} on {metric}: " + "; ".join(reasons) + ".")

    stats = _stat_parts(delta, ci95, p_adj)  # type: ignore[arg-type]
    significant = p_adj < alpha  # type: ignore[operator]
    if significant and lo > 0.0:
        return _result(CODE_BETTER, f"{a} scored higher than {b} on {metric} ({stats}).")
    if significant and hi < 0.0:
        return _result(CODE_WORSE, f"{a} scored lower than {b} on {metric} ({stats}).")
    return _result(CODE_NO_DETECTABLE_DIFFERENCE, f"No detectable difference at this sample size between {a} and {b} ({stats}).")
