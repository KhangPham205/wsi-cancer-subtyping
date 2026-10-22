"""Offline logic tests for SPK-05 (``spike_weasyprint_vi``).

Only the render smoke test runs WeasyPrint (skipped when it is not installed);
it writes into ``tmp_path`` and needs no network. The committed measurement is
operator-run (04-04 Task 7), never pytest.
"""

from __future__ import annotations

import unicodedata

import pytest
import spike_weasyprint_vi as s
import spikelib

PDFFONTS_TEXT = """\
name                                 type              encoding         emb sub uni object ID
------------------------------------ ----------------- ---------------- --- --- --- ---------
SDIUIR+Noto-Sans-Bold                CID TrueType      Identity-H       yes yes yes     32  0
HUHQIP+Noto-Sans                     CID TrueType      Identity-H       yes yes yes     36  0
PXIPUI+Noto-Sans-Mono                CID TrueType      Identity-H       yes yes yes     40  0
"""


def _row(name: str, emb: str = "yes", sub: str = "yes") -> dict[str, str]:
    return {"name": name, "type": "CID TrueType", "encoding": "Identity-H", "emb": emb, "sub": sub, "uni": "yes"}


def test_parse_pdffonts_output():
    rows = s.parse_pdffonts(PDFFONTS_TEXT)
    assert [r["name"] for r in rows] == ["SDIUIR+Noto-Sans-Bold", "HUHQIP+Noto-Sans", "PXIPUI+Noto-Sans-Mono"]
    assert rows[0] == {
        "name": "SDIUIR+Noto-Sans-Bold",
        "type": "CID TrueType",
        "encoding": "Identity-H",
        "emb": "yes",
        "sub": "yes",
        "uni": "yes",
    }
    assert s.parse_pdffonts("") == []
    header_only = "\n".join(PDFFONTS_TEXT.splitlines()[:2]) + "\n"
    assert s.parse_pdffonts(header_only) == []


def test_only_embedded_noto_subsets_rule():
    assert s.only_embedded_noto_subsets(s.parse_pdffonts(PDFFONTS_TEXT)) is True
    assert s.only_embedded_noto_subsets([_row("ABCDEF+NotoSans-Regular")]) is True
    assert s.only_embedded_noto_subsets([]) is False  # an empty table is never a vacuous pass
    assert s.only_embedded_noto_subsets([_row("NotoSans-Regular")]) is False  # not a subset name
    assert s.only_embedded_noto_subsets([_row("ABCDEF+NotoSans-Regular"), _row("DejaVuSans")]) is False
    assert s.only_embedded_noto_subsets([_row("ABCDEF+NotoSans-Regular", emb="no")]) is False
    assert s.only_embedded_noto_subsets([_row("ABCDEF+NotoSans-Regular", sub="no")]) is False


def test_nfc_probe_matching():
    expected = "Báo cáo hỗ trợ sàng lọc bằng AI"
    extracted_nfd = "title\n" + unicodedata.normalize("NFD", expected).replace(" ", "\n") + "\nfooter"
    assert extracted_nfd != "title\n" + expected  # really NFD and re-wrapped
    assert s.nfc_probe_matches(expected, extracted_nfd) is True
    assert s.nfc_probe_matches(unicodedata.normalize("NFD", expected), "x " + expected + " y") is True
    assert s.nfc_probe_matches(expected, "Báo cáo hỗ trợ sàng lọc bằng AI".replace("sàng", "sáng")) is False
    # build_html normalises the NFD input paragraph to NFC before rendering
    assert unicodedata.normalize("NFD", s.NFD_PARAGRAPH) == s.NFD_PARAGRAPH != unicodedata.normalize("NFC", s.NFD_PARAGRAPH)
    html = s.build_html(1)
    nfc = unicodedata.normalize("NFC", s.NFD_PARAGRAPH)
    assert nfc in html
    assert s.NFD_PARAGRAPH not in html
    assert unicodedata.is_normalized("NFC", html)


def test_weasyprint_vi_render_smoke(tmp_path, monkeypatch):
    pytest.importorskip("weasyprint")
    # the child resolves --pdf-dir through resolve_cli_path: an absolute WSI_DATA_DIR admits tmp_path
    monkeypatch.setenv("WSI_DATA_DIR", str(tmp_path))
    env = s.run_spike(pdf_dir=tmp_path / "pdf", out=None)
    results = env["results"]
    assert env["honesty_level"] == "REAL-VERIFIED", env.get("blocked_reason")
    assert results["checks"]["only_embedded_noto_subsets"] is True
    assert results["checks"]["vi_roundtrip_ok"] is True
    assert results["child"]["torch_imported_in_child"] is False
    assert results["fetcher"]["refused_count"] == 2
    assert results["fetcher"]["render_ok_with_refusals"] is True
    assert results["fetcher"]["control_default_fetcher_loads_file_probe"] is True
    assert results["render"]["pages_1p"] == 1 and results["render"]["pages_5p"] == 5
    assert env["decision"]["verdict"] == "go" and env["decision"]["adr"] == "ADR-31"
    assert (tmp_path / "pdf" / "report_1p.pdf").is_file()
    spikelib.sanitize(env, forbid_internal_ids=True)
