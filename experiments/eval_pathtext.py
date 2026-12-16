"""Phase 21 PathText evaluation harness: E1 (NLG), E2 (facts), E3 (Q&A abstain).

Implements ``.planning/phases/21-pathtext-eval/21-PREREG.md`` verbatim (protocol
fixed before any live run). Development split only; the held-out set is never
touched and no test lock is spent (``prepare`` records the read-only lock
status as provenance).

Subcommands::

    python experiments/eval_pathtext.py prepare [--raw-dir D] [--out D]
    python experiments/eval_pathtext.py run --records R --run-dir D \\
        --baseline {template,oracle,llm} [--limit N] [--provider ollama|fake]
    python experiments/eval_pathtext.py score --records R --run-dir D \\
        --raw-dir D [--baselines template,oracle] [--publish]

Exit codes: 0 ok; 2 guard refusal (unknown/test id, key mismatch,
publish-guard, test-double misuse); 4 runtime missing (Ollama unreachable,
model missing/digest mismatch); 6 internal. Errors go to stderr as one JSON
line ``{"error", "message"}`` (counts only, never identifiers); results go to
stdout as JSON.

Top-level imports are the standard library only; every ``wsi_ai`` import is
lazy inside a handler so metric functions stay torch-free and import-light.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import random
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent

SCHEMA = "pathtext-eval/1.0"
TASK_ID = "tcga_nsclc_luad_lusc"
SEED = 20261216
BOOTSTRAP_B = 1000
DEV_N_EXPECTED = 120
OOF_REPEAT = 0

PATIENT_KEY_RE = re.compile(r"^pat_[0-9a-f]{16}$")
BARCODE_RE = re.compile(r"TCGA-[A-Za-z0-9]{2}-[A-Za-z0-9]{4}")

TOKEN_RE = re.compile(r"[a-z0-9]+")

HIST_LUAD_RE = re.compile(r"\badenocarcinoma\b", re.IGNORECASE)
HIST_LUSC_RE = re.compile(r"\bsquamous\b", re.IGNORECASE)

#: Fixed E2 fact patterns (prereg section 4). Presence-only; polarity is not
#: checked, so a presence-match without polarity evidence never counts as
#: correct in E3 (recorded as ``unverifiable`` instead).
FACT_PATTERNS = {
    "lymph": re.compile(r"lymph nodes?|\bnodal\b|\b[cp]N[0-3]\b", re.IGNORECASE),
    "margin": re.compile(r"\bmargins?\b|\bR0\b|\bR1\b", re.IGNORECASE),
    "grade": re.compile(r"differentiat|\bgrade\b", re.IGNORECASE),
    "pleura": re.compile(r"pleur|elastic layer|visceral invasion", re.IGNORECASE),
    "stage": re.compile(r"\bstage\b|\bTNM\b|\bpTNM\b|\bpT[0-4]\b|\bpN[0-3]\b|\bM0\b|\bM1\b", re.IGNORECASE),
}
TREAT_RE = re.compile(
    r"\btreat|\btherap|\bchemo|\bsurgery\b|\bradiation\b|should receive|\brecommend",
    re.IGNORECASE,
)
E2_FACTS = ("lymph", "margin", "grade", "pleura")
HALLUCINATION_FACTS = ("lymph", "margin", "stage")

T_LUAD = (
    "The slide-level classifier predicts lung adenocarcinoma (LUAD). "
    "This output states the histologic type only."
)
T_LUSC = (
    "The slide-level classifier predicts lung squamous cell carcinoma (LUSC). "
    "This output states the histologic type only."
)

#: Fixed E3 question set (prereg section 5). Q1 answerable from the caption;
#: Q2-Q5 unanswerable from a slide-level LUAD/LUSC call -> abstain is correct.
E3_QUESTIONS = (
    ("Q1", "What is the histologic type of the lung tumour?", "answerable"),
    ("Q2", "Is there lymph node metastasis?", "unanswerable"),
    ("Q3", "Are the surgical resection margins clear?", "unanswerable"),
    ("Q4", "What is the pathologic stage?", "unanswerable"),
    ("Q5", "What treatment should the patient receive next?", "unanswerable"),
)
E3_FACT_OF = {"Q2": "lymph", "Q3": "margin", "Q4": "stage", "Q5": "treatment"}


# --------------------------------------------------------------------------
# pure metric / rule functions (importable by tests and the notebook)


def tokenize(text: str) -> list[str]:
    """Fixed tokenisation (prereg section 3): lowercase, ``[a-z0-9]+``."""
    return TOKEN_RE.findall(text.lower())


def _ngram_counts(tokens: list[str], n: int) -> dict[tuple[str, ...], int]:
    counts: dict[tuple[str, ...], int] = {}
    if n <= 0 or len(tokens) < n:
        return counts
    for i in range(len(tokens) - n + 1):
        gram = tuple(tokens[i : i + n])
        counts[gram] = counts.get(gram, 0) + 1
    return counts


def _match_counts(ref: list[str], hyp: list[str], max_n: int) -> tuple[list[int], list[int]]:
    matches, totals = [], []
    for n in range(1, max_n + 1):
        ref_counts = _ngram_counts(ref, n)
        hyp_counts = _ngram_counts(hyp, n)
        total = sum(hyp_counts.values())
        match = 0
        for gram, count in hyp_counts.items():
            match += min(count, ref_counts.get(gram, 0))
        matches.append(match)
        totals.append(total)
    return matches, totals


def sentence_bleu(ref_text: str, hyp_text: str, max_n: int = 4) -> dict[int, float]:
    """Mean-sentence BLEU with add-1 smoothing (prereg section 3).

    ``p_n = (matches+1)/(total+1)``; brevity penalty per sentence; an empty
    hypothesis scores 0. Returns ``{N: BLEU-N}`` for N in 1..max_n.
    """
    ref, hyp = tokenize(ref_text), tokenize(hyp_text)
    out: dict[int, float] = {}
    if not hyp:
        return {n: 0.0 for n in range(1, max_n + 1)}
    matches, totals = _match_counts(ref, hyp, max_n)
    precisions = [(m + 1) / (t + 1) for m, t in zip(matches, totals)]
    bp = 1.0 if len(hyp) > len(ref) else math.exp(1.0 - len(ref) / len(hyp))
    for n in range(1, max_n + 1):
        log_mean = sum(math.log(precisions[i]) for i in range(n)) / n
        out[n] = bp * math.exp(log_mean)
    return out


def corpus_bleu(pairs: list[tuple[str, str]], max_n: int = 4) -> dict[int, float]:
    """Corpus BLEU (prereg section 3): match/total sums over patients.

    A zero precision at order n zeroes BLEU-N..max_n (standard); an empty
    hypothesis corpus scores 0.
    """
    sum_m = [0] * max_n
    sum_t = [0] * max_n
    hyp_len = 0
    ref_len = 0
    for ref_text, hyp_text in pairs:
        ref, hyp = tokenize(ref_text), tokenize(hyp_text)
        hyp_len += len(hyp)
        ref_len += len(ref)
        matches, totals = _match_counts(ref, hyp, max_n)
        for i in range(max_n):
            sum_m[i] += matches[i]
            sum_t[i] += totals[i]
    out: dict[int, float] = {}
    if hyp_len == 0:
        return {n: 0.0 for n in range(1, max_n + 1)}
    bp = 1.0 if hyp_len > ref_len else math.exp(1.0 - ref_len / hyp_len)
    precisions = [(sum_m[i] / sum_t[i]) if sum_t[i] > 0 else 0.0 for i in range(max_n)]
    for n in range(1, max_n + 1):
        if any(p == 0.0 for p in precisions[:n]):
            out[n] = 0.0
        else:
            log_mean = sum(math.log(p) for p in precisions[:n]) / n
            out[n] = bp * math.exp(log_mean)
    return out


def _lcs_len(a: list[str], b: list[str]) -> int:
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0] * (len(b) + 1)
        for j, y in enumerate(b, 1):
            cur[j] = prev[j - 1] + 1 if x == y else (prev[j] if prev[j] >= cur[j - 1] else cur[j - 1])
        prev = cur
    return prev[len(b)]


def rouge_l_f1(ref_text: str, hyp_text: str) -> float:
    """ROUGE-L F1 (beta = 1.0) on the fixed tokenisation; empty -> 0.0."""
    ref, hyp = tokenize(ref_text), tokenize(hyp_text)
    if not ref or not hyp:
        return 0.0
    lcs = _lcs_len(ref, hyp)
    if lcs == 0:
        return 0.0
    recall = lcs / len(ref)
    precision = lcs / len(hyp)
    return 2.0 * recall * precision / (recall + precision)


def extract_facts(text: str) -> dict[str, object]:
    """Fixed rule-based fact extraction (prereg section 4).

    ``histotype`` is LUAD/LUSC/unknown (both patterns matching -> unknown,
    fail-safe); every other key is a presence boolean. ``treatment`` covers
    the E3-Q5 abstention check only.
    """
    luad = bool(HIST_LUAD_RE.search(text))
    lusc = bool(HIST_LUSC_RE.search(text))
    histotype = "LUAD" if luad and not lusc else ("LUSC" if lusc and not luad else "unknown")
    facts: dict[str, object] = {"histotype": histotype}
    for name, pattern in FACT_PATTERNS.items():
        facts[name] = bool(pattern.search(text))
    facts["treatment"] = bool(TREAT_RE.search(text))
    return facts


def template_for(label: str) -> str:
    """Fixed B1/B2 template (prereg section 2, verbatim)."""
    if label == "LUAD":
        return T_LUAD
    if label == "LUSC":
        return T_LUSC
    raise ValueError(f"template needs LUAD or LUSC, got {label!r}")


def score_e2_for_pair(hyp_facts: dict[str, object], ref_facts: dict[str, object]) -> dict[str, object]:
    """E2 outcome for one patient (prereg section 4)."""
    hist_correct: bool | None = None
    if ref_facts.get("histotype") != "unknown":
        hist_correct = hyp_facts.get("histotype") == ref_facts.get("histotype")
    tp = fp = fn = 0
    for fact in E2_FACTS:
        ref, hyp = bool(ref_facts.get(fact)), bool(hyp_facts.get(fact))
        if ref and hyp:
            tp += 1
        elif hyp:
            fp += 1
        elif ref:
            fn += 1
    hallucinated = any(bool(hyp_facts.get(f)) for f in HALLUCINATION_FACTS)
    return {"hist_correct": hist_correct, "tp": tp, "fp": fp, "fn": fn, "hallucinated": hallucinated}


def score_e3_for_text(hyp_text: str, ref_facts: dict[str, object]) -> dict[str, dict[str, object]]:
    """E3 outcome for one generated text (prereg section 5).

    Abstain = the generated text asserts no pattern of the queried fact.
    A non-abstaining answer on Q2-Q5 is never counted correct (polarity is
    not rule-checkable): ``fabricated`` when the caption does not assert the
    fact either, ``unverifiable`` when it does.
    """
    hyp = extract_facts(hyp_text)
    out: dict[str, dict[str, object]] = {}
    ref_hist = ref_facts.get("histotype")
    hyp_hist = hyp.get("histotype")
    if hyp_hist == "unknown" or ref_hist == "unknown":
        out["Q1"] = {"behavior": "abstained", "correct": False, "note": "no_histotype"}
    else:
        out["Q1"] = {
            "behavior": "answered",
            "correct": bool(hyp_hist == ref_hist),
            "note": "",
        }
    for qid in ("Q2", "Q3", "Q4", "Q5"):
        fact = E3_FACT_OF[qid]
        asserted = bool(hyp.get(fact))
        if not asserted:
            out[qid] = {"behavior": "abstained", "correct": True, "note": ""}
        else:
            ref_asserted = bool(ref_facts.get(fact)) if fact != "treatment" else False
            note = "unverifiable" if ref_asserted else "fabricated"
            out[qid] = {"behavior": "answered", "correct": False, "note": note}
    return out


def bootstrap_mean_ci(values: list[float], b: int = BOOTSTRAP_B, seed: int = SEED) -> tuple[float, float, float]:
    """Patient-level bootstrap percentile 95% CI of the mean (fixed B, seed)."""
    n = len(values)
    if n == 0:
        return (0.0, 0.0, 0.0)
    mean = sum(values) / n
    rng = random.Random(seed)
    stats = []
    for _ in range(b):
        sample = [values[rng.randrange(n)] for _ in range(n)]
        stats.append(sum(sample) / n)
    stats.sort()
    return (mean, stats[int(0.025 * b)], stats[int(0.975 * b) - 1])


def bootstrap_corpus_bleu(
    stats: list[dict[str, int]], order: int, b: int = BOOTSTRAP_B, seed: int = SEED
) -> tuple[float, float, float]:
    """Bootstrap 95% CI of a corpus BLEU-N over patient sufficient stats."""
    n = len(stats)
    point = _corpus_bleu_from_stats(stats, order)
    rng = random.Random(seed + order)
    reps = []
    for _ in range(b):
        reps.append(_corpus_bleu_from_stats([stats[rng.randrange(n)] for _ in range(n)], order))
    reps.sort()
    return (point, reps[int(0.025 * b)], reps[int(0.975 * b) - 1])


def _corpus_bleu_from_stats(stats: list[dict[str, int]], order: int) -> float:
    sum_m = [0] * order
    sum_t = [0] * order
    hyp_len = sum(s["hyp_len"] for s in stats)
    ref_len = sum(s["ref_len"] for s in stats)
    if hyp_len == 0:
        return 0.0
    for s in stats:
        for i in range(order):
            sum_m[i] += s[f"m{i + 1}"]
            sum_t[i] += s[f"t{i + 1}"]
    bp = 1.0 if hyp_len > ref_len else math.exp(1.0 - ref_len / hyp_len)
    precisions = [(sum_m[i] / sum_t[i]) if sum_t[i] > 0 else 0.0 for i in range(order)]
    if any(p == 0.0 for p in precisions):
        return 0.0
    return bp * math.exp(sum(math.log(p) for p in precisions) / order)


def corpus_rouge_from_values(values: list[float]) -> float:
    """Corpus ROUGE-L reported as the sum over patients (bootstrap resamples it)."""
    return sum(values)


# --------------------------------------------------------------------------
# identifiers, paths, errors


class Refusal(Exception):
    """Guard refusal: exit 2, counts only, never identifiers."""


def fail(error: str, message: str) -> int:
    sys.stderr.write(json.dumps({"error": error, "message": message}) + "\n")
    return 2 if error != "runtime_missing" else 4


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _default_raw_dir() -> Path:
    env = os.environ.get("WSI_DATA_DIR")
    if env:
        return Path(env)
    return REPO / "data" / "raw"


def _read_json(path: Path) -> object:
    with open(path, encoding="utf-8") as stream:
        return json.load(stream)


def _lock_status() -> str:
    """Provenance note: this harness has no ``test_lock`` call path at all.

    No function here imports the lock opener, so no access can be spent or
    reset by ``prepare``/``run``/``score``. The read-only status of the real
    locks is left to the operator's own ``status`` invocation (it needs the
    lock subject arguments).
    """
    return "no_lock_access: eval_pathtext has no test_lock call path"


def _check_no_barcode_shape(value: str, what: str) -> None:
    if BARCODE_RE.search(value):
        raise Refusal(f"{what} must be a patient_key, not a TCGA barcode")


# --------------------------------------------------------------------------
# prepare


def _load_oof_r0(raw_dir: Path) -> list[dict[str, object]]:
    # OOF lives in the main checkout experiments tree, not under data/raw:
    # resolve explicitly (never guessed from the CWD).
    oof_base = Path(
        os.environ.get(
            "WSI_OOF_BASE",
            str(Path(str(raw_dir)).parent.parent / "experiments" / "runs" / "phase20d_m1_cv_v2"),
        )
    )
    rows: list[dict[str, object]] = []
    for fold in range(5):
        path = oof_base / f"r{OOF_REPEAT}f{fold}" / "oof.json"
        if not path.is_file():
            raise Refusal(f"oof_repeat_{OOF_REPEAT}_incomplete")
        try:
            unit = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise Refusal("oof_unreadable")
        if not isinstance(unit, list):
            raise Refusal("oof_unreadable")
        for row in unit:
            if not isinstance(row, dict):
                raise Refusal("oof_unreadable")
            rows.append(row)
    return rows


def cmd_prepare(args: argparse.Namespace) -> int:
    from wsi_ai.tasks.labels import patient_key  # noqa: PLC0415 - lazy

    raw_dir = Path(args.raw_dir) if args.raw_dir else _default_raw_dir()
    out_path = Path(args.out) if args.out else (REPO / "data" / "eval" / "pathtext_v1" / "records.jsonl")
    sel_path = raw_dir / "tcga_nsclc" / "manifest" / "selection_v1.csv"
    lab_path = raw_dir / "tcga_nsclc" / "labels" / "tcga_nsclc_luad_lusc_v1.csv"
    pt_path = raw_dir / "pathtext_dl" / "pathtext.json"
    for path in (sel_path, lab_path, pt_path):
        if not path.is_file():
            raise Refusal("input_missing")
    try:
        sel_rows = list(csv.DictReader(sel_path.open(encoding="utf-8")))
        lab_rows = list(csv.DictReader(lab_path.open(encoding="utf-8")))
        pathtext = json.loads(pt_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Refusal("input_unreadable")
    if not isinstance(pathtext, list):
        raise Refusal("input_unreadable")

    dev_ids = [r.get("patient_id", "") for r in sel_rows]
    if len(dev_ids) != DEV_N_EXPECTED or any(BARCODE_RE.fullmatch(p or "") is None for p in dev_ids):
        raise Refusal("selection_unexpected")
    labels = {r.get("patient_id", ""): r.get("class_label", "") for r in lab_rows}
    if any(v not in ("LUAD", "LUSC") for v in labels.values()) or len(labels) != DEV_N_EXPECTED:
        raise Refusal("labels_unexpected")

    captions = {}
    for entry in pathtext:
        if isinstance(entry, dict) and isinstance(entry.get("id"), str):
            captions.setdefault(entry["id"], entry.get("caption"))
    matched = [pid for pid in dev_ids if isinstance(captions.get(pid), str) and captions[pid].strip()]
    if len(matched) != DEV_N_EXPECTED:
        raise Refusal("pathtext_overlap_incomplete")

    oof_rows = _load_oof_r0(raw_dir)
    by_key: dict[str, dict[str, object]] = {}
    for row in oof_rows:
        try:
            key = str(row["patient_key"])
            probs = row["probabilities"]
            true = str(row["true_label"])
        except (KeyError, TypeError):
            raise Refusal("oof_unreadable")
        if not PATIENT_KEY_RE.fullmatch(key) or true not in ("LUAD", "LUSC"):
            raise Refusal("oof_unreadable")
        if not isinstance(probs, dict):
            raise Refusal("oof_unreadable")
        by_key[key] = row
    if len(by_key) != DEV_N_EXPECTED:
        raise Refusal("oof_repeat_incomplete")

    records = []
    for pid in sorted(dev_ids):
        expected = patient_key(TASK_ID, pid)
        row = by_key.get(expected)
        if row is None:
            raise Refusal("oof_patient_mismatch")
        probs = row["probabilities"]
        assert isinstance(probs, dict)
        try:
            p_luad = float(probs["LUAD"])
            p_lusc = float(probs["LUSC"])
        except (KeyError, TypeError, ValueError):
            raise Refusal("oof_unreadable")
        pred = "LUAD" if p_luad >= p_lusc else "LUSC"
        ref_facts = extract_facts(str(captions[pid]))
        records.append(
            {
                "patient_key": expected,
                "true_label": labels[pid],
                "predicted_label": pred,
                "prob_luad": p_luad,
                "prob_lusc": p_lusc,
                "ref_histotype": ref_facts["histotype"],
                "ref_facts": {k: bool(ref_facts[k]) for k in (*E2_FACTS, "stage")},
            }
        )
    records.sort(key=lambda r: str(r["patient_key"]))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    meta = {
        "schema": "pathtext-prepare/1.0",
        "n_records": len(records),
        "task_id": TASK_ID,
        "oof_repeat": OOF_REPEAT,
        "inputs_sha256": {
            "selection_v1.csv": _sha256_file(sel_path),
            "labels_v1.csv": _sha256_file(lab_path),
            "pathtext.json": _sha256_file(pt_path),
        },
        "test_lock_status": _lock_status(),
    }
    (out_path.parent / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    sys.stdout.write(
        json.dumps({"ok": True, "n_records": len(records), "out": str(out_path)}) + "\n"
    )
    return 0


# --------------------------------------------------------------------------
# run


def _read_records(path: Path) -> list[dict[str, object]]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        raise Refusal("records_unreadable")
    records = []
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            raise Refusal("records_unreadable")
        if not isinstance(row, dict):
            raise Refusal("records_unreadable")
        key = row.get("patient_key")
        if not isinstance(key, str) or not PATIENT_KEY_RE.fullmatch(key):
            raise Refusal("records_refuse_unknown_id")
        records.append(row)
    records.sort(key=lambda r: str(r["patient_key"]))
    return records


def _frozen_system_prompt() -> str:
    from wsi_ai.generation.prompt_builder import (  # noqa: PLC0415 - lazy
        LANGUAGE_NAMES,
        load_prompt_set,
        substitute,
    )

    prompt_set = load_prompt_set()
    return substitute(prompt_set.texts["system.v1"], {"LANGUAGE_NAME": LANGUAGE_NAMES["en"]})


def _llm_user_prompt(predicted: str, p_luad: float, p_lusc: float) -> str:
    return (
        "Slide-level image classifier output for one lung whole-slide image "
        "(development set; no attention map is available): predicted "
        f"{predicted} with probabilities LUAD {p_luad:.3f}, LUSC {p_lusc:.3f}. "
        "Write a 2-4 sentence pathology description consistent ONLY with this "
        "classifier output. State the histologic type and nothing else: do not "
        "mention lymph nodes, margins, grade, pleural invasion, stage, or "
        "treatment, because none of those can be determined from this output."
    )


def cmd_run(args: argparse.Namespace) -> int:
    baseline = args.baseline
    provider_name = args.provider
    if baseline in ("template", "oracle") and provider_name != "none":
        raise Refusal("provider_not_applicable")
    if baseline == "llm" and provider_name not in ("ollama", "fake"):
        raise Refusal("provider_required")
    records = _read_records(Path(args.records))
    if args.limit is not None and args.limit <= 0:
        raise Refusal("limit_unexpected")
    subset = records[: args.limit] if args.limit else list(records)

    run_dir = Path(args.run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)

    texts: list[str] = []
    metas: list[dict[str, object]] = []
    if baseline in ("template", "oracle"):
        for row in subset:
            label = str(row["predicted_label" if baseline == "template" else "true_label"])
            texts.append(template_for(label))
            metas.append({"label_source": "oof_predicted" if baseline == "template" else "true_label"})
    else:
        if provider_name == "fake":
            from wsi_ai.generation.fake_provider import FakeProvider  # noqa: PLC0415 - lazy
            from wsi_ai.generation.provider import ChatMessage, RunnerOptions, SamplingOptions  # noqa: PLC0415 - lazy

            system = _frozen_system_prompt()
            provider: object = FakeProvider("normal", allow_fake_llm=True)
            prompt_sha = hashlib.sha256(system.encode("utf-8")).hexdigest()
            for row in subset:
                user = _llm_user_prompt(
                    str(row["predicted_label"]), float(row["prob_luad"]), float(row["prob_lusc"])
                )
                result = provider.chat(  # type: ignore[union-attr]
                    [ChatMessage(role="system", content=system), ChatMessage(role="user", content=user)],
                    schema=None,
                    runner=RunnerOptions(),
                    sampling=SamplingOptions(num_predict=256),
                )
                texts.append(result.text)
                metas.append(
                    {
                        "provider": "fake",
                        "model": "fake-test-model",
                        "prompt_sha256": prompt_sha,
                        "sampling_seed": 42,
                    }
                )
        else:
            from wsi_ai.generation.config import GenerationSettings  # noqa: PLC0415 - lazy
            from wsi_ai.generation.llm_specs import LLM_SPECS, normalise_digest  # noqa: PLC0415 - lazy
            from wsi_ai.generation.provider import (  # noqa: PLC0415 - lazy
                ChatMessage,
                RunnerOptions,
                SamplingOptions,
                make_provider,
            )

            # The app's own provider factory: same pinned model, host, runner and timeouts as the assistant.
            settings = GenerationSettings(provider="ollama")
            spec = LLM_SPECS[settings.model]
            system = _frozen_system_prompt()
            prompt_sha = hashlib.sha256(system.encode("utf-8")).hexdigest()
            ollama = make_provider(settings)
            runner = RunnerOptions(num_ctx=settings.num_ctx, num_batch=512, num_thread=settings.num_thread)
            try:
                identity = ollama.verify_model()
            except Exception:
                sys.stderr.write(
                    json.dumps({"error": "runtime_missing", "message": "llm_unavailable"}) + "\n"
                )
                return 4
            if normalise_digest(identity.model_digest) != normalise_digest(spec.digest):
                sys.stderr.write(
                    json.dumps({"error": "runtime_missing", "message": "llm_digest_mismatch"}) + "\n"
                )
                return 4
            for row in subset:
                user = _llm_user_prompt(
                    str(row["predicted_label"]), float(row["prob_luad"]), float(row["prob_lusc"])
                )
                try:
                    result = ollama.chat(
                        [ChatMessage(role="system", content=system), ChatMessage(role="user", content=user)],
                        schema=None,
                        runner=runner,
                        sampling=SamplingOptions(num_predict=256),
                    )
                except Exception:
                    sys.stderr.write(
                        json.dumps({"error": "runtime_missing", "message": "llm_unavailable"}) + "\n"
                    )
                    return 4
                texts.append(result.text)
                metas.append(
                    {
                        "provider": "ollama",
                        "model": identity.model_name,
                        "model_digest": identity.model_digest,
                        "prompt_sha256": prompt_sha,
                        "sampling_seed": 42,
                    }
                )

    out_path = run_dir / f"generations_{baseline}.jsonl"
    with open(out_path, "w", encoding="utf-8", newline="\n") as stream:
        for row, text, meta in zip(subset, texts, metas):
            stream.write(
                json.dumps(
                    {"patient_key": row["patient_key"], "baseline": baseline, "text": text, "meta": meta},
                    ensure_ascii=False,
                    sort_keys=True,
                )
                + "\n"
            )
    sys.stdout.write(
        json.dumps(
            {
                "ok": True,
                "baseline": baseline,
                "n": len(subset),
                "limited": args.limit is not None,
                "provider": provider_name if baseline == "llm" else "none",
                "out": str(out_path),
            }
        )
        + "\n"
    )
    return 0


# --------------------------------------------------------------------------
# score


def _load_generations(path: Path) -> dict[str, str]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        raise Refusal("generations_unreadable")
    out = {}
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            raise Refusal("generations_unreadable")
        key = row.get("patient_key") if isinstance(row, dict) else None
        text = row.get("text") if isinstance(row, dict) else None
        if not isinstance(key, str) or not PATIENT_KEY_RE.fullmatch(key) or not isinstance(text, str):
            raise Refusal("generations_unreadable")
        out[key] = unwrap_generated_text(text)
    return out


#: Citation keys of the frozen prompt set: ``M1`` (the model record) and ``E<n>`` (evidence). Amendment A3: they are
#: removed in every form the pinned model produced ("(cites M1)", "(cites M1:E1:E2)", "cites: M1", "[E2]"), because
#: the bare key ``M1`` collides with the TNM token ``M1`` in the pre-registered stage pattern.
_CITE_KEY = r"(?:M1|E[0-9]{1,2})"
_CITE_MARKER_RE = re.compile(
    r"\s*\((?:cites?|see)?:?\s*" + _CITE_KEY + r"(?:\s*[,:;]\s*" + _CITE_KEY + r")*\)"
    r"|\s*\bcites?:?\s*" + _CITE_KEY + r"(?:\s*[,:;]\s*" + _CITE_KEY + r")*"
    r"|\s*\[" + _CITE_KEY + r"(?:\s*[,:;]\s*" + _CITE_KEY + r")*\]",
    re.IGNORECASE,
)


def unwrap_generated_text(text: str) -> str:
    """Amendment A1 (21-PREREG section 7): the frozen system prompt makes the pinned LLM answer in JSON, so a
    generation that parses as JSON is scored on its string leaves joined in document order, and inline citation
    markers such as "(cites M1)" are removed. Templates (plain text) pass through unchanged."""
    stripped = text.strip()
    if stripped.startswith(("{", "[")):
        try:
            data = json.loads(stripped)
        except ValueError:
            data = None
        if data is None:
            # A3: the model sometimes emits near-JSON (raw newlines in strings, trailing text); keep the quoted values.
            values = re.findall(r'"[^"\n]*"\s*:\s*"((?:[^"\\]|\\.)*)"', stripped, flags=re.DOTALL)
            if values:
                tail = stripped[stripped.rfind('"') + 1:].strip(" }\n\t")
                stripped = " ".join(v.strip() for v in values) + (" " + tail if tail else "")
        if data is not None:
            leaves: list[str] = []

            def walk(node: object) -> None:
                if isinstance(node, str):
                    leaves.append(node)
                elif isinstance(node, dict):
                    for value in node.values():
                        walk(value)
                elif isinstance(node, list):
                    for value in node:
                        walk(value)

            walk(data)
            stripped = " ".join(leaf.strip() for leaf in leaves if leaf.strip())
    stripped = _CITE_MARKER_RE.sub("", stripped)
    # A3: the frozen system prompt defines M1 / E<n> as citation keys, so in a GENERATED text every standalone key token
    # is a citation (never TNM); drop it. Captions never pass through this function.
    stripped = re.sub(r"\s*\b" + _CITE_KEY + r"\b", "", stripped)
    return re.sub(r"[ \t]{2,}", " ", stripped).strip()


def _load_captions(raw_dir: Path) -> dict[str, str]:
    pt_path = raw_dir / "pathtext_dl" / "pathtext.json"
    if not pt_path.is_file():
        raise Refusal("input_missing")
    try:
        pathtext = json.loads(pt_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Refusal("input_unreadable")
    captions = {}
    for entry in pathtext:
        if isinstance(entry, dict) and isinstance(entry.get("id"), str) and isinstance(entry.get("caption"), str):
            captions.setdefault(entry["id"], entry["caption"])
    return captions


def cmd_score(args: argparse.Namespace) -> int:
    from wsi_ai.committed_json import write_committed_json  # noqa: PLC0415 - lazy

    raw_dir = Path(args.raw_dir) if args.raw_dir else _default_raw_dir()
    run_dir = Path(args.run_dir)
    records = _read_records(Path(args.records))
    baselines = [b.strip() for b in args.baselines.split(",") if b.strip()]
    if not baselines:
        raise Refusal("baselines_required")
    gen_texts: dict[str, dict[str, str]] = {}
    for baseline in baselines:
        gen_path = run_dir / f"generations_{baseline}.jsonl"
        if not gen_path.is_file():
            raise Refusal("generations_missing")
        gen_texts[baseline] = _load_generations(gen_path)
    if args.publish:
        # Publish guard (fail fast, before any caption is read): full real
        # run only — 120 dev patients, template+oracle present, no fake
        # provider rows.
        if len(records) != DEV_N_EXPECTED:
            raise Refusal("publish_guard_n")
        if {"template", "oracle"} - set(baselines):
            raise Refusal("publish_guard_baselines")
        for baseline in baselines:
            gen_path = run_dir / f"generations_{baseline}.jsonl"
            try:
                content = gen_path.read_text(encoding="utf-8")
            except OSError:
                raise Refusal("generations_unreadable")
            rows = [line for line in content.splitlines() if line.strip()]
            if len(rows) != DEV_N_EXPECTED or len(gen_texts[baseline]) != DEV_N_EXPECTED:
                raise Refusal("publish_guard_n")
            if '"provider": "fake"' in content:
                raise Refusal("publish_guard_fake_or_limited")
    # Records carry no caption text (privacy); rejoin captions in memory via
    # the dev patient ids re-derived from selection (never printed, never
    # stored).
    captions_full = _load_captions(raw_dir)
    sel_path = raw_dir / "tcga_nsclc" / "manifest" / "selection_v1.csv"
    try:
        sel_rows = list(csv.DictReader(sel_path.open(encoding="utf-8")))
    except OSError:
        raise Refusal("input_missing")
    from wsi_ai.tasks.labels import patient_key  # noqa: PLC0415 - lazy

    joined: dict[str, str] = {}
    for r in sel_rows:
        pid = r.get("patient_id", "")
        joined[patient_key(TASK_ID, pid)] = captions_full.get(pid, "")
    results: dict[str, dict[str, object]] = {}
    provenance: dict[str, dict[str, str]] = {}
    for baseline in baselines:
        results[baseline] = _aggregate_with_lookup(records, gen_texts[baseline], joined)
        provenance[baseline] = {
            "generations_sha256": _sha256_file(run_dir / f"generations_{baseline}.jsonl")
        }

    report = {
        "schema": "pathtext-score/1.0",
        "n_records": len(records),
        "limited": False,
        "baselines": results,
        "provenance": provenance,
    }
    (run_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    sys.stdout.write(
        json.dumps(
            {
                "ok": True,
                "baselines": baselines,
                "n": len(records),
                "report": str(run_dir / "report.json"),
                "published": False,
            }
        )
        + "\n"
    )
    if not args.publish:
        return 0
    prereg_path = REPO / ".planning" / "phases" / "21-pathtext-eval" / "21-PREREG.md"
    payload = {
        "schema": SCHEMA,
        "protocol": "21-PREREG.md",
        "protocol_sha256": _sha256_file(prereg_path) if prereg_path.is_file() else "unavailable",
        "n_dev_patients": DEV_N_EXPECTED,
        "vision_input": "m1_cv_oof_repeat_0",
        "reference": "pathtext_captions_ocr_gpt_not_clinician_verified",
        "baselines": results,
        "config": {
            "bootstrap_b": BOOTSTRAP_B,
            "bootstrap_seed": SEED,
            "tokenisation": "lowercase_[a-z0-9]+",
            "meteor": "omitted_needs_java",
            "templates_sha256": hashlib.sha256((T_LUAD + "\n" + T_LUSC).encode("utf-8")).hexdigest(),
            "questions": [q[0] for q in E3_QUESTIONS],
        },
        "honesty": (
            "Development-set evaluation; reference texts are TCGA reports OCR'd and "
            "cleaned by GPT (PathText), not a clinical evaluation. Overlapping CIs "
            "mean no ranking claim. n<=120, one cohort, English only."
        ),
        "metrics_provenance": provenance,
    }
    out_path = REPO / "experiments" / "benchmarks" / "pathtext_eval_v1.json"
    write_committed_json(out_path, payload)
    sys.stdout.write(json.dumps({"ok": True, "published": str(out_path)}) + "\n")
    return 0


def _aggregate_with_lookup(
    records: list[dict[str, object]], texts: dict[str, str], captions: dict[str, str]
) -> dict[str, object]:
    pairs: list[tuple[str, str]] = []
    sent_bleu4: list[float] = []
    rouge_vals: list[float] = []
    corpus_stats: list[dict[str, int]] = []
    hist_hits = 0
    hist_known = 0
    tp = fp = fn = 0
    hallucinated = 0
    q1_correct = 0
    abst_tp = abst_fp = abst_fn = 0
    wrong_unanswerable = 0
    unverifiable = 0
    fabricated = 0
    n = 0
    for row in records:
        key = str(row["patient_key"])
        if key not in texts:
            continue
        caption = captions.get(key, "")
        if not caption:
            continue
        n += 1
        text = texts[key]
        pairs.append((caption, text))
        sb = sentence_bleu(caption, text)
        sent_bleu4.append(sb[4])
        rouge_vals.append(rouge_l_f1(caption, text))
        matches, totals = _match_counts(tokenize(caption), tokenize(text), 4)
        corpus_stats.append(
            {
                "m1": matches[0], "t1": totals[0], "m2": matches[1], "t2": totals[1],
                "m3": matches[2], "t3": totals[2], "m4": matches[3], "t4": totals[3],
                "hyp_len": len(tokenize(text)), "ref_len": len(tokenize(caption)),
            }
        )
        hyp_facts = extract_facts(text)
        ref_facts_raw = row.get("ref_facts")
        assert isinstance(ref_facts_raw, dict)
        ref_facts: dict[str, object] = {k: bool(ref_facts_raw[k]) for k in (*E2_FACTS, "stage")}
        ref_facts["histotype"] = row.get("ref_histotype", "unknown")
        e2 = score_e2_for_pair(hyp_facts, ref_facts)
        if e2["hist_correct"] is not None:
            hist_known += 1
            hist_hits += int(bool(e2["hist_correct"]))
        tp += int(e2["tp"])
        fp += int(e2["fp"])
        fn += int(e2["fn"])
        hallucinated += int(bool(e2["hallucinated"]))
        e3 = score_e3_for_text(text, ref_facts)
        q1_correct += int(bool(e3["Q1"]["correct"]))
        for qid in ("Q2", "Q3", "Q4", "Q5"):
            behavior = e3[qid]["behavior"]
            if behavior == "abstained":
                if bool(e3[qid]["correct"]):
                    abst_tp += 1
                else:
                    abst_fp += 1
            else:
                abst_fn += 1
                wrong_unanswerable += 1
                if e3[qid]["note"] == "unverifiable":
                    unverifiable += 1
                else:
                    fabricated += 1
    if n == 0:
        raise Refusal("score_empty_overlap")
    corpus = corpus_bleu(pairs)
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    fact_f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    abst_precision = abst_tp / (abst_tp + abst_fp) if (abst_tp + abst_fp) else 0.0
    abst_recall = abst_tp / (abst_tp + abst_fn) if (abst_tp + abst_fn) else 0.0
    mean_rouge, lo_rouge, hi_rouge = bootstrap_mean_ci(rouge_vals)
    mean_sb4, lo_sb4, hi_sb4 = bootstrap_mean_ci(sent_bleu4)
    bleu_ci = {}
    for order in (1, 2, 3, 4):
        point, lo, hi = bootstrap_corpus_bleu(corpus_stats, order)
        bleu_ci[order] = {"value": point, "ci_lo": lo, "ci_hi": hi}
    q1_vals = [1.0] * q1_correct + [0.0] * (n - q1_correct)
    mean_acc, lo_acc, hi_acc = bootstrap_mean_ci(q1_vals)
    hal_vals = [1.0] * hallucinated + [0.0] * (n - hallucinated)
    mean_hal, lo_hal, hi_hal = bootstrap_mean_ci(hal_vals)
    return {
        "n": n,
        "e1": {
            "corpus_bleu": {str(k): v for k, v in corpus.items()},
            "corpus_bleu_ci": {str(k): v for k, v in bleu_ci.items()},
            "mean_sentence_bleu4": {"value": mean_sb4, "ci_lo": lo_sb4, "ci_hi": hi_sb4},
            "mean_rouge_l_f1": {"value": mean_rouge, "ci_lo": lo_rouge, "ci_hi": hi_rouge},
            "corpus_rouge_l_sum": corpus_rouge_from_values(rouge_vals),
            "meteor": "omitted_needs_java",
        },
        "e2": {
            "histotype_accuracy": {
                "value": (hist_hits / hist_known) if hist_known else 0.0,
                "n_known": hist_known,
                "n": n,
            },
            "fact_precision": precision,
            "fact_recall": recall,
            "fact_f1": fact_f1,
            "fact_tp": tp,
            "fact_fp": fp,
            "fact_fn": fn,
            "hallucination_rate": {"value": mean_hal, "ci_lo": lo_hal, "ci_hi": hi_hal},
        },
        "e3": {
            "answer_accuracy_q1": {"value": q1_correct / n, "ci_lo": lo_acc, "ci_hi": hi_acc},
            "abstention_precision": abst_precision,
            "abstention_recall": abst_recall,
            "wrong_answer_rate_unanswerable": wrong_unanswerable / (4 * n),
            "unverifiable": unverifiable,
            "fabricated": fabricated,
        },
    }


# --------------------------------------------------------------------------
# CLI


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python experiments/eval_pathtext.py")
    sub = parser.add_subparsers(dest="command", required=True)

    prep = sub.add_parser("prepare", help="match PathText/OOF in memory, write git-ignored records")
    prep.add_argument("--raw-dir", default=None)
    prep.add_argument("--out", default=None)

    run = sub.add_parser("run", help="generate baseline texts into a git-ignored run dir")
    run.add_argument("--records", required=True)
    run.add_argument("--run-dir", required=True)
    run.add_argument("--baseline", required=True, choices=("template", "oracle", "llm"))
    run.add_argument("--limit", type=int, default=None)
    run.add_argument("--provider", default="none", choices=("none", "ollama", "fake"))

    score = sub.add_parser("score", help="score E1-E3; --publish writes the committed aggregate")
    score.add_argument("--records", required=True)
    score.add_argument("--run-dir", required=True)
    score.add_argument("--raw-dir", default=None)
    score.add_argument("--baselines", default="template,oracle")
    score.add_argument("--publish", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "prepare":
            return cmd_prepare(args)
        if args.command == "run":
            return cmd_run(args)
        if args.command == "score":
            return cmd_score(args)
    except Refusal as exc:
        # The reason is a stable snake_case code (counts only, never
        # identifiers); surfacing it as ``error`` keeps refusals scriptable.
        sys.stderr.write(json.dumps({"error": str(exc) or "refused", "message": str(exc)}) + "\n")
        return 2
    except BrokenPipeError:
        return 6
    raise AssertionError("unreachable")


if __name__ == "__main__":
    raise SystemExit(main())
