"""`found_by` and `distance` of `ics_assets_search(mode="hybrid")`: which search returned a
hit and how far its passage is from the question (ICS ADR-0036). The search by meaning
returns the nearest documents even when none is near, so these two fields are how an agent
tells a weak answer from a strong one; an ICS that predates them must still be read."""

from __future__ import annotations

from pathlib import Path

import respx

from ics_mcp.server import build_mcp
from ics_mcp.tools import discovery
from tests.conftest import call_tool, list_tools
from tests.test_search_hybrid_mode import _hit, _page, _passage, _route


def _found(slug, found_by, *, distance=None, snippets=()):
    """A hit as an ICS with the two fields sends it."""
    passages = (
        [] if distance is None else [{**_passage("An excerpt.", lines="3-9"), "distance": distance}]
    )
    return {**_hit(slug, snippets=snippets, passages=passages), "found_by": found_by}


ITEMS = [
    _found("confirmed", "both", distance=0.212, snippets=["found by the words"]),
    _found("nearest", "meaning", distance=0.438),
    _found("named", "words", snippets=["found by the words"]),
]


@respx.mock(assert_all_called=False)
async def test_compact_hits_say_which_search_found_them_and_how_far_the_passage_is(
    real_client, respx_mock, make_mcp
):
    _route(respx_mock, _page(ITEMS))

    page = await call_tool(
        make_mcp(discovery), "ics_assets_search", {"q": "quarterly goals", "mode": "hybrid"}
    )

    confirmed, nearest, named = page["items"]
    assert [hit["found_by"] for hit in page["items"]] == ["both", "meaning", "words"]
    assert confirmed["passages"][0]["distance"] == 0.212
    assert nearest["passages"][0]["distance"] == 0.438
    assert "passages" not in named


@respx.mock(assert_all_called=False)
async def test_full_detail_keeps_both_fields(real_client, respx_mock, make_mcp):
    _route(respx_mock, _page(ITEMS))

    page = await call_tool(
        make_mcp(discovery),
        "ics_assets_search",
        {"q": "quarterly goals", "mode": "hybrid", "detail": "full"},
    )

    assert page["items"] == ITEMS


@respx.mock(assert_all_called=False)
async def test_an_ics_without_the_fields_is_read_as_before(real_client, respx_mock, make_mcp):
    older = [_hit("older", passages=[_passage("An excerpt.", lines="3-9")])]
    _route(respx_mock, _page(older))

    page = await call_tool(
        make_mcp(discovery), "ics_assets_search", {"q": "quarterly goals", "mode": "hybrid"}
    )

    [hit] = page["items"]
    assert "found_by" not in hit
    assert hit["passages"] == [{"text": "An excerpt.", "lines": "3-9", "version": 3}]


async def test_the_tool_and_the_help_describe_both_fields(settings):
    mcp = build_mcp(settings)
    tool = {t.name: t for t in await list_tools(mcp)}["ics_assets_search"].to_mcp_tool()
    help_text = (await call_tool(mcp, "ics_help", {"topic": "tools"}))["content_markdown"]

    for text in (tool.description or "", help_text):
        for word in ("`found_by`", "`words`", "`meaning`", "`both`", "`distance`"):
            assert word in text, word


def test_the_changelog_names_both_fields():
    """The entry is under [Unreleased] until a release moves it under its version."""
    changelog = (Path(__file__).resolve().parent.parent / "CHANGELOG.md").read_text(
        encoding="utf-8"
    )

    assert "A hit has `found_by`" in changelog and "A passage has `distance`" in changelog
