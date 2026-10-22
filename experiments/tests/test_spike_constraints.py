"""Offline guard over ``experiments/spikes/constraints-spikes.txt`` (D-19).

pip matches a constraint against the *distribution metadata* version, not the
runtime ``torch.__version__`` attribute. The CUDA build reports ``2.14.0+cu130``
at runtime but is installed as ``2.14.0``; under PEP 440 ``==2.14.0+cu130`` does
not match ``2.14.0``, so pip raised ResolutionImpossible (04-03, Task 8). Every
``==`` pin must therefore equal the installed ``importlib.metadata`` version.
"""

from __future__ import annotations

import re
from importlib import metadata
from pathlib import Path

import pytest

CONSTRAINTS = Path(__file__).resolve().parents[1] / "spikes" / "constraints-spikes.txt"

_PIN = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*==\s*(\S+)\s*$")


def _pins() -> list[tuple[str, str]]:
    pins = []
    for raw in CONSTRAINTS.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        match = _PIN.match(line)
        assert match, f"unparseable constraint line: {line!r}"
        pins.append((match.group(1), match.group(2)))
    return pins


def test_constraints_file_pins_the_expected_stack():
    assert {name.lower() for name, _ in _pins()} == {"torch", "torchvision", "numpy", "pydantic"}


@pytest.mark.parametrize("name,pinned", _pins())
def test_every_pin_matches_installed_distribution_metadata(name: str, pinned: str):
    try:
        installed = metadata.version(name)
    except metadata.PackageNotFoundError:
        pytest.skip(f"{name} is not installed in this interpreter")
    assert installed == pinned, (
        f"constraints pin {name}=={pinned} but the installed distribution metadata is {installed}; "
        "pin the metadata version (no +local suffix), not torch.__version__"
    )
