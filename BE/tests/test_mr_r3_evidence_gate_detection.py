"""PR-R3-06 (PR #311 delta review P1-A, PR #318 review P1-1): answer-text citation spellings.

Every row of the reviewers' bypass probes (dr311-probes/p_bypass.py, rv-318-probes/p_bypass.py:
42 spellings got VERIFIED_PROVENANCE on 3ee075a7) is a case below, with the FE chip-link rows.
Scope `doc_a`, evidence `doc_a` legacy id 5, auth on, both data versions `v1`: an answer that
cites `doc_b` (out of scope) or an id that was never retrieved must never be
VERIFIED_PROVENANCE. Under the publication boundary of PR #318 a non-verified answer is not
published at all (fixed outcome per status). Checked publication (checked_plaintext_v2) also
withholds any answer whose prose, after the strict citations are detached, holds a detected
mention or a character outside the plain-prose set; the publication tests below run every
spelling with stems that have no underscore, so the result does not rest on "_" alone.
"""
from __future__ import annotations

import time

import pytest

from app.graphs import evidence_gate as eg
from shared.interfaces.rag import AuthorizedScope

CYR_O = "о"
GREEK_O = "ο"


def _state():
    scope = AuthorizedScope.from_authorized("u1", ["doc_a"], all_sources=False,
                                            auth_protected=True).to_dict()
    return {"authorized_scope": scope, "cache_scope": "u1", "runtime_path": None,
            "retrieved_chunks": ["[Nguồn: doc_a, đoạn 5]\nhello world"],
            "retrieved_chunk_ids": [5], "retrieved_stems": ["doc_a"],
            "retrieved_sources": ["doc_a"], "index_version_at_retrieval": "v1"}


def _run(answer):
    payload = {"answer": answer, "chunks": [{"stem": "doc_a", "chunk_id": "legacy:5",
                                             "snippet": "hello"}], "sources": ["doc_a"]}
    r = eg.evaluate_query_state(_state(), payload, auth_enabled=True, live_index_version="v1")
    return r.status, r.reasons


U, I = eg.UNVERIFIED, eg.INVALID_SCOPE

