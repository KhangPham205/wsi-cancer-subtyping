"""Build the Kaggle synthetic contract notebook for the real-grid T1 mixer."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path


HERE = Path(__file__).resolve().parent


def markdown(source: str) -> dict:
    return {"cell_type": "markdown", "metadata": {},
            "source": textwrap.dedent(source).strip().splitlines(keepends=True)}


def code(source: str) -> dict:
    return {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
            "source": textwrap.dedent(source).strip().splitlines(keepends=True)}


cells = [
    markdown(
        """
        # 20A-01 — T1 ContextMIL contract on Kaggle

        Attach one **private** `wsi-code` dataset version with a
        `wsi-code-*.bundle` containing commit `8751c361` or a descendant from
        `phase20a-transmil`. Select CPU or T4, enable Internet for package
        installation, and pin the original Kaggle environment before Save Version.
        No feature or label dataset is needed: both suites use synthetic bags.

        Run all cells. The notebook checks bundle ancestry, installs the AI
        package, runs the shared `ContextMIL` contract, T1 mixer tests and a
        one-epoch synthetic T1 training smoke test, and
        saves `t1-contract/pytest.log` and `t1-contract/run_summary.json`.
        The log is engineering evidence, not classification performance.
        """
    ),
    code(
        """
        # 1. Clone the attached private bundle and pin the exact code identity.
        import glob
        import hashlib
        import json
        import os
        import subprocess
        import sys
        import tempfile
        from pathlib import Path

        REQUIRED_COMMIT = '8751c361'
        bundles = sorted(Path(p) for p in glob.glob('/kaggle/input/**/wsi-code-*.bundle', recursive=True))
        assert len(bundles) == 1, f'Attach exactly one wsi-code bundle; found {len(bundles)}.'
        BUNDLE = bundles[0]
        CODE = Path(tempfile.mkdtemp(prefix='t1-contract-code-')) / 'repo'
        subprocess.run(['git', 'clone', '-q', str(BUNDLE), str(CODE)], check=True)
        SHA = subprocess.check_output(['git', '-C', str(CODE), 'rev-parse', 'HEAD'], text=True).strip()
        ancestry = subprocess.run(
            ['git', '-C', str(CODE), 'merge-base', '--is-ancestor', REQUIRED_COMMIT, 'HEAD'],
            capture_output=True, text=True,
        )
        assert ancestry.returncode == 0, (
            f'{BUNDLE.name} HEAD {SHA[:12]} does not contain T1 commit {REQUIRED_COMMIT}. '
            'Publish and attach a newer private wsi-code dataset version.'
        )
        assert not subprocess.check_output(
            ['git', '-C', str(CODE), 'status', '--porcelain'], text=True,
        ).strip()
        for relative in (
            'src/ai/tests/test_context_mil_contract.py',
            'src/ai/tests/test_transmil_mixer.py',
            'src/ai/wsi_ai/models/mixers/transmil.py',
        ):
            assert (CODE / relative).is_file(), f'Bundle is missing {relative}'
        digest = hashlib.sha256()
        with BUNDLE.open('rb') as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b''):
                digest.update(chunk)
        BUNDLE_SHA256 = digest.hexdigest()
        print('Bundle:', BUNDLE.name, '| code SHA:', SHA, '| bundle SHA-256:', BUNDLE_SHA256)
        """
    ),
    code(
        """
        # 2. Install the same AI ML/test extras as the 19-S2b contract notebook.
        subprocess.run([
            sys.executable, '-m', 'pip', 'install', '-q', '--no-cache-dir',
            '-e', str(CODE / 'src/ai[ml,dev]'), 'openslide-bin',
        ], check=True)
        import torch
        print('Python:', sys.version.split()[0], '| torch:', torch.__version__,
              '| CUDA available:', torch.cuda.is_available())
        """
    ),
    code(
        """
        # 3. Run synthetic suites and a one-epoch T1 training smoke test.
        OUT = Path('/kaggle/working/t1-contract')
        OUT.mkdir(parents=True, exist_ok=True)
        TMP = Path('/tmp/t1-contract-pytest-tmp')
        TMP.mkdir(parents=True, exist_ok=True)
        test_env = {key: value for key, value in os.environ.items() if not key.startswith('WSI_')}
        test_env['TMPDIR'] = str(TMP)
        test_env['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
        log_path = OUT / 'pytest.log'
        with log_path.open('w', encoding='utf-8') as log:
            result = subprocess.run([
                sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', '-rfE',
                'tests/test_context_mil_contract.py', 'tests/test_transmil_mixer.py',
                'tests/test_training_runner.py::test_transmil_training_uses_grid_coords_and_saves_contract_12',
            ], cwd=CODE / 'src/ai', env=test_env, stdout=log, stderr=subprocess.STDOUT)
        log_text = log_path.read_text(encoding='utf-8')
        # The editable install adds a .pth file that this running kernel has
        # not reloaded; the fresh pytest subprocess already sees that path.
        sys.path.insert(0, str(CODE / 'src/ai'))
        from wsi_ai.privacy import GDC_UUID, TCGA_BARCODE, assert_committed_json_clean

        assert not GDC_UUID.search(log_text) and not TCGA_BARCODE.search(log_text), (
            'Identifier-like text appeared in pytest.log; inspect before saving a version.'
        )
        summary = {
            'schema': 't1-contract-kaggle/1',
            'task': '20A-01', 'synthetic': True,
            'bundle': BUNDLE.name, 'bundle_sha256': BUNDLE_SHA256,
            'code_sha': SHA, 'required_commit': REQUIRED_COMMIT,
            'python': sys.version.split()[0], 'torch': torch.__version__,
            'kaggle_image': os.environ.get('KAGGLE_DOCKER_IMAGE'),
            'gpu_name': torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
            'pytest_exit_code': result.returncode, 'passed': result.returncode == 0,
        }
        assert_committed_json_clean(summary)
        (OUT / 'run_summary.json').write_text(
            json.dumps(summary, indent=2, sort_keys=True) + chr(10), encoding='utf-8',
        )
        print(log_text[-6000:])
        print(json.dumps(summary, indent=2))
        assert result.returncode == 0, 'T1 contract failed; inspect t1-contract/pytest.log'
        """
    ),
    markdown(
        """
        After all cells pass, Save Version and download
        `t1-contract/pytest.log` and `t1-contract/run_summary.json`. Record the
        Kaggle notebook version and pinned image alongside the bundle SHA.
        """
    ),
]

notebook = {
    "cells": cells,
    "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                 "language_info": {"name": "python"}},
    "nbformat": 4,
    "nbformat_minor": 5,
}
(HERE / "t1_contract.ipynb").write_text(
    json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8",
)
