"""List the SCORPION archive: slide_<n>/sample_<n>/<scanner>.jpg."""

from __future__ import annotations

import re
import zipfile

NAME = re.compile(r"SCORPION_dataset/(slide_\d+)/(sample_\d+)/(AT2|GT450|DP200|P1000|Philips)\.jpg")


def index_archive(z: zipfile.ZipFile) -> list[tuple[str, str, str, str]]:
    rows = []
    for name in sorted(z.namelist()):
        if name.endswith("/"): continue
        m = NAME.fullmatch(name)
        assert m, f"unexpected file in the archive: {name}"
        rows.append((name, *m.groups()))
    return rows
