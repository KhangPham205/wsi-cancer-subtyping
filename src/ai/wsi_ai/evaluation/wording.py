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
import numbers
import re
from collections.abc import Sequence
from typing import Any, TypeGuard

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

#: Leading words of every Phase 16 held-out number label (16 D-01).
HELD_OUT_LABEL_PREFIX = "held-out estimate"
#: First line of a synthetic run's report and card; a synthetic run never uses :data:`HELD_OUT_LABEL_PREFIX` (16 D-01).
SYNTHETIC_FIXTURE_BANNER = "SYNTHETIC FIXTURE — pipeline check only, not performance"
#: The V0 input-size confound (R-24), carried verbatim by every comparison that involves V0 (Phase 9 and Phase 16).
R24_CONFOUND_NOTE = (
    "Confound (R-24): V0 reads 256-native patches, V1-V5 read the 256→224 bicubic resize, so this comparison also "
    "contains the input-size change."
)


def _is_number(value: Any) -> TypeGuard[float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _format_delta(delta: float) -> str:
    return f"{delta:+.3f}"


def _format_ci(ci95: Sequence[float]) -> str:
    return f"[{ci95[0]:.3f}, {ci95[1]:.3f}]"


def _format_p(p_adj: float) -> str:
    """``"= 0.0123"`` (3 significant digits) or ``"< 0.001"``; includes the relation sign."""
    if p_adj < 0.001:
        return "< 0.001"
    return f"= {p_adj:#.3g}"


def _stat_parts(delta: float, ci95: Sequence[float], p_adj: float | None) -> str:
    parts = [f"Δ = {_format_delta(delta)}", f"95 % CI {_format_ci(ci95)}"]
    if p_adj is not None:
        parts.append(f"Holm-adjusted p {_format_p(p_adj)}")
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


def _usable_ci(ci95: Any) -> TypeGuard[Sequence[float]]:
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


def detectable_delta_statement(n_dev: int, *, observed_ci_half_width: float | None = None) -> str:
    """The statement of how large a ΔAUROC this study can detect (D-33, DR-14, Pitfall 8).

    Without ``observed_ci_half_width`` it is the VISION §6 estimate, explicitly labelled a-priori (about 0.04 AUROC,
    paired SE about 0.02 at about 120 development slides). With it, the statement reports the observed corrected-CI
    half-width of the paired difference (rounded to 2 decimals), computed by the caller from the stats library, so the
    claim follows the data rather than a constant. ``n_dev`` is the number of development slides.
    """
    if isinstance(n_dev, bool) or not isinstance(n_dev, numbers.Integral) or n_dev <= 0:
        raise ValueError(f"n_dev must be a positive integer, got {n_dev!r}")
    if observed_ci_half_width is None:
        return _checked(
            f"With {n_dev} development slides, the a-priori estimate (VISION §6: paired SE about "
            f"{A_PRIORI_PAIRED_SE:.2f} at about {A_PRIORI_N_REFERENCE} slides) puts the smallest detectable ΔAUROC at "
            f"about {A_PRIORI_DETECTABLE_DELTA:.2f}. This is an a-priori value, not measured from these data."
        )
    if not _is_number(observed_ci_half_width) or observed_ci_half_width < 0.0:
        raise ValueError(f"observed_ci_half_width must be a finite number >= 0, got {observed_ci_half_width!r}")
    return _checked(
        f"On the observed paired differences ({n_dev} development slides) the corrected 95 % CI half-width is "
        f"{observed_ci_half_width:.2f} AUROC, so differences smaller than about that size are not detectable here."
    )


def _positive_int(value: Any, name: str, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, numbers.Integral) or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}, got {value!r}")
    return int(value)


def held_out_label(n_patients: int, n_institutions: int, test_access_count: int) -> str:
    """The label every held-out number carries (16 D-01), always rendered from the counts.

    ``test_access_count`` is the number of times the held-out test has been accessed (>= 1 once any held-out number
    exists); it is never typed into a text by hand, so a repeated access can never read "evaluated once".
    """
    n_patients = _positive_int(n_patients, "n_patients", minimum=0)
    n_institutions = _positive_int(n_institutions, "n_institutions", minimum=0)
    test_access_count = _positive_int(test_access_count, "test_access_count", minimum=1)
    return (
        f"{HELD_OUT_LABEL_PREFIX} (site-disjoint test; {n_patients} patients, {n_institutions} institutions; "
        f"test accessed {test_access_count} time(s))"
    )


