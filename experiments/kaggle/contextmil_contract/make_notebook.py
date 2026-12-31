"""Generate the Kaggle notebook for the Phase 19 ContextMIL contract check."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path


HERE = Path(__file__).resolve().parent


def markdown(source: str) -> dict:
    return {
        "cell_type": "markdown",
        "metadata": {},
        "source": textwrap.dedent(source).strip().splitlines(keepends=True),
    }


def code(source: str) -> dict:
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": textwrap.dedent(source).strip().splitlines(keepends=True),
    }


cells = [
    markdown(
        """
        # 19-S2b — ContextMIL contract test on Kaggle

        Attach exactly one **private** `honolulu0630/wsi-code` dataset version
        containing a `wsi-code-*.bundle` built from `phase19-shared` at commit
        `5ed4a200` or a descendant. The previously attached
        `wsi-code-185d6c4.bundle` does not meet this gate. Turn Internet on and
        pin the notebook environment in Kaggle Settings before saving a version.
        No other dataset is needed. A GPU is optional; these tests use synthetic
        tensors and do not measure model performance.

        Run all cells. The notebook checks that the bundle's HEAD contains commit
        `5ed4a200`, installs `wsi_ai[ml,dev]`, runs only
        `src/ai/tests/test_context_mil_contract.py`, and saves a pytest log plus
        a small run summary to `/kaggle/working/contextmil-contract/`.
        """
    ),
    code(
        """
        # 1. Locate the attached bundle and check its code ancestry.
        import glob
        import json
        import os
        import subprocess
        import sys
        import tempfile
        from pathlib import Path

        REQUIRED_COMMIT = '5ed4a200'
        matches = sorted(
            Path(p) for p in glob.glob('/kaggle/input/**/wsi-code-*.bundle', recursive=True)
        )
        assert len(matches) == 1, (
            'Attach exactly one private wsi-code dataset version containing '
            f'a wsi-code-*.bundle; found {len(matches)} bundles.'
        )
        BUNDLE = matches[0]
        CODE = Path(tempfile.mkdtemp(prefix='contextmil-code-')) / 'repo'
        subprocess.run(['git', 'clone', '-q', str(BUNDLE), str(CODE)], check=True)
        SHA = subprocess.check_output(
            ['git', '-C', str(CODE), 'rev-parse', 'HEAD'], text=True
        ).strip()
        print('Bundle:', BUNDLE.name, '| code SHA:', SHA)
        ancestry = subprocess.run(
            ['git', '-C', str(CODE), 'merge-base', '--is-ancestor', REQUIRED_COMMIT, 'HEAD'],
            capture_output=True, text=True,
        )
        if ancestry.returncode != 0:
            raise RuntimeError(
                f'Attached {BUNDLE.name} has HEAD {SHA[:12]}, which does not contain '
                f'{REQUIRED_COMMIT}. Ask the wsi-code dataset owner to publish a '
                'new private bundle from phase19-shared at or after that commit, '
                'then attach the new dataset version. A GitHub push does not update '
                'the Kaggle dataset.'
            )
        assert (CODE / 'src/ai/tests/test_context_mil_contract.py').is_file()
        assert not subprocess.check_output(
            ['git', '-C', str(CODE), 'status', '--porcelain'], text=True
        ).strip()
        """
    ),
    code(
        """
        # 2. Install the same ML and test extras used by K-01.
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
        # 3. Run the shared synthetic contract suite and retain the exact log.
        OUT = Path('/kaggle/working/contextmil-contract')
        OUT.mkdir(parents=True, exist_ok=True)
        TMP = Path('/tmp/contextmil-pytest-tmp')
        TMP.mkdir(parents=True, exist_ok=True)
        test_env = {key: value for key, value in os.environ.items()
                    if not key.startswith('WSI_')}
        test_env['TMPDIR'] = str(TMP)
        log_path = OUT / 'pytest.log'
        with log_path.open('w', encoding='utf-8') as log:
            result = subprocess.run([
                sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
                '-rfE', 'tests/test_context_mil_contract.py',
            ], cwd=CODE / 'src/ai', env=test_env, stdout=log,
               stderr=subprocess.STDOUT)

        log_text = log_path.read_text(encoding='utf-8')
        summary = {
            'schema': 'contextmil-contract-kaggle/1',
            'task': '19-S2b',
            'synthetic': True,
            'bundle': BUNDLE.name,
            'code_sha': SHA,
            'required_commit': REQUIRED_COMMIT,
            'python': sys.version.split()[0],
            'torch': torch.__version__,
            'kaggle_image': os.environ.get('KAGGLE_DOCKER_IMAGE'),
            'pytest_exit_code': result.returncode,
            'passed': result.returncode == 0,
        }
        from wsi_ai.privacy import GDC_UUID, TCGA_BARCODE, assert_committed_json_clean
        assert not GDC_UUID.search(log_text) and not TCGA_BARCODE.search(log_text), (
            'The pytest log contains an identifier-like string; inspect it before saving a version.'
        )
        assert_committed_json_clean(summary)
        (OUT / 'run_summary.json').write_text(
            json.dumps(summary, indent=2, sort_keys=True) + chr(10), encoding='utf-8'
        )
        print(log_text[-6000:])
        print(json.dumps(summary, indent=2))
        assert result.returncode == 0, 'ContextMIL contract failed; inspect pytest.log'
        """
    ),
    markdown(
        """
        After the final cell passes, use **Save Version**. Download
        `contextmil-contract/pytest.log` and `contextmil-contract/run_summary.json`
        from that saved version. The summary records the actual bundle commit;
        the pytest log is the evidence for 19-S2b. Do not treat this synthetic
        contract check as a trained-model result.
        """
    ),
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
(HERE / "contextmil_contract.ipynb").write_text(
    json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
)
