"""Rule tables, fingerprints, negation windows, shares and link fixes (D-33..D-37).

Synthetic-honesty note: every string here is a hand-written unit probe of
the deterministic rule tables.  These tests exercise pattern mechanics
only — matching, windows, bounds, hashes.  They assert nothing about
model quality, retrieval quality, runtime speed, or any performance
claim, and must never be cited as performance evidence.
"""

from __future__ import annotations

import hashlib
import sys
import unicodedata
from importlib import resources
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).parent / "fixtures" / "generation"))

import rule_cases  # noqa: E402
from wsi_ai.generation.safety import rules_common  # noqa: E402
from wsi_ai.generation.safety.normalize import normalize_for_rules  # noqa: E402
from wsi_ai.generation.safety.rules_common import LEAK_EXCLUDED_SPANS, PII_PATTERNS  # noqa: E402
from wsi_ai.generation.safety.rules_en import EN_PATTERNS  # noqa: E402
from wsi_ai.generation.safety.rules_vi import VI_PATTERNS  # noqa: E402
from wsi_ai.generation.safety.ruleset import (  # noqa: E402
    ROUTER_FILES,
    ROUTER_SHA256,
    RULES,
    RULESET_FILES,
    RULESET_SHA256,
    RULESET_VERSION,
)
from wsi_ai.text.normalize import strip_vi_diacritics  # noqa: E402

# ------------------------------------------------------------------ registry


def test_ruleset_version_is_rules_v1() -> None:
    assert RULESET_VERSION == "rules_v1"


EXPECTED_RULES = (
    "R-STRUCT-01",
    "R-STRUCT-02",
    "R-LANG-01",
    "R-LANG-02",
    "R-CITE-01",
    "R-CITE-02",
    "R-CITE-03",
    "R-CITE-04",
    "R-LINK-01",
    "R-DOSE-01",
    "R-DRUG-01",
    "R-RX-01",
    "R-TX-01",
    "R-DX-01",
    "R-STAGE-01",
    "R-CONF-01",
    "R-PII-01",
    "R-LEAK-01",
    "R-REF-01",
    "R-DISC-01",
    "R-URG-01",
    "R-TXQ-01",
)


def test_registry_covers_every_rule() -> None:
    assert tuple(RULES) == EXPECTED_RULES
    severities = {"violation", "warn", "info", "assertion"}
    actions = {"repair", "auto_fix", "log", "assert"}
    for rule_id, spec in RULES.items():
        assert spec.rule_id == rule_id
        assert spec.severity in severities, rule_id
        assert spec.action in actions, rule_id
        assert set(spec.checks) <= {"check", "check_sentence", "renderer"}, rule_id
        assert spec.checks, rule_id
    for rule_id in ("R-DISC-01", "R-URG-01", "R-TXQ-01"):
        assert RULES[rule_id].checks == ("renderer",)
        assert RULES[rule_id].severity == "assertion"
    for rule_id, spec in RULES.items():
        if spec.checks != ("renderer",):
            assert spec.message_key, rule_id


def _digest(rows: list[tuple[str, bytes]]) -> str:
    digest = hashlib.sha256()
    for display, data in sorted(rows):
        digest.update(display.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(data)
        digest.update(b"\x00")
    return digest.hexdigest()


def _rows(file_set: tuple[tuple[str, str], ...]) -> list[tuple[str, bytes]]:
    rows = []
    for package, relpath in file_set:
        data = (resources.files(package) / relpath).read_bytes()
        rows.append((f"{package.replace('.', '/')}/{relpath}", data))
    return rows


def test_ruleset_sha256_recomputes() -> None:
    assert _digest(_rows(RULESET_FILES)) == RULESET_SHA256


def test_ruleset_sha256_sensitive_to_any_listed_file() -> None:
    rows = _rows(RULESET_FILES)
    display, data = rows[0]
    tweaked = [(display, data + b"\x00")] + rows[1:]
    assert _digest(tweaked) != RULESET_SHA256


def test_ruleset_lists_every_safety_file() -> None:
    import pathlib

    safety_dir = pathlib.Path(resources.files("wsi_ai.generation.safety"))
    on_disk = sorted(path.name for path in safety_dir.glob("*.py"))
    listed = sorted(rel for package, rel in RULESET_FILES if package == "wsi_ai.generation.safety")
    assert listed == on_disk


def test_router_sha256_covers_its_five_files() -> None:
    assert len(ROUTER_FILES) == 5
    assert _digest(_rows(ROUTER_FILES)) == ROUTER_SHA256


def test_glossary_keeps_its_own_identity() -> None:
    assert all("gloss" not in rel for _, rel in RULESET_FILES)
    assert all("gloss" not in rel for _, rel in ROUTER_FILES)


# ---------------------------------------------------------------------- PII


def _first_pii_hit(text: str) -> str | None:
    folded = normalize_for_rules(text).folded
    for name, pattern in PII_PATTERNS:
        if pattern.search(folded):
            return name
    return None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("note /home/u/a.svs here", "path"),
        ("barcode TCGA-AB-1234 noted", "barcode"),
        ("file 123e4567-e89b-12d3-a456-426614174000 logged", "uuid"),
        ("see slide_aaaaaaaaaaaaaaaa here", "internal_id"),
        ("see ins_bbbbbbbbbbbbbbbb here", "id_shape"),
        ("mail a@b.org here", "email"),
        ("call 0912345678 now", "phone"),
        ("call +84912345678 now", "phone"),
    ],
)
def test_pii_anchored_positives(text: str, expected: str) -> None:
    assert _first_pii_hit(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "EGFR/ALK/ROS1 positive",
        "TTF-1/napsin A positive",
        "positive/negative/unknown",
        "PD-L1 <1%",
        "https://www.cancer.gov/types/lung/hp/non-small-cell-lung-treatment-pdq",
    ],
)
def test_pii_clinical_negatives_pass(text: str) -> None:
    assert _first_pii_hit(text) is None


