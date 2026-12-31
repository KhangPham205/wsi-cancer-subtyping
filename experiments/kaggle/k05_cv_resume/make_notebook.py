"""Generate the K-05 two-session synthetic CV notebook without ML dependencies."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path


HERE = Path(__file__).resolve().parent


def markdown(value: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": textwrap.dedent(value).strip().splitlines(True)}


def code(value: str) -> dict:
    return {
        "cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
        "source": textwrap.dedent(value).strip().splitlines(True),
    }


cells = [
    markdown("""
    # K-05 — shared CV notebook: two-session resume rehearsal

    This notebook checks the **mechanics** of a resumed CV run on a synthetic cohort. It does
    not estimate pathology model performance. Use one pinned `wsi-code` bundle in both sessions.

    1. Attach the private `wsi-code` dataset, enable Internet for package installation, select a
       T4 GPU, pin the Kaggle image, and run all cells. Save Version 1.
    2. Attach Version 1's notebook output as an input to the same notebook, keep the same code
       bundle and image, run all cells, and Save Version 2. The notebook auto-detects the state
       archive. Do not attach two prior output versions at once.

    Version 1 runs repeat 0/fold 0. Version 2 calls `run_cv.py --resume` over every repeat/fold,
    checks that the first unit was skipped intact, and checks all six synthetic units completed.
    The state archive is saved under `/kaggle/working/k05/` and must be attached in Version 2.

    The `run_cv.py` command sequence is reusable for real, pre-registered models. Real execution
    still needs a tracked config and a separate setup for the approved development-only metadata
    and feature-cache mounts. This notebook's fixture setup and assertions are a rehearsal; do
    not reuse its labels, split, or results. Phase 9 `run_ablation.py` accepts only V0–V6, so
    new P/T/M configs use `run_cv.py`.
    """),
    code("""
    # 1. Load exactly one code bundle and pin its commit across sessions.
    import glob
    import hashlib
    import json
    import os
    import shutil
    import subprocess
    import sys
    import tarfile
    from pathlib import Path

    OUT = Path('/kaggle/working/k05')
    STATE = Path('/kaggle/working/k05_state')
    WORLD = STATE / 'world'
    ARCHIVE = OUT / 'k05-state.tar.gz'
    OUT.mkdir(parents=True, exist_ok=True)
    bundles = sorted(Path(p) for p in glob.glob('/kaggle/input/**/wsi-code-*.bundle', recursive=True))
    assert len(bundles) == 1, f'Attach exactly one wsi-code bundle; found {len(bundles)}'
    CODE = Path('/tmp/k05-code')
    if CODE.exists():
        shutil.rmtree(CODE)
    subprocess.run(['git', 'clone', '-q', str(bundles[0]), str(CODE)], check=True)
    COMMIT = subprocess.check_output(['git', '-C', str(CODE), 'rev-parse', 'HEAD'], text=True).strip()
    assert not subprocess.check_output(['git', '-C', str(CODE), 'status', '--porcelain'], text=True).strip()
    # Fill this from Kaggle's pinned image label if the runtime does not expose it.
    PINNED_IMAGE = ''
    IMAGE = os.environ.get('KAGGLE_DOCKER_IMAGE') or os.environ.get('KAGGLE_IMAGE') or PINNED_IMAGE
    assert IMAGE, 'Record the pinned Kaggle image in PINNED_IMAGE before running'
    print(json.dumps({'commit_sha': COMMIT, 'image': IMAGE, 'bundle': bundles[0].name}, indent=2))
    """),
    code("""
    # 2. Install the repository's ML package. Keep the pinned Kaggle image across versions.
    subprocess.run([
        sys.executable, '-m', 'pip', 'install', '-q', '--no-cache-dir',
        '-e', str(CODE / 'src/ai[ml,dev]'), 'openslide-bin',
    ], check=True)
    import torch
    assert torch.cuda.is_available(), 'K-05 requires a Kaggle GPU session'
    GPU_NAME = torch.cuda.get_device_name(0)
    assert torch.cuda.device_count() >= 1
    print(json.dumps({'torch': torch.__version__, 'gpu_name': GPU_NAME, 'gpu_count': torch.cuda.device_count()}))
    """),
    code("""
    # 3. Restore Version 1's state, if attached. Preserve absolute paths used by the config.
    prior = sorted(Path(p) for p in glob.glob('/kaggle/input/**/k05-state.tar.gz', recursive=True))
    assert len(prior) <= 1, f'Attach at most one previous K-05 output; found {len(prior)}'
    SESSION = 2 if prior else 1
    if SESSION == 2:
        assert not STATE.exists(), 'A restored state directory already exists; start a fresh Kaggle session'
        with tarfile.open(prior[0], 'r:gz') as src:
            members = src.getmembers()
            root = Path('/kaggle/working').resolve()
            for member in members:
                target = (root / member.name).resolve()
                assert target.is_relative_to(STATE.resolve()) and (
                    member.name == 'k05_state' or member.name.startswith('k05_state/')
                ), 'Unsafe archive member'
                assert not member.issym() and not member.islnk(), 'Archive links are forbidden'
            src.extractall(root, members=members)
    assert STATE.exists() == (SESSION == 2)
    print(json.dumps({'session': SESSION, 'prior_archive_sha256': (
        hashlib.sha256(prior[0].read_bytes()).hexdigest() if prior else None
    )}))
    """),
    code("""
    # 4. Isolate every data path from the checked-out repo and the Kaggle input mount.
    ENV = {
        'WSI_REPO_ROOT': str(CODE),
        'WSI_DATA_DIR': str(WORLD / 'raw'),
        'WSI_PROCESSED_DIR': str(WORLD / 'processed'),
        'WSI_SPLITS_DIR': str(WORLD / 'splits'),
        'WSI_MODELS_DIR': str(STATE / 'models'),
        'WSI_ENCODER_WEIGHTS_DIR': str(STATE / 'encoders'),
        'WSI_EXPERIMENTS_RUNS_DIR': str(STATE / 'runs'),
        'WSI_JOBS_DIR': str(STATE / 'jobs'),
        'WSI_EVAL_LOCKS_DIR': str(STATE / 'eval_locks'),
    }
    os.environ.update(ENV)
    for key, value in ENV.items():
        if key != 'WSI_REPO_ROOT':
            Path(value).mkdir(parents=True, exist_ok=True)
    os.environ['PYTHONPATH'] = os.pathsep.join([str(CODE / 'src/ai'), str(CODE / 'src/ai/tests')])
    sys.path[:0] = [str(CODE / 'src/ai'), str(CODE / 'src/ai/tests')]
    print({'session': SESSION, 'workspace': STATE.name, 'gpu_policy': 'one GPU; run_cv units are sequential'})
    """),
    code("""
    # 5. Build the small synthetic, patient-grouped CV world only in Version 1.
    # The test helper is part of the committed bundle; it does not download cohort data.
    from site_cohort_fixtures import make_v2_protocol, run_cv_world, run_freeze_cli, write_v0_config

    if SESSION == 1:
        assert not (WORLD / 'v0_cv.yaml').exists(), 'The synthetic world already contains a CV config'
        world = run_cv_world(WORLD, n_folds=3, epochs=4, synthetic=True)
        frozen = run_freeze_cli(world)
        assert frozen.returncode == 0, frozen.stderr[-3000:]
        v2 = make_v2_protocol(world)
        CONFIG = write_v0_config(world, v2, device='cuda:0', lease=True, epochs=4)
    else:
        CONFIG = WORLD / 'v0_cv.yaml'
        assert CONFIG.is_file(), 'The restored synthetic CV config is missing'

    def tree_sha256(root):
        digest = hashlib.sha256()
        for path in sorted(root.rglob('*')):
            if path.is_file():
                digest.update(path.relative_to(root).as_posix().encode())
                digest.update(bytes.fromhex(hashlib.sha256(path.read_bytes()).hexdigest()))
        return digest.hexdigest()

    CACHE_SHA = tree_sha256(WORLD / 'processed')
    CONFIG_SHA = hashlib.sha256(CONFIG.read_bytes()).hexdigest()
    RECORD = STATE / 'k05_record.json'
    if SESSION == 2:
        prior_record = json.loads(RECORD.read_text())
        assert prior_record['commit_sha'] == COMMIT, 'Use the same code bundle in both sessions'
        assert prior_record['image'] == IMAGE, 'Use the same pinned Kaggle image in both sessions'
        assert prior_record['feature_cache_sha256'] == CACHE_SHA, 'Feature cache changed between sessions'
        assert prior_record['config_sha256'] == CONFIG_SHA, 'Config changed between sessions'
    print(json.dumps({'session': SESSION, 'feature_cache_sha256': CACHE_SHA, 'config_sha256': CONFIG_SHA}))
    """),
    code("""
    # 6. Preflight, run one unit in Version 1, then resume all units in Version 2.
    def cv_cli(*args):
        result = subprocess.run(
            [sys.executable, str(CODE / 'experiments/run_cv.py'), '--config', str(CONFIG),
             '--n-boot', '100', '--probe-permutations', '10', *args],
            cwd=str(CODE), env=os.environ.copy(), text=True, capture_output=True,
        )
        print(result.stdout[-4000:])
        if result.returncode:
            print(result.stderr[-4000:])
        assert result.returncode == 0, f'run_cv exit {result.returncode}'
        return result

    cv_cli('--preflight')
    RUNS = Path(ENV['WSI_EXPERIMENTS_RUNS_DIR'])
    if SESSION == 1:
        cv_cli('--repeats', '0', '--folds', '0')
        candidates = [p for p in RUNS.iterdir() if (p / 'run_manifest.json').is_file()]
        assert len(candidates) == 1, f'Expected one CV run, found {len(candidates)}'
        RUN = candidates[0]
    else:
        RUN = RUNS / prior_record['run_id']
        assert RUN.is_dir(), 'The Version 1 run directory was not restored'
        unit_report = RUN / 'cv' / 'fold_0_rep_0' / 'report.json'
        assert unit_report.is_file(), 'The first CV unit report is missing'
        assert hashlib.sha256(unit_report.read_bytes()).hexdigest() == prior_record['first_unit_report_sha256']
        cv_cli('--resume', RUN.name)

    manifest = json.loads((RUN / 'run_manifest.json').read_text())
    units = manifest['units']
    total = units['total']
    assert total == 6, f'Expected 2 repeats x 3 folds, got {total}'
    if SESSION == 1:
        assert len(units['completed']) == 1 and not units['failed']
    else:
        assert len(units['completed']) == total and not units['failed']
        assert {'repeat': 0, 'fold': 0} in units['resumed'], 'The first fold was retrained'
        assert hashlib.sha256(unit_report.read_bytes()).hexdigest() == prior_record['first_unit_report_sha256']
        assert (RUN / 'cv' / 'summary.json').is_file(), 'Final CV analysis is missing'
    print(json.dumps({'session': SESSION, 'run_id': RUN.name, 'units_completed': len(units['completed']),
                      'units_total': total, 'units_resumed': len(units['resumed']),
                      'honesty_level': manifest['honesty_level']}))
    """),
    code("""
    # 7. Add Kaggle provenance to the run manifest and save a portable state archive.
    from wsi_ai.evaluation.run_manifest import update_run_manifest

    first_report = RUN / 'cv' / 'fold_0_rep_0' / 'report.json'
    FIRST_SHA = hashlib.sha256(first_report.read_bytes()).hexdigest()
    session_entry = {
        'session': SESSION, 'commit_sha': COMMIT, 'image': IMAGE,
        'gpu_name': GPU_NAME, 'feature_cache_sha256': CACHE_SHA,
        'units_completed': len(units['completed']), 'units_resumed': len(units['resumed']),
    }
    sessions = (prior_record['sessions'] if SESSION == 2 else []) + [session_entry]
    update_run_manifest(RUN, **({ 'status': 'partial' } if SESSION == 1 else {}), kaggle_cv={
        'schema': 'k05-kaggle-cv/1', 'synthetic': True, 'commit_sha': COMMIT,
        'image': IMAGE, 'gpu_name': GPU_NAME, 'feature_cache_sha256': CACHE_SHA,
        'sessions': sessions, 'resume_verified': SESSION == 2,
    })
    record = {
        'schema': 'k05-resume-state/1', 'run_id': RUN.name,
        'commit_sha': COMMIT, 'image': IMAGE, 'gpu_name': GPU_NAME,
        'config_sha256': CONFIG_SHA, 'feature_cache_sha256': CACHE_SHA,
        'first_unit_report_sha256': FIRST_SHA, 'sessions': sessions,
        'complete': SESSION == 2,
    }
    RECORD.write_text(json.dumps(record, indent=2) + '\\n', encoding='utf-8')
    (OUT / 'k05_summary.json').write_text(json.dumps(record, indent=2) + '\\n', encoding='utf-8')
    with tarfile.open(ARCHIVE, 'w:gz') as dst:
        dst.add(STATE, arcname=STATE.name, recursive=True)
    print(json.dumps({'session': SESSION, 'archive_sha256': hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(),
                      'resume_verified': SESSION == 2, 'complete': record['complete']}))
    """),
]


notebook = {
    "cells": cells,
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python"},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}
(HERE / "k05_cv_resume.ipynb").write_text(json.dumps(notebook, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
