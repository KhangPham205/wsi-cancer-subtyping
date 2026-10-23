"""API-safe import gate for the reporting package (Phase 15, D-45).

The snapshot, references, formatting, parity, checks and paths modules must
import without weasyprint or torch in the process — the FastAPI process stays
free of both. Runs in a subprocess: the pytest process itself may hold
anything.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

AI_ROOT = Path(__file__).resolve().parents[1]


def test_api_safe_modules_import_without_weasyprint_or_torch() -> None:
    script = (
        "import sys; "
        "from wsi_ai.reporting import snapshot, references, formatting, text_parity, paths; import wsi_ai.reporting.pdf_checks; "
        "assert 'weasyprint' not in sys.modules, 'weasyprint leaked into the import set'; "
        "assert 'torch' not in sys.modules, 'torch leaked into the import set'; "
        "print('OK')"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True, text=True, cwd=AI_ROOT, timeout=120.0,
    )
    assert proc.returncode == 0 and "OK" in proc.stdout, (
        f"api-safe import failed (rc={proc.returncode}):\n"
        f"--- stdout ---\n{proc.stdout[-2000:]}\n--- stderr ---\n{proc.stderr[-2000:]}"
    )
