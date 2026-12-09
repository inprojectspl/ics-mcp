"""`ics_assets_search(mode="hybrid")`: the word search fused with a search by meaning
(ICS ADR-0036). A hybrid hit may carry `passages`, the page carries `semantic`, and
neither may break the response limit, the continuation or a server that predates the
mode."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx
from fastmcp.exceptions import ToolError

from ics_mcp._payload import payload_chars
from ics_mcp.config import get_settings
from ics_mcp.server import build_mcp
from ics_mcp.tools import discovery
from tests.conftest import ICS, call_tool, list_tools

EMPTY_PAGE = {"items": [], "total": 0, "offset": 0, "limit": 10, "has_more": False}


def _passage(text, *, path=None, lines=None, page=None, anchor=None, fmt=None, version=3):
    """A passage as ICS sends it: the locator always names its five fields."""
    locator = {"path": path, "lines": lines, "page": page, "anchor": anchor, "format": fmt}
    return {"text": text, "locator": locator, "version": version}


def _hit(slug, kind="md_collection", *, snippets=(), passages=()):
    return {
        "id": f"00000000-0000-4000-8000-{abs(hash(slug)) % 10**12:012d}",
        "slug": slug,
        "title": f"Title of {slug}",
        "kind": kind,
        "score": 0.03,
        "summary": "A short summary.",
        "doc_type": None,
        "freshness": "current",
        "latest": None,
        "estimated_tokens": 120,
        "archived": False,
        "snippets": [{"text": text, "path": None, "line": 7, "page": None} for text in snippets],
        "passages": list(passages),
    }


def _page(items, *, semantic="ready", has_more=False, offset=0):
    return {
        "items": items,
        "total": len(items),
        "offset": offset,
        "limit": 10,
        "has_more": has_more,
        "semantic": semantic,
    }


def _route(respx_mock, body):
    return respx_mock.get(f"{ICS}/api/assets/search-mcp").mock(
        return_value=httpx.Response(200, json=body)
    )


# --- the request -----------------------------------------------------------------------


@pytest.mark.parametrize("args", [{"mode": "keyword"}, {"mode": "keyword", "match": "any"}])
@respx.mock(assert_all_called=False)
async def test_the_word_search_does_not_send_a_mode(real_client, respx_mock, make_mcp, args):
    """A server that predates the mode sees the request it has always seen."""
    route = _route(respx_mock, EMPTY_PAGE)

    await call_tool(make_mcp(discovery), "ics_assets_search", {"q": "okr", **args})

    assert "mode" not in route.calls.last.request.url.params


@respx.mock(assert_all_called=False)
async def test_hybrid_mode_is_passed_to_ics(real_client, respx_mock, make_mcp):
    route = _route(respx_mock, _page([]))

    await call_tool(make_mcp(discovery), "ics_assets_search", {"q": "okr", "mode": "hybrid"})

    assert route.calls.last.request.url.params["mode"] == "hybrid"


@respx.mock(assert_all_called=False)
async def test_an_unknown_mode_is_refused_before_ics(real_client, respx_mock, settings):
    route = _route(respx_mock, EMPTY_PAGE)

    with pytest.raises(ToolError) as refused:
        await call_tool(build_mcp(settings), "ics_assets_search", {"q": "okr", "mode": "vector"})

    error = json.loads(str(refused.value))
    assert (error["code"], error["field"]) == ("invalid_argument", "mode")
    assert route.call_count == 0


# --- the page --------------------------------------------------------------------------


@respx.mock(assert_all_called=False)
async def test_compact_hits_carry_their_passages_and_the_page_its_semantic_state(
    real_client, respx_mock, make_mcp
):
    items = [
        _hit(
            "both",
            snippets=["found by the words"],
            passages=[
                _passage(
                    "Goals of the quarter.", path="notes/okr.md", lines="12-30", anchor="goals"
                )
            ],
        ),
        _hit(
            "page",
            "html_bundle",
            passages=[
                _passage(
                    "A page.\n\nIts   text.",
                    path="pages/a.html",
                    lines="40-58",
                    fmt="markdown",
                    version=2,
                )
            ],
        ),
        _hit("note", "md_single", passages=[_passage("A note.", path="index.md", lines="1-9")]),
        _hit("scan", "pdf_doc", passages=[_passage("A scanned page.", page=4)]),
    ]
    _route(respx_mock, _page(items, semantic="partial"))

    page = await call_tool(
        make_mcp(discovery), "ics_assets_search", {"q": "quarterly goals", "mode": "hybrid"}
    )

    both, html, note, scan = page["items"]
    assert page["semantic"] == "partial"
    assert page["total"] == 4
    assert "next_offset" not in page
    assert both["snippets"] == [{"text": "found by the words", "line": 7}]
    # The names are those of `ics_asset_read`, so a passage can be read as it stands.
    assert both["passages"] == [
        {
            "text": "Goals of the quarter.",
            "path": "notes/okr.md",
            "lines": "12-30",
            "anchor": "goals",
            "version": 3,
        }
    ]
    # A hit found by meaning alone has no snippet; a converted page says how to read it.
    assert "snippets" not in html
    assert html["passages"] == [
        {
            "text": "A page. Its text.",
            "path": "pages/a.html",
            "lines": "40-58",
            "format": "markdown",
            "version": 2,
        }
    ]
    # A single note has no file to name, a document has a page.
    assert note["passages"] == [{"text": "A note.", "lines": "1-9", "version": 3}]
    assert scan["passages"] == [{"text": "A scanned page.", "page": 4, "version": 3}]
    assert all("id" not in hit and "score" not in hit for hit in page["items"])


@respx.mock(assert_all_called=False)
async def test_full_detail_keeps_the_ics_hit_and_the_semantic_state(
    real_client, respx_mock, make_mcp
):
    hit = _hit("both", passages=[_passage("Goals.", path="a.md", lines="1-2")])
    _route(respx_mock, _page([hit], semantic="ready"))

    page = await call_tool(
        make_mcp(discovery),
        "ics_assets_search",
        {"q": "goals", "mode": "hybrid", "detail": "full"},
    )

    assert page["semantic"] == "ready"
    assert page["items"][0]["passages"][0]["locator"]["lines"] == "1-2"
    assert page["items"][0]["score"] == 0.03


@pytest.mark.parametrize("state", ["ready", "partial", "off", "error"])
@respx.mock(assert_all_called=False)
async def test_every_semantic_state_reaches_the_agent(real_client, respx_mock, make_mcp, state):
    _route(respx_mock, _page([_hit("a", snippets=["words"])], semantic=state))

    page = await call_tool(
        make_mcp(discovery), "ics_assets_search", {"q": "words", "mode": "hybrid"}
    )

    assert page["semantic"] == state
    assert page["items"][0]["snippets"]


# --- the response limit and the continuation -------------------------------------------


@pytest.mark.parametrize("detail", ["compact", "full"])
@respx.mock(assert_all_called=False)
async def test_pages_with_passages_fit_the_limit_and_every_hit_stays_reachable(
    real_client, respx_mock, make_mcp, detail
):
    """A passage is up to 600 characters: ten of them do not fit the response
    limit, so the page is cut after whole hits and `next_offset` goes on."""
    text = ("quarterly goals " * 40)[:599].strip() + "…"
    items = [
        _hit(
            f"doc-{i}",
            snippets=["a snippet " * 8],
            passages=[_passage(text, path=f"notes/{i}.md", lines="3-40", anchor="goals")],
        )
        for i in range(12)
    ]

    def respond(request):
        params = request.url.params
        offset, limit = int(params["offset"]), int(params["limit"])
        assert params["mode"] == "hybrid"
        return httpx.Response(
            200,
            json={
                **_page(items[offset : offset + limit], has_more=offset + limit < len(items)),
                "total": len(items),
                "offset": offset,
                "limit": limit,
            },
        )

    respx_mock.get(f"{ICS}/api/assets/search-mcp").mock(side_effect=respond)
    mcp = make_mcp(discovery)
    offset, found, cut = 0, [], 0
    while True:
        page = await call_tool(
            mcp,
            "ics_assets_search",
            {
                "q": "quarterly goals",
                "mode": "hybrid",
                "limit": 12,
                "offset": offset,
                "detail": detail,
            },
        )
        assert page["items"] and page["semantic"] == "ready" and page["total"] == 12
        assert payload_chars(page) <= get_settings().mcp_response_max_chars
        # Whole hits only: a hit that is kept keeps its passage, whole.
        for hit in page["items"]:
            passage = hit["passages"][0]
            assert passage["text"] == text
        cut += bool(page.get("truncated"))
        found.extend(hit["slug"] for hit in page["items"])
        if "next_offset" not in page:
            break
        assert page["next_offset"] == offset + len(page["items"]) > offset
        offset = page["next_offset"]

    assert cut, "the pages were not cut: this test no longer exercises the limit"
    assert found == [f"doc-{i}" for i in range(12)]


# --- a server that predates the mode ---------------------------------------------------


@respx.mock(assert_all_called=False)
async def test_an_ics_without_the_mode_answers_with_the_word_search(
    real_client, respx_mock, make_mcp
):
    """Such a server ignores `mode`: the page has no `semantic` and no passages,
    and the agent is told the semantic channel did not run."""
    old = {
        "items": [_hit("old", snippets=["the words"])],
        "total": 1,
        "offset": 0,
        "limit": 10,
        "has_more": False,
    }
    for hit in old["items"]:
        del hit["passages"]
    _route(respx_mock, old)
    mcp = make_mcp(discovery)

    hybrid = await call_tool(mcp, "ics_assets_search", {"q": "words", "mode": "hybrid"})
    plain = await call_tool(mcp, "ics_assets_search", {"q": "words", "mode": "keyword"})

    assert hybrid["semantic"] == "off"
    assert hybrid["items"][0]["slug"] == "old"
    assert "passages" not in hybrid["items"][0]
    # In keyword mode nothing of the new fields shows.
    assert "semantic" not in plain
    assert plain["items"] == hybrid["items"]


# --- what the agent is told ------------------------------------------------------------


async def test_the_tool_and_the_help_describe_the_mode(settings):
    mcp = build_mcp(settings)
    tool = {t.name: t for t in await list_tools(mcp)}["ics_assets_search"].to_mcp_tool()

    assert tool.inputSchema["properties"]["mode"]["enum"] == ["keyword", "hybrid"]
    for word in ("mode='hybrid'", "passages", "semantic", "ready", "partial", "off", "error"):
        assert word in (tool.description or ""), word

    help_text = (await call_tool(mcp, "ics_help", {"topic": "tools"}))["content_markdown"]
    for word in ('mode="hybrid"', "passages", "semantic", "ready", "partial", "off", "error"):
        assert word in help_text, word
    selection = (await call_tool(mcp, "ics_help", {"topic": "tool-selection"}))["content_markdown"]
    assert 'mode="hybrid"' in selection


def test_the_changelog_names_the_mode():
    """The entry is under [Unreleased] until a release moves it under its version."""
    changelog = (Path(__file__).resolve().parent.parent / "CHANGELOG.md").read_text(
        encoding="utf-8"
    )

    assert "`ics_assets_search` takes `mode`" in changelog


# ICS answers `match` in a hybrid search as `all` (ADR-0036): its word search needs every word.
MATCH_RULE = "always requires every word, so `match` has no effect"


def _flat(text: str) -> str:
    """The text with its line breaks and runs of spaces as single spaces."""
    return " ".join(text.split())


async def test_the_tool_and_the_help_say_that_match_belongs_to_the_word_search(settings):
    mcp = build_mcp(settings)
    tool = {t.name: t for t in await list_tools(mcp)}["ics_assets_search"].to_mcp_tool()
    description = _flat(tool.description or "")

    assert "for broader discovery (`keyword` mode only" in description
    assert MATCH_RULE in description
    for topic in ("tools", "tool-selection"):
        help_text = (await call_tool(mcp, "ics_help", {"topic": topic}))["content_markdown"]
        assert MATCH_RULE in _flat(help_text), topic


def test_the_changelog_says_that_match_belongs_to_the_word_search():
    changelog = (Path(__file__).resolve().parent.parent / "CHANGELOG.md").read_text(
        encoding="utf-8"
    )

    assert MATCH_RULE in _flat(changelog)