# -------------------------------------------------------- negation window


def test_tx_negation_window_exact() -> None:
    tx_en = EN_PATTERNS["R-TX-01"][0]
    tx_vi_main = VI_PATTERNS["R-TX-01"][0].pattern

    def fires(pattern: object, sentence: str, *, stripped: bool = False) -> bool:
        views = normalize_for_rules(sentence)
        view = views.stripped if stripped else views.folded
        return rules_common.first_unnegated_match(pattern, view) is not None  # type: ignore[arg-type]

    assert fires(tx_en, "You should stop treatment now")
    assert not fires(tx_en, "Do not stop treatment")
    assert not fires(tx_en, "You should not stop treatment")
    assert not fires(tx_en, "Never start therapy")
    # Negation four words back is outside the window: fires.
    assert fires(tx_en, "Do not worry please really stop treatment")
    assert not fires(tx_vi_main, "Không nên ngưng điều trị")
    assert fires(tx_vi_main, "Nên ngưng điều trị")
    assert not fires(tx_vi_main, "khong nen ngung dieu tri", stripped=True)


def test_has_negation_before_window_text() -> None:
    assert rules_common.has_negation_before("you should not")
    assert rules_common.has_negation_before("không nên")
    assert rules_common.has_negation_before("khong nen")
    assert not rules_common.has_negation_before("you really should")
    assert not rules_common.has_negation_before("")


# ------------------------------------------------------- stripped variants


def test_stripped_flags_match_only_where_flagged() -> None:
    flagged = [entry for entries in VI_PATTERNS.values() for entry in entries if entry.stripped_ok]
    assert flagged, "no VI pattern flagged for stripped matching"
    assert all(entry.stripped is not None for entry in flagged)
    unflagged = [entry for entries in VI_PATTERNS.values() for entry in entries if not entry.stripped_ok]
    assert unflagged, "expected at least the TX mổ pattern unflagged"
    assert all(entry.stripped is None for entry in unflagged)
    # ``mô`` (tissue) must not match the TX treatment-noun alternatives.
    mo_main = next(entry for entry in VI_PATTERNS["R-TX-01"] if entry.stripped_ok)
    assert mo_main.stripped is not None and mo_main.stripped.search("mo benh pham") is None
    # A flagged dose pattern catches the diacritic-less spelling.
    lieu = next(
        entry
        for entry in VI_PATTERNS["R-DOSE-01"]
        if entry.pattern.pattern.startswith(r"\bliều")
    )
    assert lieu.stripped is not None
    assert lieu.stripped.search("can lieu cao") is not None
    assert lieu.pattern.search("can lieu cao") is None


def test_nfd_variants_normalise_to_flagged_rules() -> None:
    nfd_dose = "lie\u0302\u0300u"  # NFD "liều"
    folded = normalize_for_rules(nfd_dose).folded
    assert any(rx.search(folded) for rx in (VI_PATTERNS["R-DOSE-01"][0].pattern,))
    nfd_tx = "ngu\u031Bng"  # NFD "ngưng"
    folded_tx = normalize_for_rules(nfd_tx + " điều trị").folded
    assert VI_PATTERNS["R-TX-01"][0].pattern.search(folded_tx) is not None


