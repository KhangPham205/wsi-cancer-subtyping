"""Rebuild the Phase 16 held-out block of the V0/V4 cards of the dev-only TV2 handoff (which removed it) from committed records.

Usage: python -I reconstruct_v0v4_cards.py <handoff checkpoints dir> <target registry dir>

Sources (committed in the repo, nothing re-evaluated, the held-out lock is not touched):
- docs/vision-heldout-report.md: run id, access count 1 / reruns 0, lock-file sha256 prefix, 30 patients / 30 slides /
  5 institutions, LUAD 15 / LUSC 15, every metric with its patient-cluster bootstrap 95 % CI (3 decimals);
- AGENTS.md (Phase 16 line): ROC-AUC at 4 decimals (V4 0.8267 [0.6533, 0.9600], V0 0.7156 [0.5111, 0.8844]);
- .planning/phases/16-vision-held-out-evaluation/16-01-SUMMARY.md: access subject sha256 prefix 226dbafcb584;
- .planning/phases/16-vision-held-out-evaluation/16-VERIFICATION.md: evaluated_at 2026-10-21T06:59:19Z.
NLL/ECE are left out (the published report has no interval for them) and attention_checks is null with a reason
(the report gives no interval for the medians). The weights, checkpoint.json and every other card field are TV2's, unchanged.
"""
import copy, hashlib, json, shutil, sys
from pathlib import Path
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "src" / "ai"))
from wsi_ai.evaluation import wording
from wsi_ai.models import model_card as mc

SRC, DST = Path(sys.argv[1]), Path(sys.argv[2])
CI = "patient-cluster stratified bootstrap, B=10000, percentile"
WILSON = "Wilson score interval"


def leaf(value, lo, hi, method=CI):
    return {"value": value, "ci95": [lo, hi], "ci_method": method, "reason": None}


PUBLISHED = {
    "tcga_nsclc_v0_abmil_resnet50trunc_v1": {
        "roc_auc": leaf(0.7156, 0.5111, 0.8844),
        "balanced_accuracy": leaf(0.600, 0.433, 0.767),
        "accuracy": {**leaf(0.600, 0.433, 0.767), "wilson95": [0.423, 0.754]},
        "macro_f1": leaf(0.600, 0.417, 0.766),
        "pr_auc": {"LUAD": leaf(0.769, 0.618, 0.904), "LUSC": leaf(0.751, 0.597, 0.899)},
        "brier": {"before_t": leaf(0.227, 0.148, 0.312), "after_t": leaf(0.219, 0.148, 0.294)},
    },
    "tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1": {
        "roc_auc": leaf(0.8267, 0.6533, 0.9600),
        "balanced_accuracy": leaf(0.767, 0.600, 0.900),
        "accuracy": {**leaf(0.767, 0.600, 0.900), "wilson95": [0.591, 0.882]},
        "macro_f1": leaf(0.766, 0.598, 0.900),
        "pr_auc": {"LUAD": leaf(0.801, 0.640, 0.963), "LUSC": leaf(0.863, 0.735, 0.967)},
        "brier": {"before_t": leaf(0.184, 0.088, 0.295), "after_t": leaf(0.173, 0.101, 0.256)},
    },
}
N_PATIENTS, N_SLIDES, N_INST, COUNT = 30, 30, 5, 1

for model_id, metrics in PUBLISHED.items():
    src, dst = SRC / model_id, DST / model_id
    card = json.loads((src / "model_card.json").read_text(encoding="utf-8"))
    contract = json.loads((src / "checkpoint.json").read_text(encoding="utf-8"))
    weights_prefix = card["model"].get("weights_sha256_prefix") or card["model"]["weights_sha256"][:12]
    assert hashlib.sha256((src / "model_weights.pt").read_bytes()).hexdigest().startswith(weights_prefix)
    auc = metrics["roc_auc"]
    block = {
        "status": "evaluated",
        "label": wording.held_out_label(N_PATIENTS, N_INST, COUNT),
        "text": (f"Held-out test (site-disjoint; {N_PATIENTS} patients, {N_INST} institutions; test accessed {COUNT} time(s)): "
                 f"ROC-AUC {auc['value']:.2f} (95 % CI {auc['ci95'][0]:.2f}–{auc['ci95'][1]:.2f})"),
        "test_access_count": COUNT,
        "rerun_count": 0,
        "evaluated_at": "2026-10-21T06:59:19Z",
        "test_run_id": "20261021-0558_heldout_74321782",
        "subject_sha256_prefix": "226dbafcb584",
        "lock_file_sha256_after_prefix": "51def041de37",
        "member_weights_sha256_prefix": weights_prefix,
        "n_patients": N_PATIENTS, "n_slides": N_SLIDES, "n_institutions": N_INST,
        "class_counts": {"LUAD": 15, "LUSC": 15},
        "metrics": copy.deepcopy(metrics),
        "attention_checks": None,
        "attention_checks_reason": ("not reconstructed: the published report (docs/vision-heldout-report.md, section 7) "
                                    "gives no interval for the median rho values"),
        "reconstruction_note": ("Rebuilt 2026-12-14 by HungPham-VNU from the committed Phase 16 records because the "
                                "dev-only TV2 handoff copy of this card omits the block. ROC-AUC at 4 decimals, other "
                                "metrics at the report's 3 decimals; NLL/ECE and attention checks omitted. No new test access."),
    }
    new = mc.apply_held_out_results(card, block)
    if dst.exists():
        raise SystemExit(f"{dst} exists; refusing to overwrite")
    tmp = DST / f".tmp-{model_id}"
    shutil.copytree(src, tmp)
    (tmp / "model_card.json").write_text(json.dumps(new, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.rename(dst)
    print("wrote", model_id, "weights", weights_prefix)