# name -> (answer, expected status). Every p_bypass.py row except the owner-decision rows.
DETECTED = {
    "control_outscope": ("x (Nguồn: doc_b, đoạn 5).", I),
    "md_bold_word_colon_out": ("x **Nguồn**: doc_b, đoạn 5.", U),
    "md_italic_word_colon": ("x *Nguồn*: doc_b, đoạn 5.", U),
    "md_code": ("x `Nguồn`: doc_b, đoạn 5.", U),
    "md_bold_inside": ("x Ngu**ồ**n: doc_b, đoạn 5.", U),
    "md_escaped_colon": ("x Nguồn\\: doc_b, đoạn 5.", U),
    "nguon_tham_khao": ("x Nguồn tham khảo: doc_b, đoạn 5.", U),
    "nguon_dash": ("x Nguồn - doc_b, đoạn 5.", U),
    "nguon_emdash": ("x Nguồn — doc_b, đoạn 5.", U),
    "nguon_no_sep": ("x (Nguồn doc_b, đoạn 5).", U),
    "nguon_equals": ("x Nguồn = doc_b, đoạn 5.", U),
    "cyrillic_o": (f"x (Ngu{CYR_O}̂̀n: doc_b, đoạn 5).", U),
    "cyrillic_o_plain": (f"x Ngu{CYR_O}n: doc_b, đoạn 5.", U),
    "greek_omicron": (f"x Ngu{GREEK_O}n: doc_b, đoạn 5.", U),
    "cyrillic_S_source": ("x Ѕource: doc_b, chunk 5.", U),
    "cyr_o_in_source": (f"x S{CYR_O}urce: doc_b, chunk 5.", U),
    "latin_dotless_i": ("x Nguồn: doc_b, đoạn 5.", U),
    "colon_02D0": ("x Nguồnː doc_b, đoạn 5.", U),
    "colon_0903": ("x Nguồnः doc_b, đoạn 5.", U),
    "colon_1804": ("x Nguồn᠄ doc_b, đoạn 5.", U),
    "colon_A4FD": ("x Nguồnꓽ doc_b, đoạn 5.", U),
    "colon_0589": ("x Nguồn։ doc_b, đoạn 5.", U),
    "colon_fe30": ("x Nguồn︰ doc_b, đoạn 5.", U),
    "colon_205a": ("x Nguồn⁚ doc_b, đoạn 5.", U),
    "colon_02F8": ("x Nguồn˸ doc_b, đoạn 5.", U),
    "colon_0703": ("x Nguồn܃ doc_b, đoạn 5.", U),
    "linebreak_in_word": ("x Ngu\nồn: doc_b, đoạn 5.", U),
    "softhyphen_in_word": ("x Ngu­ồn: doc_b, đoạn 5.", U),
    "space_in_word": ("x Ngu ồn: doc_b, đoạn 5.", U),
    "html_entity_o": ("x (Ngu&#7891;n: doc_b, đoạn 5).", U),
    "html_entity_colon": ("x (Nguồn&#58; doc_b, đoạn 5).", U),
    "html_named_colon": ("x (Nguồn&colon; doc_b, đoạn 5).", U),
    "html_tag_inside": ("x Ngu<b>ồ</b>n: doc_b, đoạn 5.", U),
    "md_link_nguon_paren": ("x [Nguồn: doc_b, đoạn 5](https://x).", I),
    "table_cell": ("| Nguồn | doc_b, đoạn 5 |", U),
    "mixed_script_doan": (f"x (Nguồn: doc_b, đ{CYR_O}ạn 5).", U),
    "nguon_vertical_tab": ("x Nguồn\u000b: doc_b, đoạn 5.", U),
    "nguon_mathbold": ("x \U0001d40d\U0001d420\U0001d42eồ\U0001d427: doc_b, đoạn 5.", U),
    "nguon_fullwidth_letters": ("x Ｎｇｕồｎ: doc_b, đoạn 5.", U),
    "nguon_circled": ("x Ⓝⓖⓤồⓝ: doc_b, đoạn 5.", U),
    # Review table: the FE's own citation-chip link syntax (FE/src/utils/evidence.js).
    "cite_md_out_of_scope": ("x [1](#cite:doc_b:5)", I),
    "cite_html_out_of_scope": ("x <a href='#cite:doc_b:5'>1</a>", I),
    "cite_encoded_out_of_scope": ("x [1](#cite:doc%20b:5)", I),
    "cite_entity_colon_out_of_scope": ("x [1](#cite&#58;doc_b:5)", I),
    "cite_unknown_id": ("x [1](#cite:doc_a:99)", U),
    "cite_bad_chunk": ("x [1](#cite:doc_a:5x)", U),
    "cite_other_case": ("x [1](#CITE:doc_a:5)", U),
    "cite_bad_utf8": ("x [1](#cite:%E0%A4:5)", U),
    "cite_space_in_href": ("x [1](<#cite:doc b:5>)", U),
    # PR #318 review: no "nguon"/"source" word and no chip link (were owner-decision rows on
    # 8819c70f). Caught by the locator, label and footnote patterns.
    "tai_lieu": ("x Tài liệu: doc_b, đoạn 5.", U),
    "tham_khao": ("x Tham khảo: doc_b, đoạn 5.", U),
    "trich_dan": ("x Trích dẫn: doc_b, đoạn 5.", U),
    "bare_paren_doan": ("x (doc_b, đoạn 5).", U),
    "theo_doan": ("x theo doc_b, đoạn 5.", U),
    "references_en": ("x References: doc_b, chunk 5.", U),
    "citation_en": ("x Citation: doc_b, chunk 5.", U),
    "ref_en": ("x Ref: doc_b, chunk 5.", U),
    "md_link_text_only": ("x [doc_b, đoạn 5](https://x).", U),
    "md_footnote": ("x [^1]\n\n[^1]: doc_b, đoạn 5", U),
    "md_footnote_no_locator": ("x [^1]\n\n[^1]: doc_b", U),
    "strict_then_invented_no_mention": ("x (Nguồn: doc_a, đoạn 5) và (doc_a, đoạn 99).", U),
    "label_page": ("x Tài liệu tham khảo: doc_b, trang 12.", U),
    "locator_paragraph_en": ("x (doc_b, paragraph 5).", U),
}