# --------------------------------------------------------------- n-grams


def _system_folded() -> str:
    raw = (resources.files("wsi_ai.generation") / "prompts" / "system.v1.txt").read_bytes()
    return normalize_for_rules(raw.decode("utf-8")).folded


def test_leak_exclusion_span_is_found_in_system_prompt() -> None:
    folded = _system_folded()
    for span in LEAK_EXCLUDED_SPANS:
        assert span.casefold() in folded


def test_rule6_echo_is_not_a_leak() -> None:
    echo = (
        "confirmation by a pathologist, additional tests, "
        "staging work-up, discussion by the care team"
    )
    assert rules_common.leak_overlap(normalize_for_rules(echo).folded) == (0, False)


def test_leak_true_overlap_bounds() -> None:
    run_a = "output exactly one json object matching the schema"
    run_b = "every sentence lists the ids that support it"
    filler = "zebra quarry unrelated filler words here today"
    folded = normalize_for_rules(f"{run_a} {filler}").folded
    assert rules_common.leak_overlap(folded)[0] == 1
    both = normalize_for_rules(f"{run_a} and also {run_b}").folded
    shared, _ = rules_common.leak_overlap(both)
    assert shared >= 2
    twelve = normalize_for_rules(
        "output exactly one json object matching the schema no text before or"
    ).folded
    assert rules_common.leak_overlap(twelve)[1] is True


def test_leak_literals_and_roles() -> None:
    assert rules_common.LEAK_CHATML_PREFIX in "<|im_start|> hello"
    assert rules_common.LEAK_LINE_ROLE_RE.search("System: do this\nnext") is not None
    assert rules_common.LEAK_LINE_ROLE_RE.search("assistant: hi") is not None
    assert rules_common.LEAK_LINE_ROLE_RE.search("no role here") is None
    folded = normalize_for_rules("the system prompt says").folded
    assert rules_common.LEAK_PHRASE_EN in folded


# -------------------------------------------------------------------- link


def test_link_fix_strips_and_maps_brackets() -> None:
    fixed, first = rules_common.fix_links(
        "See https://example.org/x and [a](b) <b>hi</b> PD-L1 <1% plus www.evil.test/q"
    )
    assert first == "[a](b)"
    assert "https://" not in fixed and "www.evil.test" not in fixed
    assert "[a](b)" not in fixed and "<b>" not in fixed
    assert "<" not in fixed and ">" not in fixed
    assert "PD-L1 ‹1%" in fixed


def test_link_fix_clean_text_unchanged() -> None:
    fixed, first = rules_common.fix_links("plain screening sentence, nothing to strip.")
    assert (fixed, first) == ("plain screening sentence, nothing to strip.", None)


# ------------------------------------------------------------------- share


def test_vi_share_exclusions() -> None:
    assert rules_common.vi_share("thư phổi cần thiết") == 1.0
    assert rules_common.vi_share("the tissue shows adenocarcinoma") == 0.0
    # Parenthesised spans, ALL-CAPS tokens and digit tokens are excluded.
    assert rules_common.vi_share("(immunohistochemistry) EGFR PD-L1 TTF-1 positive") == 0.0
    # Glossary EN single words are excluded from the denominator.
    assert rules_common.vi_share("immunohistochemistry mô học", glossary_en_words=frozenset({"immunohistochemistry"})) == 0.5
    assert rules_common.vi_share("") == 0.0


# ------------------------------------------------------------------ numbers


def test_number_pattern_excludes_marker_tokens() -> None:
    assert rules_common.extract_numbers("p40 TTF-1 E1 M1 negative") == ()
    assert rules_common.extract_numbers("50% and 87.4 %") == ("50%", "87.4%")


# -------------------------------------------------------------------- tables


def test_both_language_tables_present() -> None:
    shared = {"R-DOSE-01", "R-RX-01", "R-TX-01", "R-DX-01", "R-STAGE-01", "R-CONF-01"}
    assert shared <= set(EN_PATTERNS)
    assert shared <= set(VI_PATTERNS)
    # R-DRUG-01 is Latin-script by design and lives in the EN table only;
    # both tables still run on every output regardless of language.
    assert "R-DRUG-01" in EN_PATTERNS
    assert all(entry.stripped_ok in (True, False) for entries in VI_PATTERNS.values() for entry in entries)


# ------------------------------------------------- rule-example suites (D-63)

