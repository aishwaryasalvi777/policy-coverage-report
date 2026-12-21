"""The citation check is the product's trust guarantee, so it gets the most tests."""

from conftest import item
from policy_report.verifier import verify_items


def _page_of(doc, phrase):
    return next(p.number for p in doc.pages if phrase in p.text)


def test_exact_quote_passes(synthetic_doc):
    pg = _page_of(synthetic_doc, "Earth movement")
    ok, dropped = verify_items(
        [
            item(
                page=pg,
                quote="Earth movement, including earthquake, landslide, mudflow, sinkhole and volcanic eruption.",
            )
        ],
        synthetic_doc,
    )
    assert not dropped and ok[0].match_type == "exact" and ok[0].boxes


def test_curly_quotes_ligatures_and_spacing_are_tolerated(synthetic_doc):
    pg = _page_of(synthetic_doc, "unﬁt to live in")  # PDF text has an "ﬁ" ligature
    ok, dropped = verify_items(
        [
            item(
                kind="coverage",
                topic="loss_of_use",
                page=pg,
                quote="makes the residence premises  unfit to live in, we pay the necessary",
            )
        ],
        synthetic_doc,
    )
    assert not dropped and ok[0].match_type == "exact"


def test_invented_quote_is_dropped(synthetic_doc):
    ok, dropped = verify_items(
        [
            item(
                page=2,
                quote="We cover all water damage of any kind including floods and hurricanes at full value.",
            )
        ],
        synthetic_doc,
    )
    assert not ok and "not found" in dropped[0].reason


def test_slightly_altered_quote_passes_as_fuzzy(synthetic_doc):
    pg = _page_of(synthetic_doc, "Wear and tear")
    ok, _ = verify_items(
        [
            item(
                topic="wear_and_tear",
                page=pg,
                quote="Wear and tear, deterioration, mechanical breakdown, or any quality in property that causes it to damage itself.",
            )
        ],
        synthetic_doc,
    )
    assert ok and ok[0].match_type == "fuzzy" and ok[0].match_score >= 90


def test_amount_not_in_quote_is_dropped(synthetic_doc):
    pg = _page_of(synthetic_doc, "jewelry, watches")
    ok, dropped = verify_items(
        [
            item(
                kind="limit",
                topic="high_value_items",
                page=pg,
                amount="$5,000",
                quote="in total for loss by theft of jewelry, watches, furs and precious stones.",
            )
        ],
        synthetic_doc,
    )
    assert not ok and "5000" in dropped[0].reason


def test_amount_in_quote_passes(synthetic_doc):
    pg = _page_of(synthetic_doc, "jewelry, watches")
    ok, dropped = verify_items(
        [
            item(
                kind="limit",
                topic="high_value_items",
                page=pg,
                amount="$1,500",
                quote="$1,500 in total for loss by theft of jewelry, watches, furs and precious stones.",
            )
        ],
        synthetic_doc,
    )
    assert ok and not dropped


def test_wrong_page_is_corrected_and_flagged(synthetic_doc):
    pg = _page_of(synthetic_doc, "Earth movement")
    wrong = pg + 1 if synthetic_doc.page(pg + 1) else pg - 1
    ok, _ = verify_items(
        [
            item(
                page=wrong,
                quote="Earth movement, including earthquake, landslide, mudflow, sinkhole",
            )
        ],
        synthetic_doc,
    )
    assert ok and ok[0].page == pg and ok[0].page_corrected


def test_nonexistent_page_and_short_quote_are_dropped(synthetic_doc):
    ok, dropped = verify_items(
        [
            item(page=99, quote="Flood, surface water, waves, tidal water"),
            item(page=1, quote="Flood."),
        ],
        synthetic_doc,
    )
    assert not ok
    assert "does not exist" in dropped[0].reason and "too short" in dropped[1].reason


def test_dollar_sign_with_space_in_real_policy(allstate_doc):
    """Allstate prints amounts as '$ 1,000 — Theft of jewelry'; the model will write '$1,000'."""
    pg = _page_of(allstate_doc, "Theft of jewelry")
    ok, dropped = verify_items(
        [
            item(
                kind="limit",
                topic="high_value_items",
                page=pg,
                amount="$1,000",
                quote="$1,000 — Theft of jewelry, watches, precious and semi-precious stones",
            )
        ],
        allstate_doc,
    )
    assert ok, dropped


# --- attacks found in the independent review ---------------------------------------------


def test_dropping_not_is_rejected(synthetic_doc):
    """'We do not cover' → 'We do cover' scores ~97 fuzzy; it must never verify."""
    pg = _page_of(synthetic_doc, "Flood, surface water")
    ok, dropped = verify_items(
        [
            item(
                page=pg,
                quote="We do cover loss caused directly or indirectly by any of the following, regardless",
            )
        ],
        synthetic_doc,
    )
    assert not ok and "key word" in dropped[0].reason


def test_changed_number_inside_quote_is_rejected(synthetic_doc):
    pg = _page_of(synthetic_doc, "jewelry, watches")
    ok, _ = verify_items(
        [
            item(
                kind="limit",
                topic="high_value_items",
                page=pg,
                amount="$1,500",
                quote="$1,500 in total for loss by theft of jewelry, watches, furs and precious stones and $9,000 more.",
            )
        ],
        synthetic_doc,
    )
    assert not ok


def test_match_never_starts_inside_a_word(synthetic_doc):
    pg = _page_of(synthetic_doc, "unﬁt to live in")
    ok, _ = verify_items(
        [
            item(
                kind="coverage",
                topic="loss_of_use",
                page=pg,
                quote="fit to live in, we pay the necessary increase",
            )
        ],
        synthetic_doc,
    )
    assert not ok or ok[0].match_type != "exact"


def test_amount_in_words_must_be_in_the_clause(synthetic_doc):
    pg = _page_of(synthetic_doc, "jewelry, watches")
    ok, dropped = verify_items(
        [
            item(
                kind="limit",
                topic="high_value_items",
                page=pg,
                amount="five thousand dollars",
                quote="in total for loss by theft of jewelry, watches, furs and precious stones.",
            )
        ],
        synthetic_doc,
    )
    assert not ok and "no number" in dropped[0].reason


def test_stored_quote_is_the_policys_own_words(synthetic_doc):
    pg = _page_of(synthetic_doc, "Wear and tear")
    ok, _ = verify_items(
        [
            item(
                topic="wear_and_tear",
                page=pg,
                quote="Wear and tear, deterioration, mechanical breakdown, or any quality in property that causes it to damage itself.",
            )
        ],
        synthetic_doc,
    )
    assert ok and "damage or destroy itself" in ok[0].quote  # policy wording, not the model's


def test_cited_page_just_past_the_end_still_found(synthetic_doc):
    last = len(synthetic_doc.pages)
    ok, _ = verify_items(
        [
            item(
                kind="condition",
                topic="cancellation",
                page=last + 1,
                quote="We may cancel this policy for any reason by mailing you notice",
            )
        ],
        synthetic_doc,
    )
    assert ok and ok[0].page_corrected
