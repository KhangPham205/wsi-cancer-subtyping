"""The TCGA acknowledgement stays single-sourced and the Phase 6 docs stay identifier-free (Phase 6, 06-20).

* D-51 / R-39: ``tcga_nsclc.TCGA_ACKNOWLEDGEMENT`` and ``GDC_CITATION`` are the only copy of the wording.  The README
  and the runbook must contain the exact strings (never retyped here: the constants are imported), and the YAML that
  ``build_selection.py draw`` generates must carry the same strings.
* D-57: no committed doc contains a TCGA barcode, a GDC UUID or a slide file name.  D-57 names a ``\\.svs\\b`` check;
  this test checks slide file-name *tokens* (``<name>.svs``) instead, with an allowlist of the two documented non-TCGA
  examples, because a bare ``.svs`` extension mention (present since Phase 1) is not a file name.  TCGA file names are
  also caught by the barcode and UUID patterns.

No network, no ``data/raw``: the YAML test reads the committed task config when it exists and otherwise renders a
SYNTHETIC one (the test id says which).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_datasets_label_csv_loaders import build_synthetic_cohort
from wsi_ai import privacy
from wsi_ai.datasets.tcga_nsclc import (
    GDC_CITATION,
    TCGA_ACKNOWLEDGEMENT,
    attribution_text,
)
from wsi_ai.tasks.task_config import load_task_config

REPO = Path(__file__).resolve().parents[3]
README = REPO / "README.md"
RUNBOOK = REPO / "docs" / "dataset-tcga-nsclc.md"
EXPERIMENTS_README = REPO / "experiments" / "README.md"
RAW_README = REPO / "data" / "raw" / "README.txt"
DECISIONS = REPO / "docs" / "DECISIONS.md"
COMMITTED_YAML = REPO / "experiments" / "configs" / "tcga_nsclc_luad_lusc.yaml"

#: The frozen release and dbGaP accession of the real cohort (06-16); used only when the committed YAML is absent.
FALLBACK_RELEASE = "46.0"
FALLBACK_DBGAP = "phs000178"

#: Phase 6 ADR heading (the exit-checklist title); the section runs to the next ``## `` heading.
ADR_TITLE = (
    "TCGA-NSCLC cohort: GDC-metadata labels, institution sites, within-site balanced hash-rank draw, "
    "site-disjoint test + site-preserved fold column, magnification policy, own resumable downloader"
)
ADR_HEADING = re.compile(r"^## ADR-(\d+): " + re.escape(ADR_TITLE) + r"\s*$", re.MULTILINE)

#: A slide file-name token: ``<name>.svs`` where the name is made of file-name characters (D-13a alphabet).
SVS_FILE_NAME = re.compile(r"(?<![A-Za-z0-9._-])[A-Za-z0-9][A-Za-z0-9._-]*\.svs\b")
#: The two documented non-TCGA example names (experiments/README.md, docs/DEV_GUIDE.md).
NON_TCGA_EXAMPLES = frozenset({"CMU-1.svs", "case1.svs"})


def _adr_section(text: str) -> str | None:
    """The Phase 6 ADR section of docs/DECISIONS.md, or None when it has not been written."""
    match = ADR_HEADING.search(text)
    if match is None:
        return None
    rest = text[match.end() :]
    nxt = re.search(r"^## ", rest, re.MULTILINE)
    return text[match.start() : match.end() + (nxt.start() if nxt else len(rest))]


def _release_and_dbgap() -> tuple[str, str]:
    """The release and dbGaP accession the docs must state: the committed YAML's, else the frozen DR46 values."""
    if COMMITTED_YAML.is_file():
        dataset = load_task_config(COMMITTED_YAML).extra["dataset"]
        return str(dataset["gdc_data_release"]), str(dataset["dbgap_accession"])
    return FALLBACK_RELEASE, FALLBACK_DBGAP


def _identifier_findings(text: str) -> list[str]:
    """Barcode, GDC UUID and slide file-name tokens in *text* (allowlisted non-TCGA examples excluded)."""
    findings: list[str] = []
    if privacy.TCGA_BARCODE.search(text):
        findings.append("TCGA_BARCODE")
    if privacy.GDC_UUID.search(text):
        findings.append("GDC_UUID")
    for token in SVS_FILE_NAME.findall(text):
        if token not in NON_TCGA_EXAMPLES:
            findings.append("SVS_FILE_NAME")
            break
    return findings


# ------------------------------------------------------------------ acknowledgement (D-51, R-39)
@pytest.mark.parametrize("doc", [README, RUNBOOK], ids=["README", "runbook"])
def test_acknowledgement_and_citation_in_readme_and_dataset_doc(doc: Path) -> None:
    text = doc.read_text(encoding="utf-8")
    release, dbgap = _release_and_dbgap()
    assert TCGA_ACKNOWLEDGEMENT in text, f"{doc.name} lacks the exact TCGA_ACKNOWLEDGEMENT text"
    assert GDC_CITATION in text, f"{doc.name} lacks the exact GDC_CITATION text"
    assert attribution_text(release, dbgap) in text, f"{doc.name} lacks the attribution for {release} / {dbgap}"


