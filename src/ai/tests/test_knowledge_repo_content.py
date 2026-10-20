"""Repo-content gates for KB-01: the real ``knowledge/`` tree validates (11-09).

Read-only: these tests never write to the tree (the R-40 session guard in
``conftest.py`` fails the run if the real lock or data store changes).
"""

from pathlib import Path

from wsi_ai.knowledge import guards, registry

REPO_ROOT = Path(__file__).resolve().parents[3]
KNOWLEDGE_DIR = REPO_ROOT / "knowledge"


def _firstparty_files() -> frozenset:
    """The ``repo_file`` values of first-party entries; empty when unloadable."""
    try:
        loaded = registry.load_registry(KNOWLEDGE_DIR)
    except Exception:
        return frozenset()
    return frozenset(e.repo_file for e in loaded.entries if e.first_party and e.repo_file)


def test_repo_registry_validates():
    """``validate_registry`` and the G1-G4 guards report no issues on the tree."""
    assert registry.validate_registry(KNOWLEDGE_DIR) == []
    assert guards.scan_knowledge_tree(KNOWLEDGE_DIR, firstparty_files=_firstparty_files()) == []


def test_no_fixture_sources_in_production():
    """No fixture id or synthetic flag in the production registry."""
    loaded = registry.load_registry(KNOWLEDGE_DIR)
    for entry in loaded.entries:
        assert not registry.is_fixture_source(entry.source_id, entry.flags), entry.source_id


V1_ALLOWLIST_IDS = [
    "nci_pdq_nsclc_treatment_hp",
    "nci_pdq_nsclc_treatment_patient",
    "nci_fs_pathology_reports",
    "nci_biomarker_testing",
    "nci_cancer_staging",
    "nci_dictionary_terms",
    "cdc_lung_cancer_basics",
    "cdc_lung_cancer_symptoms",
    "cdc_lung_cancer_treatment",
    "pmc5876647_inamura2018_ihc",
    "pmc5581350_inamura2017_who",
    "pmc8141968_kcpsg2021_biomarker",
    "pmc10948551_hofman2024_molpath",
    "pmc8525055_guirado2022_mdt",
    "pmc10608158_lalic2023_sampling",
    "statpearls_nbk519578_luad",
    "statpearls_nbk564510_lusc",
    "nhs_lung_cancer_symptoms",
    "nhs_lung_cancer_tests_next_steps",
    "byt_qd4825_2018_nsclc_vi",
]

FIRST_PARTY_IDS = [
    "firstparty_ai_output_explainer_en",
    "firstparty_ai_output_explainer_vi",
]


def test_v1_allowlist_ids_present():
    """The 20 CORPUS section 4 ids are drafted proposed (BYT pending_acquisition)."""
    loaded = registry.load_registry(KNOWLEDGE_DIR)
    by_id = {e.source_id: e for e in loaded.entries}
    assert len(V1_ALLOWLIST_IDS) == 20
    for source_id in V1_ALLOWLIST_IDS:
        assert source_id in by_id, source_id
        expected = "pending_acquisition" if source_id == "byt_qd4825_2018_nsclc_vi" else "proposed"
        assert by_id[source_id].status == expected, source_id
    for source_id in FIRST_PARTY_IDS:
        assert source_id in by_id, source_id
        assert by_id[source_id].status == "proposed", source_id


def test_excluded_entries_present_with_evidence():
    """At least 14 excluded entries, each with reason, evidence URL and check date."""
    loaded = registry.load_registry(KNOWLEDGE_DIR)
    excluded = [e for e in loaded.entries if e.status == "excluded"]
    assert len(excluded) >= 14
    for entry in excluded:
        assert entry.exclusion is not None, entry.source_id
        assert entry.exclusion.reason, entry.source_id
        assert entry.exclusion.evidence_url.startswith("https://"), entry.source_id
        assert entry.exclusion.evidence_quote, entry.source_id
        assert entry.exclusion.checked_at, entry.source_id


def test_every_v1_entry_has_review_record():
    """One review record per v1 and first-party entry, with matching front matter."""
    from wsi_ai.knowledge.registry import load_review_record

    loaded = registry.load_registry(KNOWLEDGE_DIR)
    by_id = {e.source_id: e for e in loaded.entries}
    for source_id in V1_ALLOWLIST_IDS + FIRST_PARTY_IDS:
        record_path = KNOWLEDGE_DIR / "reviews" / f"{source_id}.md"
        assert record_path.is_file(), source_id
        front = load_review_record(record_path)
        assert front.source_id == source_id, source_id
        assert front.licence_id == by_id[source_id].licence.id, source_id


def test_every_active_has_review_record():
    """Every active entry has an existing review record (vacuous before activation)."""
    loaded = registry.load_registry(KNOWLEDGE_DIR)
    for entry in loaded.entries:
        if entry.status != "active":
            continue
        assert entry.review is not None and entry.review.record, entry.source_id
        record = entry.review.record.removeprefix("knowledge/")
        assert (KNOWLEDGE_DIR / record).is_file(), entry.source_id


def test_repo_glossary_min_40_nfc():
    """The repo glossary loads: schema gloss_v1, >= 40 NFC terms, unique ids and vi."""
    import unicodedata

    from wsi_ai.knowledge.glossary import load_glossary_file

    path = KNOWLEDGE_DIR / "glossary" / "nsclc_terms.en-vi.yaml"
    assert path.is_file()
    loaded = load_glossary_file(path)
    assert loaded.glossary_version == "gloss_v1"
    assert len(loaded.terms) >= 40
    ids = [t.id for t in loaded.terms]
    assert len(set(ids)) == len(ids)
    vi_values = [t.vi for t in loaded.terms]
    assert len(set(vi_values)) == len(vi_values)
    for term in loaded.terms:
        for value in (term.id, term.en, term.vi, *term.en_variants, *term.vi_variants):
            assert unicodedata.normalize("NFC", value) == value, term.id


def test_firstparty_explainers_marker_and_length():
    """Both explainers carry the G4 marker, run 300-600 words, state the key phrases."""
    from wsi_ai.knowledge.guards import FIRSTPARTY_MARKER

    for name in ("ai_output_explainer.en.md", "ai_output_explainer.vi.md"):
        text = (KNOWLEDGE_DIR / "firstparty" / name).read_text(encoding="utf-8")
        lines = text.splitlines()
        assert lines[0].strip() == FIRSTPARTY_MARKER, name
        words = text.split()
        assert 300 <= len(words) <= 600, (name, len(words))
    en = (KNOWLEDGE_DIR / "firstparty" / "ai_output_explainer.en.md").read_text(encoding="utf-8")
    assert "association, not localisation" in en
    assert "model confidence, not severity" in en
    vi = (KNOWLEDGE_DIR / "firstparty" / "ai_output_explainer.vi.md").read_text(encoding="utf-8")
    assert "UNVERIFIED" in vi


def test_labels_match_task_config():
    """Registry labels equal the LUAD/LUSC task config label_mapping keys by index."""
    from wsi_ai.tasks.task_config import load_task_config

    config = load_task_config(REPO_ROOT / "experiments" / "configs" / "tcga_nsclc_luad_lusc.yaml")
    expected = [name for name, _ in sorted(config.label_mapping.items(), key=lambda kv: kv[1])]
    loaded = registry.load_registry(KNOWLEDGE_DIR)
    assert list(loaded.labels) == expected
