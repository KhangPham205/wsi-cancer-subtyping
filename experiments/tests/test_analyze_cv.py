"""``experiments/analyze_cv.py`` on a SYNTHETIC completed CV run (07-15).

The cohort is the D-17 world of ``site_cohort_fixtures`` (8 sites, 2 held-out, a reduced 3-fold x 2-repeat CV).
Nothing here is a performance claim: the numbers only prove that the pipeline arranges, labels and writes them.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from site_cohort_fixtures import (
    make_v2_protocol,
    run_cv_world,
    run_freeze_cli,
    write_v0_config,
)
from wsi_ai.evaluation.cv_analysis import SYNTHETIC_BANNER

import analyze_cv
import run_cv

#: Deterministic synthetic acquisition table: three scanners spread over the eight sites.
SCANNER_OF_SITE = {"S00": "SCN-A", "S01": "SCN-A", "S02": "SCN-B", "S03": "SCN-B", "S04": "SCN-C", "S05": "SCN-C"}
SMALL = ["--n-boot", "100", "--probe-permutations", "10"]


def write_qc_csv(world, path: Path | None = None) -> Path:
    """A synthetic ``slides_qc.csv`` (only the columns the analysis reads plus the D-43 header)."""
    from cv_common import QC_REQUIRED_COLUMNS

    path = path or world.tmp / "slides_qc.csv"
    lines = [",".join(QC_REQUIRED_COLUMNS)]
    for i, sample in enumerate(world.dataset.samples):
        cells = {
            "slide_id": sample.slide_id,
            "split": sample.split or "",
            "site_id": sample.site_id or "",
            "mpp_x": "0.25",
            "mag_class": (sample.extra or {}).get("mag_class", "40x"),
            "scanner_id": SCANNER_OF_SITE.get(sample.site_id or "", "SCN-D"),
            "scan_year": str(2010 + i % 3),
            "compression": (sample.extra or {}).get("compression", "JPEG"),
            "est_tissue_patches": "100",
            "qc_status": "ok",
        }
        lines.append(",".join(cells[c] for c in QC_REQUIRED_COLUMNS))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def completed_run(tmp_path, capsys):
    """Freeze, amend, train the reduced CV of the synthetic world; return ``(world, run_dir)``."""
    world = run_cv_world(tmp_path)
    done = run_freeze_cli(world)
    assert done.returncode == 0, done.stderr
    world.v2 = make_v2_protocol(world)
    world.cfg_path = write_v0_config(world, world.v2)
    assert run_cv.main(["--config", str(world.cfg_path), *SMALL]) == 0  # finishes with its own (reduced) analysis
    capsys.readouterr()
    (run_dir,) = sorted(p for p in tmp_path.iterdir() if p.is_dir() and "_cv_v0_" in p.name)
    return world, run_dir


def analyze(args, capsys):
    """``analyze_cv.main`` in-process; returns ``(exit code, stdout, stderr)``."""
    code = analyze_cv.main([str(a) for a in args])
    out = capsys.readouterr()
    return code, out.out, out.err


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def written_files(run_dir: Path) -> list[Path]:
    """Every file ``analyze_cv`` writes inside a run directory."""
    names = ["cv/summary.json", "REPORT.md"]
    found = [run_dir / n for n in names]
    found += sorted((run_dir / "calibration").glob("*.json"))
    found += sorted((run_dir / "bias").glob("*.json"))
    return found


# ---------------------------------------------------------------- Task 1: the tracer
def test_analyze_cv_end_to_end_synthetic(tmp_path, capsys):
    world, run_dir = completed_run(tmp_path, capsys)
    qc = write_qc_csv(world)
    code, out, err = analyze(["--run", run_dir.name, "--qc-csv", qc, *SMALL], capsys)
    assert code == 0, err[-3000:]
    stdout = json.loads(out)
    assert stdout["honesty_level"] == "SYNTHETIC-TESTED" and stdout["test_ids_absent"] is True

    summary = read_json(run_dir / "cv" / "summary.json")
    assert {
        "variant", "label", "n_patients", "n_slides", "class_counts", "n_institutions", "metrics", "pooled_oof",
        "best_epoch_distribution", "stopped_early_count", "epoch_seconds", "test_access_count",
    } <= set(summary)
    assert summary["label"] == SYNTHETIC_BANNER
    assert summary["n_slides"] == len(world.dev_ids) and summary["test_access_count"] == 0
    assert sorted(summary["pooled_oof"]) == ["rep_0", "rep_1"]
    assert len(summary["metrics"]["roc_auc"]["unit_values"]) == 6

    temperature = read_json(run_dir / "calibration" / "temperature.json")
    assert temperature["temperature"] > 0 and temperature["fitted_on"] == "pooled_oof_logits"
    assert (run_dir / "calibration" / "oof_reliability.json").is_file()

    report = (run_dir / "REPORT.md").read_text(encoding="utf-8")
    assert report.splitlines()[0] == SYNTHETIC_BANNER
    assert "model-selection estimate" not in report
    # the run's protocol copy is v2, so the report carries the D-18 learning-rate sentence
    assert "lr chosen on V0 repeat 0; its CV score is slightly optimistic" in report

    manifest = read_json(run_dir / "run_manifest.json")
    assert manifest["test_ids_absent"] is True


def test_analyze_cv_refuses_incomplete_run(tmp_path, capsys):
    world, run_dir = completed_run(tmp_path, capsys)
    # run_cv.py finished this run with its own analysis (07-17): clear those files to see what a refusal leaves
    shutil.rmtree(run_dir / "calibration")
    shutil.rmtree(run_dir / "bias")
    (run_dir / "cv" / "summary.json").unlink()
    (run_dir / "REPORT.md").unlink()
    unit = run_dir / "cv" / "fold_1_rep_0"
    (unit / "failure.json").write_text(json.dumps({"status": "diverged", "stage": "train"}), encoding="utf-8")
    code, _, err = analyze(["--run", run_dir.name, "--qc-csv", write_qc_csv(world), *SMALL], capsys)
    assert code == 2, err[-2000:]
    assert json.loads(err.strip().splitlines()[-1])["error"] == "incomplete_run"
    assert not (run_dir / "cv" / "summary.json").exists() and not (run_dir / "REPORT.md").exists()
    assert not (run_dir / "calibration").exists()


def test_analyze_cv_rerun_is_byte_identical(tmp_path, capsys):
    world, run_dir = completed_run(tmp_path, capsys)
    qc = write_qc_csv(world)
    args = ["--run", run_dir.name, "--qc-csv", qc, *SMALL]
    assert analyze(args, capsys)[0] == 0
    first = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in written_files(run_dir)}
    assert analyze(args, capsys)[0] == 0
    second = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in written_files(run_dir)}
    assert first == second and "summary.json" in first and "REPORT.md" in first


# ---------------------------------------------------------------- Task 2: the bias outputs
def test_analyze_cv_writes_bias_files(tmp_path, capsys):
    world, run_dir = completed_run(tmp_path, capsys)
    args = ["--run", run_dir.name, "--qc-csv", write_qc_csv(world), *SMALL]
    code, _, err = analyze(args, capsys)
    assert code == 0, err[-3000:]
    bias_dir = run_dir / "bias"
    assert sorted(p.name for p in bias_dir.glob("*.json")) == [
        "confounder_baselines.json", "scanner_probe.json", "site_probe.json", "strata.json",
    ]

    site = read_json(bias_dir / "site_probe.json")
    assert {"n_sites", "balanced_accuracy", "chance", "p_value", "method"} <= set(site)
    assert site["n_sites"] == 6 and abs(site["chance"] - 1 / 6) < 1e-9
    assert "seconds" not in json.dumps(site)  # wall-clock lives on stdout only
    scanner = read_json(bias_dir / "scanner_probe.json")
    assert scanner["n_levels"] == 3

    baselines = read_json(bias_dir / "confounder_baselines.json")
    assert baselines["per_fold_site_auc_ok"] is True
    assert set(baselines["factors"]) == {"scanner_id", "mag_class", "compression", "scan_year", "site_id"}

    strata = read_json(bias_dir / "strata.json")
    for stratum in ("mag_class", "compression", "site_id"):
        assert {"rep_0", "rep_1"} <= set(strata[stratum])
    assert set(strata["site_id"]["rep_0"]) <= {f"S{i:02d}" for i in range(6)}
    counts = strata["scanner_id"]["class_counts"]  # the tables of a shortcut review: dev slides per scanner and class
    assert set(counts) == {"SCN-A", "SCN-B", "SCN-C"}
    assert sum(sum(per_class.values()) for per_class in counts.values()) == len(world.dev_ids)

    report = (run_dir / "REPORT.md").read_text(encoding="utf-8")
    assert "## Bias checks" in report and "Site probe:" in report and "Stratum site_id" in report
    manifest = read_json(run_dir / "run_manifest.json")
    assert manifest["analysis"] == {"n_boot": 100, "bootstrap_seed": 1337, "probe_permutations": 10}
    assert "B = 100" in report and "diagnostic run" in report  # a reduced bootstrap is never presented as pre-registered

    # no raw patient id of the fixture CSV, and no timing, in any written file
    raw = "".join(p.read_text(encoding="utf-8") for p in written_files(run_dir))
    assert "SYNPAT-" not in raw
    for sample in world.dataset.samples:
        assert sample.patient_id not in raw


def test_analyze_cv_without_qc_csv_reports_missing_metadata(tmp_path, capsys):
    """A synthetic cohort without ``slides_qc.csv``: acquisition fields are missing with a reason, not invented."""
    world, run_dir = completed_run(tmp_path, capsys)
    missing = tmp_path / "no_such_qc.csv"
    code, _, err = analyze(["--run", run_dir.name, "--qc-csv", missing, *SMALL], capsys)
    assert code == 2 and "slides_qc" in err  # an explicit path that cannot be read is a usage error
    code, _, err = analyze(["--run", run_dir.name, *SMALL], capsys)
    assert code == 0, err[-2000:]
    scanner = read_json(run_dir / "bias" / "scanner_probe.json")
    assert scanner["n_levels"] == 1  # every slide is the "missing" level
    strata = read_json(run_dir / "bias" / "strata.json")
    assert strata["scanner_id"]["single_level"] is True


# ---------------------------------------------------------------- 09-12 Task 1: nested variant runs (DR-03)
def test_analyze_accepts_nested_variant_run(tmp_path, capsys):
    """A Phase 9 variant run (``<runs>/<ablation_run>/variants/V0``) is analysed like a direct child run."""
    world, run_dir = completed_run(tmp_path, capsys)
    nested = tmp_path / "20990101-0000_ablation_00000000" / "variants" / "V0"
    nested.parent.mkdir(parents=True)
    shutil.copytree(run_dir, nested)
    qc = write_qc_csv(world)
    code, _, err = analyze(["--run", str(nested), "--qc-csv", qc, *SMALL], capsys)
    assert code == 0, err[-3000:]
    assert (nested / "cv" / "summary.json").is_file()
    assert (nested / "REPORT.md").is_file()


def test_analyze_refuses_run_outside_runs_dir(tmp_path, capsys):
    """A run path outside the experiments runs directory exits 2 (T-09-40)."""
    world, run_dir = completed_run(tmp_path, capsys)
    elsewhere = tmp_path.parent / f"{tmp_path.name}_elsewhere" / "variants" / "V0"
    elsewhere.parent.mkdir(parents=True)
    shutil.copytree(run_dir, elsewhere)
    code, _, err = analyze(["--run", str(elsewhere), "--qc-csv", write_qc_csv(world), *SMALL], capsys)
    assert code == 2, err[-2000:]
    assert json.loads(err.strip().splitlines()[-1])["error"] == "config"


# ---------------------------------------------------------------- 09-12 Task 2: --skip-probes (D-31)
def test_analyze_skip_probes_writes_strata_only(tmp_path, capsys):
    """``--skip-probes`` computes no probe, keeps strata and confounder baselines and records the skip (T-09-43)."""
    world, run_dir = completed_run(tmp_path, capsys)
    qc = write_qc_csv(world)
    assert analyze(["--run", run_dir.name, "--qc-csv", qc, *SMALL], capsys)[0] == 0
    assert (run_dir / "bias" / "site_probe.json").is_file()  # a full analysis left probe files behind

    code, out, err = analyze(["--run", run_dir.name, "--qc-csv", qc, "--skip-probes", *SMALL], capsys)
    assert code == 0, err[-3000:]
    bias_dir = run_dir / "bias"
    # the run directory must agree with the manifest: a stale probe file of the earlier analysis is removed
    assert sorted(p.name for p in bias_dir.glob("*.json")) == ["confounder_baselines.json", "strata.json"]
    assert "site_probe_s" not in json.loads(out)["timings_s"]
    assert not any("probe" in name for name in json.loads(out)["files"])

    manifest = read_json(run_dir / "run_manifest.json")
    assert manifest["analysis"]["probes"] == "skipped"
    assert manifest["analysis"]["n_boot"] == 100
    report = (run_dir / "REPORT.md").read_text(encoding="utf-8")
    assert "probes were not run for this variant" in report
    assert "Site probe:" not in report and "Scanner probe:" not in report
    assert "Stratum site_id" in report  # the strata are still reported


def test_analyze_without_skip_probes_unchanged(tmp_path, capsys):
    """Without the flag the file set, the summary keys and the manifest analysis block are the Phase 7 ones."""
    world, run_dir = completed_run(tmp_path, capsys)
    qc = write_qc_csv(world)
    assert analyze(["--run", run_dir.name, "--qc-csv", qc, "--skip-probes", *SMALL], capsys)[0] == 0
    code, out, err = analyze(["--run", run_dir.name, "--qc-csv", qc, *SMALL], capsys)  # the flag is per invocation
    assert code == 0, err[-3000:]
    assert sorted(p.name for p in (run_dir / "bias").glob("*.json")) == [
        "confounder_baselines.json", "scanner_probe.json", "site_probe.json", "strata.json",
    ]
    assert sorted(json.loads(out)["files"]) == sorted(
        p.relative_to(run_dir).as_posix() for p in written_files(run_dir)
    )
    assert {
        "variant", "label", "n_patients", "n_slides", "class_counts", "n_institutions", "metrics", "pooled_oof",
        "best_epoch_distribution", "stopped_early_count", "epoch_seconds", "test_access_count",
    } <= set(read_json(run_dir / "cv" / "summary.json"))
    assert read_json(run_dir / "run_manifest.json")["analysis"] == {
        "n_boot": 100, "bootstrap_seed": 1337, "probe_permutations": 10,
    }
    report = (run_dir / "REPORT.md").read_text(encoding="utf-8")
    assert "Site probe:" in report and "probes were not run" not in report


# ---------------------------------------------------------------- 09-12 Task 3: two-encoder probe ids (DR-08)
def _slide(n: int) -> str:
    return f"slide_{n:016x}"


def _two_encoder_inputs(extractions_sha: str = "ab" * 32):
    """A minimal CVInputs stand-in for ``_feature_ids``: two dev slides and one held-out slide."""
    from types import SimpleNamespace

    cfg = {"features": {"encoders": [
        {"role": "cnn", "encoder_id": "enc_cnn"}, {"role": "transformer", "encoder_id": "enc_tr"},
    ]}}
    return SimpleNamespace(
        cfg=cfg, task=SimpleNamespace(task_id="synthetic_task"), registry_sha256=extractions_sha,
        dev_ids=[_slide(1), _slide(2)], pins={_slide(1): f"ext_{1:016x}", _slide(2): f"ext_{2:016x}"},
    )


def _coverage_registry(extractions_sha: str = "ab" * 32, *, dev_status: str = "ok", dev_extraction: int | None = None):
    def encoder(encoder_id: str) -> dict:
        return {"encoder_id": encoder_id, "encoder_version": "1", "weights_sha256": "cd" * 32,
                "preprocessing_fingerprint": "ef" * 32, "embedding_dim": 4}

    def ok_row(n: int, partition: str, status: str = "ok", extraction: int | None = None) -> dict:
        return {
            "slide_id": _slide(n), "partition": partition, "extraction_id": f"ext_{(extraction or n):016x}",
            "patch_count": 10, "feature_ids": {"enc_cnn": f"feat_{n:016x}", "enc_tr": f"feat_{n + 100:016x}"},
            "status": status, "error_code": None if status == "ok" else "missing_features",
        }

    return {
        "schema": "cohort-features/1.0", "task_id": "synthetic_task", "dataset_sha256": "11" * 32,
        "cohort_extractions_sha256": extractions_sha, "cv_split_sha256": "22" * 32,
        "created_at": "2030-01-01T00:00:00Z",
        "encoders": [encoder("enc_cnn"), encoder("enc_tr")],
        "slides": [
            ok_row(1, "dev"), ok_row(2, "dev", dev_status, dev_extraction),
            # a held-out row that would break any reader that touched it: nothing in it is usable
            {"slide_id": _slide(9), "partition": "test", "extraction_id": None, "patch_count": None,
             "feature_ids": None, "status": "missing", "error_code": "missing_features"},
        ],
        "summary": {"n_slides": 3, "n_ok": 2, "n_failed": 1, "bytes_by_encoder": {"enc_cnn": 1, "enc_tr": 1}},
    }


def _write_coverage(registry: dict, task_id: str = "synthetic_task") -> Path:
    from wsi_ai.datasets import cohort_batch
    from wsi_ai.runtime.paths import splits_dir

    path = splits_dir() / task_id / "cohort_features_v1.json"
    cohort_batch.write_cohort_features(registry, path)
    return path


def test_multi_encoder_probe_ids_from_registry(tmp_path):
    import pytest

    inputs = _two_encoder_inputs()
    path = _write_coverage(_coverage_registry())
    ids = analyze_cv._feature_ids(inputs)
    assert ids == {
        _slide(1): [f"feat_{1:016x}", f"feat_{101:016x}"],
        _slide(2): [f"feat_{2:016x}", f"feat_{102:016x}"],
    }  # development slides only, in the encoder order of the config; the held-out row is never used

    # the registry must be the one the run was pinned against (T-09-41)
    with pytest.raises(analyze_cv.CliError) as caught:
        analyze_cv._feature_ids(_two_encoder_inputs("99" * 32))
    assert caught.value.code == 3

    # an edited registry no longer matches its sidecar
    path.write_text(path.read_text(encoding="ascii").replace("synthetic_task", "synthetic_taxk"), encoding="ascii")
    with pytest.raises(analyze_cv.CliError) as caught:
        analyze_cv._feature_ids(inputs)
    assert caught.value.code == 3

    # a development slide that is not ok on both encoders exits 6 missing_features
    _write_coverage(_coverage_registry(dev_status="missing"))
    with pytest.raises(analyze_cv.CliError) as caught:
        analyze_cv._feature_ids(inputs)
    assert caught.value.code == 6 and caught.value.stderr_payload()["error"] == "missing_features"

    # ... and so does a row extracted from another extraction than the run's pin
    _write_coverage(_coverage_registry(dev_extraction=7))
    with pytest.raises(analyze_cv.CliError) as caught:
        analyze_cv._feature_ids(inputs)
    assert caught.value.code == 6

    # no registry file: a usage error naming the missing step, never a guessed id
    (path.parent / "cohort_features_v1.json").unlink()
    (path.parent / "cohort_features_v1.json.sha256").unlink()
    with pytest.raises(analyze_cv.CliError) as caught:
        analyze_cv._feature_ids(inputs)
    assert caught.value.code == 2
