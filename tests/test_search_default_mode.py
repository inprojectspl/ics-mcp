"""`ics_assets_search` without `mode` runs the hybrid search (the word search fused with a
search by meaning). The word search stays behind `mode="keyword"`, and behind `match="any"`
sent without a mode, because only the word search answers `match="any"`."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import respx

from ics_mcp.server import build_mcp
from ics_mcp.tools import discovery
from tests.conftest import ICS, call_tool, list_tools
from tests.test_search_hybrid_mode import EMPTY_PAGE, _hit, _page, _passage, _route

ROOT = Path(__file__).resolve().parent.parent


def _flat(text: str) -> str:
    """The text with its line breaks and runs of spaces as single spaces."""
    return " ".join(text.split())


# --- the request -----------------------------------------------------------------------


@pytest.mark.parametrize("args", [{}, {"match": "all"}, {"limit": 5, "offset": 10}])
@respx.mock(assert_all_called=False)
async def test_a_search_without_a_mode_asks_ics_for_the_hybrid_search(
    real_client, respx_mock, make_mcp, args
):
    route = _route(respx_mock, _page([]))

    await call_tool(make_mcp(discovery), "ics_assets_search", {"q": "okr", **args})

    assert route.calls.last.request.url.params["mode"] == "hybrid"


@respx.mock(assert_all_called=False)
async def test_keyword_mode_sends_the_request_it_always_sent(real_client, respx_mock, make_mcp):
    route = _route(respx_mock, EMPTY_PAGE)

    page = await call_tool(
        make_mcp(discovery), "ics_assets_search", {"q": "okr", "mode": "keyword"}
    )

    params = route.calls.last.request.url.params
    assert "mode" not in params
    assert (params["q"], params["match"], params["limit"], params["offset"]) == (
        "okr",
        "all",
        "10",
        "0",
    )
    assert "semantic" not in page


@respx.mock(assert_all_called=False)
async def test_match_any_without_a_mode_runs_the_word_search(real_client, respx_mock, make_mcp):
    """ICS answers `match="any"` of a hybrid search as `all`, so the caller who asks for any
    of the words and names no mode gets the search that honours it."""
    route = _route(respx_mock, EMPTY_PAGE)

    page = await call_tool(
        make_mcp(discovery), "ics_assets_search", {"q": "okr kpi", "match": "any"}
    )

    params = route.calls.last.request.url.params
    assert "mode" not in params
    assert params["match"] == "any"
    assert "semantic" not in page


@respx.mock(assert_all_called=False)
async def test_an_explicit_hybrid_mode_with_match_any_is_passed_on_unchanged(
    real_client, respx_mock, make_mcp
):
    route = _route(respx_mock, _page([]))

    await call_tool(
        make_mcp(discovery), "ics_assets_search", {"q": "okr kpi", "mode": "hybrid", "match": "any"}
    )

    params = route.calls.last.request.url.params
    assert (params["mode"], params["match"]) == ("hybrid", "any")


# --- the answer ------------------------------------------------------------------------


@respx.mock(assert_all_called=False)
async def test_the_default_answer_is_a_hybrid_page(real_client, respx_mock, make_mcp):
    passage = _passage("An excerpt about quarterly goals.", lines="3-9")
    _route(respx_mock, _page([_hit("goals", passages=[passage])]))

    page = await call_tool(make_mcp(discovery), "ics_assets_search", {"q": "quarterly goals"})

    assert page["semantic"] == "ready"
    assert page["items"][0]["slug"] == "goals"
    assert page["items"][0]["passages"][0]["lines"] == "3-9"


@respx.mock(assert_all_called=False)
async def test_an_ics_without_the_mode_answers_the_default_with_the_word_search(
    real_client, respx_mock, make_mcp
):
    """Such a server ignores `mode`: the hits are those of the word search and the page says
    that the search by meaning did not run."""
    old = {
        "items": [_hit("old", snippets=["the words"])],
        "total": 1,
        "offset": 0,
        "limit": 10,
        "has_more": False,
    }
    for hit in old["items"]:
        del hit["passages"]
    respx_mock.get(f"{ICS}/api/assets/search-mcp").mock(return_value=httpx.Response(200, json=old))
    mcp = make_mcp(discovery)

    default = await call_tool(mcp, "ics_assets_search", {"q": "words"})
    keyword = await call_tool(mcp, "ics_assets_search", {"q": "words", "mode": "keyword"})

    assert default["semantic"] == "off"
    assert default["items"] == keyword["items"]
    assert "passages" not in default["items"][0]


# --- what the agent is told ------------------------------------------------------------

#: When the word search alone is the right tool: both cases are named wherever the mode is.
KEYWORD_CASES = ("every document that has a word", "one-word query about a subject")


async def test_the_tool_says_that_hybrid_is_the_default_and_when_to_use_keyword(settings):
    mcp = build_mcp(settings)
    tool = {t.name: t for t in await list_tools(mcp)}["ics_assets_search"].to_mcp_tool()
    description = _flat(tool.description or "")

    assert "The default is a hybrid search (`mode='hybrid'`)" in description
    assert "`mode='keyword'` is the word search alone" in description
    for case in KEYWORD_CASES:
        assert case in description, case
    assert "sent without `mode`, it selects the word search" in description
    assert tool.inputSchema["properties"]["mode"]["enum"] == ["keyword", "hybrid"]
    assert "mode" not in tool.inputSchema.get("required", [])


async def test_the_help_says_that_hybrid_is_the_default_and_when_to_use_keyword(settings):
    mcp = build_mcp(settings)

    tools = _flat((await call_tool(mcp, "ics_help", {"topic": "tools"}))["content_markdown"])
    assert '`mode="hybrid"`, the default' in tools
    for case in KEYWORD_CASES:
        assert case in tools, case
    assert 'A call with `match="any"` and no `mode` runs keyword' in tools

    selection = _flat(
        (await call_tool(mcp, "ics_help", {"topic": "tool-selection"}))["content_markdown"]
    )
    assert 'hybrid by default (`mode="hybrid"`)' in selection
    assert '`ics_assets_search(q="OKR", mode="keyword")`' in selection
    assert "one-word query about a subject" in selection

    overview = _flat((await call_tool(mcp, "ics_help", {"topic": "overview"}))["content_markdown"])
    assert "hybrid by default" in overview


async def test_a_search_before_a_change_to_many_documents_is_a_word_search(settings):
    """A hit found by meaning need not contain the word, so the batch example that deletes
    what it found names the word search."""
    workflows = (await call_tool(build_mcp(settings), "ics_help", {"topic": "workflows"}))[
        "content_markdown"
    ]

    assert 'ics_assets_search(q="legacy", mode="keyword")' in workflows
    assert 'ics_assets_search(q="legacy")' not in workflows


def test_the_readme_says_that_hybrid_is_the_default():
    readme = _flat((ROOT / "README.md").read_text(encoding="utf-8"))
    assert "hybrid by default (words and meaning together)" in readme


def test_the_changelog_names_the_new_default():
    """The entry is under [Unreleased] until a release moves it under its version."""
    changelog = _flat((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))

    assert "`ics_assets_search` runs the hybrid search when `mode` is not given" in changelog
    assert '`match="any"` and no `mode` still runs the word search' in changelog