def held_out_access_line(test_access_count: int, rerun_count: int) -> str:
    """The access and rerun line of the REPORT header and the card (16 D-02)."""
    test_access_count = _positive_int(test_access_count, "test_access_count", minimum=1)
    rerun_count = _positive_int(rerun_count, "rerun_count", minimum=0)
    return f"test accessed {test_access_count} time(s); recomputed {rerun_count} time(s)"


def descriptive_comparison_wording(
    a: str,
    b: str,
    metric: str,
    delta: float | None,
    ci95: Sequence[float] | None,
    n: int,
) -> dict[str, str]:
    """Word a held-out test-set comparison "a minus b" (16 D-20): descriptive only, never ranked.

    A thin wrapper over :func:`comparison_wording` with ``family="descriptive"`` that adds the test-set context
    (``n`` = number of test units). The code is ``descriptive`` (never better, worse or no_detectable_difference) or
    ``undefined`` when ``delta`` or ``ci95`` is unusable, in which case the text names why and holds no number. A
    comparison involving V0 carries :data:`R24_CONFOUND_NOTE` verbatim. Every text passes :func:`check_heldout_text`.
    """
    n = _positive_int(n, "n", minimum=1)
    base = comparison_wording(
        a=a, b=b, metric=metric, delta=delta, ci95=ci95, p_adj=None, alpha=0.05, family="descriptive"
    )
    # The descriptive family never reports undefined (it simply omits what is missing), so the reason is built from the
    # same checker with a placeholder valid p: the Holm p is not part of a descriptive comparison.
    reasons = _missing_reasons(delta, ci95, 0.5)
    if reasons:
        return {
            "code": CODE_UNDEFINED,
            "text": check_heldout_text(f"Undefined for {a} versus {b} on {metric}: " + "; ".join(reasons) + "."),
        }
    assert base["code"] == CODE_DESCRIPTIVE
    text = (
        f"Descriptive test-set difference {a} − {b}: Δ = {_format_delta(delta)}, 95 % CI {_format_ci(ci95)} "  # type: ignore[arg-type]
        f"(not a confirmatory test; n = {n})"
    )
    if "V0" in (a, b):
        text = f"{text} {R24_CONFOUND_NOTE}"
    return {"code": CODE_DESCRIPTIVE, "text": check_heldout_text(text)}


# A clause is delimited by sentence punctuation or a line break; "validated" is allowed only in a clause that already
# contains "not" before it ("not clinically validated", "not validated explanations").
_CLAUSE_START = r"(?:^|[.;:!?\n])"
_NO_NOT_BEFORE = r"(?:(?!\bnot\b)[^.;:!?\n])*"

#: The D-30 phrase patterns for held-out text (REPORT body, published copy, card held-out block, held-out UI strings):
#: every Phase 9 phrase, then state-of-the-art, clinically proven, diagnostic accuracy, "validated" unless negated,
#: "severity" unless inside "not severity", and the once-phrase (never generated: the label counts accesses).
HELD_OUT_BANNED_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE | re.MULTILINE)
    for pattern in (
        *(re.escape(phrase) for phrase in BANNED_PHRASES),
        r"state-of-the-art",
        r"clinically proven",
        r"diagnostic accuracy",
        _CLAUSE_START + _NO_NOT_BEFORE + r"validated",
        r"(?<!not )severity",
        r"evaluated\s+once",
    )
)


def check_heldout_text(text: str) -> str:
    """Return ``text`` unchanged, or raise ``ValueError`` naming the first D-30 pattern it matches."""
    for pattern in HELD_OUT_BANNED_PATTERNS:
        if pattern.search(text):
            raise ValueError(f"held-out text matches the banned pattern {pattern.pattern!r}: {text!r}")
    return text