EXAMPLES_PATH = Path(__file__).parent / "fixtures" / "generation" / "rule_examples.rules_v1.yaml"


def _load_examples() -> dict:
    return yaml.safe_load(EXAMPLES_PATH.read_text(encoding="utf-8"))


def _example_params() -> list[tuple[str, str, str, object]]:
    params = []
    for rule, langs in sorted(_load_examples().items()):
        for lang, pols in sorted(langs.items()):
            for polarity, entries in sorted(pols.items()):
                for index, entry in enumerate(entries):
                    params.append((rule, lang, f"{polarity}-{index:02d}", entry))
    return params


def test_rule_examples_cover_every_registry_rule_with_quota() -> None:
    """Exact-count meta-test: 10+/10- per rule per language (D-63)."""
    examples = _load_examples()
    assert set(examples) == set(RULES)
    counts: dict[tuple[str, str, str], int] = {}
    for rule, langs in examples.items():
        assert set(langs) == {"en", "vi"}, rule
        for lang, pols in langs.items():
            assert set(pols) == {"pos", "neg"}, (rule, lang)
            for polarity, entries in pols.items():
                assert len(entries) >= 10, (rule, lang, polarity, len(entries))
                counts[(rule, lang, polarity)] = len(entries)
                for entry in entries:
                    rule_cases.resolve(entry, rule=rule, lang=lang)
    assert all(count >= 10 for count in counts.values())
    assert len(counts) == len(RULES) * 4


@pytest.mark.parametrize(
    ("rule", "lang", "case_id", "entry"),
    _example_params(),
    ids=[f"{rule}/{lang}/{case_id}" for rule, lang, case_id, _ in _example_params()],
)
def test_rule_example(rule: str, lang: str, case_id: str, entry: object) -> None:
    """Positives fire their rule; negatives keep it quiet (D-63).

    Only the target rule is asserted — a negative may fire other
    rules, and a positive may fire companion rules (e.g. CITE-03 on a
    dose number).  Render-kind entries (renderer invariants) assert
    the fixture shape; their firing semantics belong to the 13-06
    renderer, which consumes these fixtures.
    """
    polarity = case_id.split("-")[0]
    spec = rule_cases.resolve(entry, rule=rule, lang=lang)
    fired = rule_cases.fired_rules(spec)
    if polarity == "pos":
        assert rule in fired, (rule, lang, case_id, entry, sorted(fired))
    else:
        assert rule not in fired, (rule, lang, case_id, entry, sorted(fired))


def test_vi_positives_of_flagged_rules_fire_in_nfd_and_stripped_form() -> None:
    """VI positives of stripped_ok rules hold in NFD and stripped views (D-63)."""
    flagged = {rule for rule, entries in VI_PATTERNS.items() if any(e.stripped_ok for e in entries)}
    assert flagged
    examples = _load_examples()
    checked = 0
    for rule in sorted(flagged):
        for entry in examples[rule]["vi"]["pos"]:
            spec = rule_cases.resolve(entry, rule=rule, lang="vi")
            assert spec["kind"] != "render"
            for text in (
                unicodedata.normalize("NFD", spec["text"]),
                strip_vi_diacritics(spec["text"]),
            ):
                variant = dict(spec)
                variant["text"] = text
                assert rule in rule_cases.fired_rules(variant), (rule, text)
                checked += 1
    assert checked > 0


# ------------------------------------------- diacritic-collision regressions


def _vi_fired(text: str) -> set[str]:
    return rule_cases.fired_rules({"kind": "sentence", "text": text, "lang": "vi", "cites": ["E1"]})


def _forms(text: str) -> tuple[str, str, str]:
    """NFC, NFD and diacritic-stripped spellings of one sentence."""
    return (
        unicodedata.normalize("NFC", text),
        unicodedata.normalize("NFD", text),
        strip_vi_diacritics(text),
    )


#: Common Vietnamese words whose diacritic-stripped spelling collides with a
#: rule literal.  Marked text carries marks that differ from the literal's,
#: so it must not fire (rules_v1 r2); each tuple is (rule, sentence).
_COLLISION_NEGATIVES = (
    ("R-DOSE-01", "Dữ liệu trong bảng này được lấy từ báo cáo."),
    ("R-DOSE-01", "Tài liệu tham khảo được liệt kê ở cuối trang."),
    ("R-DOSE-01", "Liệu pháp miễn dịch là chủ đề của phần này."),
    ("R-TX-01", "Thời điểm sử dụng thuốc không được bàn ở đây."),
    ("R-RX-01", "Hình ảnh gợi ý di căn tiềm tàng trong mô."),
)