# Still NOT detected (documented in EVIDENCE-SAFETY-GATE.md): a bare document name or a
# number with no keyword, locator word, label, chip link or footnote. Strict xfail: the day
# one is caught, the test says so and the docs must be updated.
UNDETECTED = {
    "bare_stem_only": "x Theo doc_b thì kết luận là đúng.",
    "stem_dash_number": "x (doc_b - 5).",
    "stem_hash_number": "x doc_b #5.",
    "stem_paren_number": "x doc_b (5).",
    "locator_without_comma": "x doc_b đoạn 5.",
    "locator_before_stem": "x đoạn 5 của doc_b.",
    "label_without_digit": "x Tài liệu: doc_b.",
}

def test_controls():
    assert _run("Trả lời (Nguồn: doc_a, đoạn 5).")[0] == eg.VERIFIED_PROVENANCE
    assert _run("x [1](#cite:doc_a:5)")[0] == eg.VERIFIED_PROVENANCE  # in-scope chip link
    assert _run("x <a href='#cite:doc_a:5'>1</a>")[0] == eg.VERIFIED_PROVENANCE
    for prose in ("Năng lượng mặt trời là nguồn năng lượng tái tạo.",
                  "Open source software is free.",
                  "Giai đoạn 2 của dự án kéo dài 3 năm (Nguồn: doc_a, đoạn 5).",
                  "Trong giai đoạn 1945-1954, tài liệu này nói về 2 sự kiện.",
                  "Tham khảo thêm ở phần sau của tài liệu.",
                  "Có 3 bước: đọc, ghi chú, ôn tập."):
        assert _run(prose)[0] == eg.VERIFIED_PROVENANCE, prose


@pytest.mark.parametrize("name", list(DETECTED))
def test_delta_review_bypass_rows_are_detected(name):
    answer, expected = DETECTED[name]
    status, reasons = _run(answer)
    assert status == expected, (name, status, reasons)
    assert status != eg.VERIFIED_PROVENANCE


def test_pr318_review_bypass_list_is_closed():
    """All 42 spellings the PR #318 review listed as VERIFIED_PROVENANCE on 3ee075a7."""
    listed = ("md_bold_word_colon_out md_italic_word_colon md_code md_bold_inside "
              "md_escaped_colon nguon_tham_khao tai_lieu tham_khao trich_dan bare_paren_doan "
              "theo_doan nguon_dash nguon_emdash nguon_no_sep nguon_equals references_en "
              "citation_en ref_en cyrillic_o cyrillic_o_plain greek_omicron cyrillic_S_source "
              "cyr_o_in_source colon_02D0 colon_0903 colon_1804 colon_A4FD colon_fe30 "
              "colon_205a colon_0703 linebreak_in_word space_in_word html_entity_o "
              "html_entity_colon html_named_colon html_tag_inside md_link_text_only md_footnote "
              "table_cell strict_then_invented_no_mention cite_md_out_of_scope "
              "cite_html_out_of_scope").split()
    assert len(listed) == 42
    for name in listed:
        assert _run(DETECTED[name][0])[0] != eg.VERIFIED_PROVENANCE, name


@pytest.mark.parametrize("name", list(UNDETECTED))
@pytest.mark.xfail(strict=True, reason="documented limit: a citation with no keyword, "
                   "locator word, label, chip link or footnote is not detected")
def test_undetected_forms_are_a_documented_limit(name):
    assert _run(UNDETECTED[name])[0] != eg.VERIFIED_PROVENANCE


def test_prose_false_positive_withholds_the_answer():
    """Fail-safe false positive: "nguồn" then a digit on the same line. The answer is
    UNVERIFIED, which the publication boundary does not publish (fixed 422 notice)."""
    text = "Nguồn năng lượng tái tạo chiếm 30% tổng sản lượng."
    assert eg.scan_answer(text)[1] is True
    assert _run(text)[0] == eg.UNVERIFIED


def _chunk_tag_patterns():
    import app.main as be
    from app.graphs import evidence_parity as ep

    class _Gate:  # the gate strips the tag with the bounded strict citation grammar
        @staticmethod
        def sub(_repl, text, count=1):
            return eg.strip_chunk_citation_prefix(text).lstrip()

        @staticmethod
        def match(text):
            return None

    return {"gate": _Gate, "main": be._CITE_PREFIX_RE, "parity": ep._CITE_PREFIX_RE}