def test_readme_has_the_acknowledgements_section_and_links_the_runbook() -> None:
    text = README.read_text(encoding="utf-8")
    assert len(re.findall(r"^## Acknowledgements & data$", text, re.MULTILINE)) == 1
    assert "docs/dataset-tcga-nsclc.md" in text


def _synthetic_yaml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return build_synthetic_cohort(tmp_path, monkeypatch).config_out


@pytest.mark.parametrize(
    "source",
    [
        pytest.param(
            "committed_yaml",
            marks=pytest.mark.skipif(not COMMITTED_YAML.is_file(), reason="committed task config not present"),
            id="committed_yaml",
        ),
        pytest.param("synthetic_render", id="synthetic_render"),
    ],
)
def test_yaml_ack_equals_constant(source: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The generated task YAML carries exactly the constants (committed file, or a SYNTHETIC render of the generator)."""
    path = COMMITTED_YAML if source == "committed_yaml" else _synthetic_yaml(tmp_path, monkeypatch)
    extra = load_task_config(path).extra
    assert extra["acknowledgement"] == TCGA_ACKNOWLEDGEMENT
    assert extra["gdc_citation"] == GDC_CITATION
    dataset = extra["dataset"]
    assert extra["attribution"] == attribution_text(str(dataset["gdc_data_release"]), str(dataset["dbgap_accession"]))


# ------------------------------------------------------------------ identifier-free docs (D-57)
def _scanned_docs() -> dict[str, str]:
    docs = {
        "README.md": README.read_text(encoding="utf-8"),
        "docs/dataset-tcga-nsclc.md": RUNBOOK.read_text(encoding="utf-8"),
        "experiments/README.md": EXPERIMENTS_README.read_text(encoding="utf-8"),
        "data/raw/README.txt": RAW_README.read_text(encoding="utf-8"),
    }
    adr = _adr_section(DECISIONS.read_text(encoding="utf-8"))
    assert adr is not None, "docs/DECISIONS.md has no Phase 6 ADR section to scan (D-57)"
    docs["docs/DECISIONS.md (Phase 6 ADR)"] = adr
    return docs


def test_docs_have_no_barcodes_uuids_filenames() -> None:
    offending = {name: found for name, text in _scanned_docs().items() if (found := _identifier_findings(text))}
    assert offending == {}, f"identifiers in committed docs (D-57): {offending}"


def test_docs_scan_is_not_blind() -> None:
    """The scan flags a barcode, a UUID and a slide file name, and lets the documented examples through."""
    barcode = "TCGA-" + "Z9" + "-" + "A001"
    uuid = "0f8fad5b-d9cb-469f-a165-70867728950e"
    assert _identifier_findings(f"see {barcode} here") == ["TCGA_BARCODE"]
    assert _identifier_findings(f"id {uuid}") == ["GDC_UUID"]
    assert _identifier_findings("file slide-42.svs in a sentence") == ["SVS_FILE_NAME"]
    assert _identifier_findings("`CMU-1.svs`, `case1.svs`, the bare `.svs` extension, `<file_name>.svs`") == []
    assert _identifier_findings("project ids TCGA-LUAD and TCGA-LUSC are not barcodes") == []


# ------------------------------------------------------------------ the Phase 6 ADR
def test_phase6_adr_is_numbered_one_above_the_previous_and_never_adr_25() -> None:
    text = DECISIONS.read_text(encoding="utf-8")
    numbers = [int(n) for n in re.findall(r"^## ADR-(\d+):", text, re.MULTILINE)]
    match = ADR_HEADING.search(text)
    assert match is not None, "the Phase 6 ADR heading is missing"
    adr_number = int(match.group(1))
    assert adr_number != 25, "ADR-25 is reserved for Phase 14"
    # It was the highest ADR when Phase 6 landed; later phases append their own (Phase 7: ADR-36 and ADR-37), so only
    # "numbered above ADR-34 and never ADR-25" stays checkable now.
    assert adr_number <= max(numbers), "the Phase 6 ADR cannot be above the highest ADR number"
    assert adr_number - 1 in numbers, "the Phase 6 ADR number must be one above the previous highest"
    assert numbers.count(adr_number) == 1


def test_phase6_adr_records_the_required_decisions() -> None:
    adr_section = _adr_section(DECISIONS.read_text(encoding="utf-8"))
    assert adr_section is not None
    adr = " ".join(adr_section.split())  # the ADR is hard-wrapped; compare on normalised whitespace
    for needle in (
        "**Status:** Accepted",
        "Release drift",
        "none",
        "D-11 reconciliation",
        "D-13a path safety",
        "C1 to C9",
        "0.53 to 0.55",
        "pilot_01",
        "`balance`",
        "--min-tissue-patches",
        "aggregate_mb_s",
        "no classification performance exists yet",
    ):
        assert needle in adr, f"the Phase 6 ADR lacks {needle!r}"