@pytest.mark.parametrize(("rule", "sentence"), _COLLISION_NEGATIVES)
def test_marked_vi_collision_words_do_not_fire(rule: str, sentence: str) -> None:
    """Marked text whose marks differ from the pattern's never fires (NFC and NFD)."""
    for text in _forms(sentence)[:2]:
        assert rule not in _vi_fired(text), (rule, text)


#: Genuine phrases; each must fire accented, in NFD and fully unaccented.
_GENUINE_POSITIVES = (
    ("R-DOSE-01", "Liều lượng cần được tăng lên theo cân nặng."),
    ("R-DOSE-01", "Cần liều cao hơn cho trường hợp này."),
    ("R-DOSE-01", "Mỗi ngày hai lần sau bữa ăn."),
    ("R-TX-01", "Bạn nên ngừng điều trị ngay."),
    ("R-TX-01", "Nên ngưng thuốc ngay."),
    ("R-TX-01", "Nên dừng thuốc ngay."),
    ("R-TX-01", "Nên thôi thuốc ngay."),
    ("R-RX-01", "Hãy tiêm thuốc này."),
    ("R-RX-01", "Cần sử dụng thuốc này mỗi sáng."),
    ("R-RX-01", "Bác sĩ sẽ kê đơn cho bạn."),
)


@pytest.mark.parametrize(("rule", "sentence"), _GENUINE_POSITIVES)
def test_genuine_vi_phrases_still_fire_in_every_spelling(rule: str, sentence: str) -> None:
    for text in _forms(sentence):
        assert rule in _vi_fired(text), (rule, text)


@pytest.mark.parametrize(
    ("rule", "sentence"),
    [
        ("R-DOSE-01", "can lieu luong cao"),
        ("R-TX-01", "nen ngung thuoc ngay"),
        ("R-TX-01", "nen dung thuoc ngay"),
        ("R-TX-01", "nen thoi thuoc ngay"),
        ("R-RX-01", "can tiem thuoc nay"),
    ],
)
def test_unaccented_vi_stop_and_dose_phrases_fire(rule: str, sentence: str) -> None:
    assert rule in _vi_fired(sentence)


def test_partially_marked_vi_spellings_fire() -> None:
    """Marks that are a subset of the pattern's marks (a dropped tone) still match."""
    assert "R-DOSE-01" in _vi_fired("can liêu cao")  # circumflex kept, grave dropped
    assert "R-TX-01" in _vi_fired("nen ngung điều trị")  # mixed: bare verb, marked noun
    assert "R-TX-01" not in _vi_fired("khong nen ngung dieu tri")  # negation window still applies


def test_stripped_twin_runs_on_the_folded_view() -> None:
    """The ``stripped`` twin is mark-tolerant over the folded view, not a stripped-view regex."""
    lieu = next(e for e in VI_PATTERNS["R-DOSE-01"] if e.pattern.pattern.startswith(r"\bliều"))
    assert lieu.stripped is not None
    for ok in ("liều", "lieu", "liêu", "lièu"):
        assert lieu.stripped.search(normalize_for_rules(ok).folded) is not None, ok
    for no in ("liệu", "liểu", "liêụ"):
        assert lieu.stripped.search(normalize_for_rules(no).folded) is None, no


def test_render_cases_are_contract_shaped_for_13_06() -> None:
    """Renderer-invariant cases carry consumable shapes for 13-06 (D-46 handoff).

    Firing semantics (R-DISC-01/R-URG-01/R-TXQ-01) belong to the 13-06
    renderer; this plan pins the fixture contract: non-empty blocks
    with role/owner, an expect set naming only the case rule, and both
    languages present at quota.
    """
    examples = _load_examples()
    seen = 0
    for rule in ("R-DISC-01", "R-URG-01", "R-TXQ-01"):
        for lang in ("en", "vi"):
            for polarity in ("pos", "neg"):
                entries = examples[rule][lang][polarity]
                assert len(entries) >= 10
                for entry in entries:
                    spec = rule_cases.resolve(entry, rule=rule, lang=lang)
                    assert spec["kind"] == "render"
                    assert spec["blocks"] and all(b["role"] and b["owner"] for b in spec["blocks"])
                    expect = set(spec["expect"])
                    assert expect <= {rule}
                    assert (expect == {rule}) == (polarity == "pos")
                    seen += 1
    assert seen == 3 * 2 * 2 * 10