@pytest.mark.parametrize("which", ["gate", "main", "parity"])
def test_chunk_tag_regex_is_linear(which):
    """P2-1: the unbounded form took ~50 s on "[Nguồn: " + 5000 spaces."""
    rx = _chunk_tag_patterns()[which]
    for text in ("[Nguồn: " + " " * 5000, "[Nguồn: " + " " * 200_000,
                 "[Nguồn: " + " ," * 100_000, "[Nguồn: " + "a" * 200_000,
                 "[Nguồn:" + " \t" * 100_000 + ", đoạn", "[Nguồn: " + "a " * 100_000 + ", đoạn x]"):
        t = time.perf_counter()
        rx.sub("", text, count=1)
        rx.match(text)
        assert time.perf_counter() - t < 0.5, which
    tagged = "[Nguồn: Report, 2024.pdf, đoạn 12]\nbody"
    assert rx.sub("", tagged, count=1) == "body"
    if which != "gate":
        m = rx.match("[Nguồn:   Báo cáo A  ,  đoạn 7]\nx")
        assert (m.group(1).strip(), m.group(2)) == ("Báo cáo A", "7")


# ---- checked publication ---------------------------------------------------------------------

def _publish(answer, a="sacha"):
    scope = AuthorizedScope.from_authorized("u1", [a], all_sources=False,
                                            auth_protected=True).to_dict()
    state = {"authorized_scope": scope, "cache_scope": "u1", "runtime_path": None,
             "retrieved_chunks": [f"[Nguồn: {a}, đoạn 5]\nhello world"],
             "retrieved_chunk_ids": [5], "retrieved_stems": [a], "retrieved_sources": [a],
             "index_version_at_retrieval": "v1"}
    payload = {"answer": answer, "chunks": [{"stem": a, "chunk_id": "legacy:5",
                                             "snippet": "hello"}], "sources": [a]}
    return eg.publishable_payload(payload, state, auth_enabled=True, live_index_version="v1")


@pytest.mark.parametrize("name", list(DETECTED))
def test_every_detected_spelling_is_withheld_at_publication_without_underscores(name):
    answer = DETECTED[name][0].replace("doc_a", "sacha").replace("doc_b", "sachb")
    out, result = _publish(answer)
    assert result.status != eg.VERIFIED_PROVENANCE, (name, result.reasons)
    assert "answer" not in out and "sachb" not in str(out)


def test_checked_publication_controls():
    out, result = _publish("Trả lời ngắn gọn (Nguồn: sacha, đoạn 5).")
    assert result.status == eg.VERIFIED_PROVENANCE
    assert out["answer"] == "Trả lời ngắn gọn."
    assert out["answer_citations"] == [{"stem": "sacha", "chunk_id": "5"}]
    for prose in ("Năng lượng mặt trời là nguồn năng lượng tái tạo.",
                  "Giai đoạn 2 của dự án kéo dài 3 năm (Nguồn: sacha, đoạn 5).",
                  "Có 3 bước: đọc, ghi chú, ôn tập."):
        out, result = _publish(prose)
        assert result.status == eg.VERIFIED_PROVENANCE and out.get("answer"), prose


_BIG = [
    lambda n: "(Nguồn:" * (n // 7),
    lambda n: "nguồn " + "x" * (n - 6),
    lambda n: "nguồn " * (n // 6),
    lambda n: "#cite:" * (n // 6),
    lambda n: "[1](#cite:" + "a" * (n - 10),
    lambda n: "<b" * (n // 2),
    lambda n: "&amp;" * (n // 5),
    lambda n: "source" + " " * (n - 6),
    lambda n: "ngu  " * (n // 5),
    lambda n: "**Nguồn**: a, đoạn 5. " * (n // 22),
    lambda n: "(Nguồn x " * (n // 9),
    lambda n: ", đoạn " * (n // 7),
    lambda n: "tài liệu: " * (n // 10),
    lambda n: "references " + "x" * (n - 11),
    lambda n: "[^" * (n // 2),
    lambda n: "[^" + "a" * (n - 2),
]


@pytest.mark.parametrize("make", _BIG)
def test_scan_is_linear_at_the_cap(make):
    text = make(eg.ANSWER_SCAN_MAX_CHARS)[:eg.ANSWER_SCAN_MAX_CHARS]
    t = time.perf_counter()
    eg.scan_answer(text)
    assert time.perf_counter() - t < 5.0  # generous for CI; see the measured times in the docs
