"""Generate ``requirements/constraints-linux-py312.txt`` from a verified venv (Phase 18, D-20).

    <venv python> src/backend/scripts/freeze_constraints.py --out requirements/constraints-linux-py312.txt
                                                             [--python PATH] [--dry-run]

It runs ``<python> -m pip freeze --exclude-editable``, drops pip, setuptools and wheel (names normalised), sorts the
pins and writes them under a header that records the date, the commit, the Python version, the regeneration command
and how the file is used (``pip install -c``).  There are no hashes in v1.

Any line that is not an exact ``name==version`` pin is refused: an editable (``-e``) line, a direct reference
(``name @ file://...`` or any other ``name @ url``) and anything else a constraints file cannot express.  A refused
line is listed on stderr and left out of the file; it is never written.  Exit codes: 0 written (or planned with
``--dry-run``), 1 the freeze or the write failed, 2 a usage error.

The script is standard library only.  ``--dry-run`` prints the file that would be written and writes nothing.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

DROPPED = frozenset({"pip", "setuptools", "wheel"})
PIN_LINE = re.compile(r"^(?P<name>[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)==(?P<version>[^\s;@=]+)$")
FREEZE_TIMEOUT_SECONDS = 300
EXIT_OK, EXIT_FAILED, EXIT_USAGE = 0, 1, 2

TORCH_NOTE = (
    "torch==2.14.0 matches the installed 2.14.0+cu130 build under PEP 440 (a pin without a local version label "
    "matches a build that carries one);\n"
    "# the CUDA 13 runtime comes from the nvidia-*-cu13 wheels on PyPI, which this file pins with everything else."
)


def normalise(name: str) -> str:
    """PEP 503 normalised project name."""
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_freeze(output: str) -> tuple[list[tuple[str, str]], list[str]]:
    """Split ``pip freeze`` output into sorted ``(normalised name, pin line)`` pairs and the refused lines.

    pip, setuptools and wheel are dropped silently (they belong to the venv, not to the project).  Blank lines and
    comments are skipped.  Every other line that is not an exact ``name==version`` pin is returned as refused.
    """
    pins: dict[str, str] = {}
    refused: list[str] = []
    for raw in output.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("-") or " @ " in line or "@" in line.split("==", 1)[0]:
            refused.append(line)  # -e / --editable, name @ file://..., name @ https://...
            continue
        match = PIN_LINE.match(line)
        if match is None:
            refused.append(line)
            continue
        name = normalise(match["name"])
        if name in DROPPED:
            continue
        pins[name] = f"{match['name']}=={match['version']}"
    return sorted(pins.items()), refused


def _git_commit(repo: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    commit = result.stdout.strip()
    return commit if result.returncode == 0 and commit else "unknown"


def _relative_out(out: Path, repo: Path) -> str:
    """The output path as shown in the header: repository-relative when inside the repository, else the file name."""
    try:
        return out.resolve().relative_to(repo.resolve()).as_posix()
    except ValueError:
        return out.name


def render(
    pins: Sequence[tuple[str, str]], *, python_version: str, commit: str, today: str, out_label: str
) -> str:
    header = [
        f"# {out_label}: dependency pins of the verified Linux Python 3.12 environment (generated; do not edit by hand).",
        f"# Generated: {today}",
        f"# Commit: {commit}",
        f"# Python: {python_version}",
        f"# Regenerate: python src/backend/scripts/freeze_constraints.py --out {out_label}",
        f'# Use: pip install -c {out_label} -e "src/ai[<extras>]" -e "src/backend[dev]"',
        "# Constraints only limit versions; pip fails instead of replacing a pinned package.",
        "# No hashes in v1 (deferred).",
        f"# {TORCH_NOTE}",
        "",
    ]
    return "\n".join(header + [pin for _, pin in pins]) + "\n"


def _run(command: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, timeout=FREEZE_TIMEOUT_SECONDS, check=False)


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="constraints file to write")
    parser.add_argument("--python", default=sys.executable, help="interpreter to freeze (default: this one)")
    parser.add_argument("--dry-run", action="store_true", help="print the file that would be written; write nothing")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    python = str(args.python)
    try:
        freeze = _run([python, "-m", "pip", "freeze", "--exclude-editable"])
        version = _run([python, "-c", "import platform; print(platform.python_version())"])
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"freeze_constraints: could not run {python}: {type(exc).__name__}", file=sys.stderr)
        return EXIT_FAILED
    if freeze.returncode != 0:
        print(f"freeze_constraints: pip freeze failed (exit {freeze.returncode}): {freeze.stderr.strip()[:500]}", file=sys.stderr)
        return EXIT_FAILED
    python_version = version.stdout.strip() if version.returncode == 0 and version.stdout.strip() else "unknown"
    if not python_version.startswith("3.12."):
        print(
            f"freeze_constraints: warning: Python {python_version} is not 3.12; the file is named for 3.12",
            file=sys.stderr,
        )

    pins, refused = parse_freeze(freeze.stdout)
    for line in refused:
        print(f"freeze_constraints: refused (not an exact pin, left out): {line}", file=sys.stderr)
    if not pins:
        print("freeze_constraints: pip freeze produced no pins; nothing to write", file=sys.stderr)
        return EXIT_FAILED

    text = render(
        pins,
        python_version=python_version,
        commit=_git_commit(REPO_ROOT),
        today=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
        out_label=_relative_out(args.out, REPO_ROOT),
    )
    if args.dry_run:
        sys.stdout.write(text)
        return EXIT_OK
    try:
        _write_atomic(args.out, text)
    except OSError as exc:
        print(f"freeze_constraints: cannot write {args.out}: {type(exc).__name__}", file=sys.stderr)
        return EXIT_FAILED
    print(f"freeze_constraints: wrote {len(pins)} pins to {args.out}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
