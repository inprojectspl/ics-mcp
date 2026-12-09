"""`ics_asset_set_semantic_index` takes one document out of the search by meaning and back
(ICS ADR-0036, section 5). Switching off deletes index data, so it goes through the confirm
flow; switching on does not ask."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx
from fastmcp.exceptions import ToolError

from ics_mcp.server import build_mcp
from ics_mcp.tools import search_index
from ics_mcp.tools import session as session_tool
from tests.conftest import ASSET_ID, ICS, call_tool, list_tools, mock_resolve

ROOT = Path(__file__).resolve().parent.parent
TOOL = "ics_asset_set_semantic_index"


def _flat(text: str) -> str:
    """The text with its line breaks and runs of spaces as single spaces."""
    return " ".join(text.split())


def _answer(state: str, *, noop: bool = False) -> httpx.Response:
    return httpx.Response(
        200, json={"id": ASSET_ID, "slug": "abc", "semantic_index": state, "noop": noop}
    )


def _route(respx_mock, response: httpx.Response):
    return respx_mock.put(f"{ICS}/api/assets/{ASSET_ID}/semantic-index").mock(return_value=response)


# --- the request and the answer --------------------------------------------------------


@pytest.mark.asyncio
@respx.mock(assert_all_called=False)
async def test_the_switch_is_sent_to_ics_and_its_answer_returned(real_client, respx_mock, make_mcp):
    mcp = make_mcp(search_index)
    lookup = mock_resolve(respx_mock)
    route = _route(respx_mock, _answer("enabled"))

    result = await call_tool(mcp, TOOL, {"slug_or_id": "abc", "enabled": True})

    assert json.loads(route.calls.last.request.content) == {"enabled": True}
    assert result == {"id": ASSET_ID, "slug": "abc", "semantic_index": "enabled", "noop": False}
    assert lookup.call_count == 1


@pytest.mark.asyncio
@respx.mock(assert_all_called=False)
async def test_a_document_is_taken_by_its_id_without_a_lookup(real_client, respx_mock, make_mcp):
    mcp = make_mcp(search_index)
    lookup = mock_resolve(respx_mock)
    route = _route(respx_mock, _answer("disabled"))

    result = await call_tool(mcp, TOOL, {"slug_or_id": ASSET_ID, "enabled": False, "confirm": True})

    assert json.loads(route.calls.last.request.content) == {"enabled": False}
    assert result["semantic_index"] == "disabled"
    assert lookup.call_count == 0


@pytest.mark.asyncio
@respx.mock(assert_all_called=False)
async def test_an_unchanged_state_comes_back_as_noop(real_client, respx_mock, make_mcp):
    mcp = make_mcp(search_index)
    mock_resolve(respx_mock)
    _route(respx_mock, _answer("enabled", noop=True))

    result = await call_tool(mcp, TOOL, {"slug_or_id": "abc", "enabled": True})

    assert result["noop"] is True
    assert result["semantic_index"] == "enabled"


# --- the confirm flow ------------------------------------------------------------------


@pytest.mark.asyncio
@respx.mock(assert_all_called=False)
async def test_switching_off_goes_through_the_confirm_flow(real_client, respx_mock, make_mcp):
    mcp = make_mcp(session_tool, search_index)
    mock_resolve(respx_mock)
    route = _route(respx_mock, _answer("disabled"))
    off = {"slug_or_id": "abc", "enabled": False}

    # The default mode asks; a client that cannot be asked gets a refusal, not the change.
    with pytest.raises(ToolError) as exc:
        await call_tool(mcp, TOOL, off)
    assert json.loads(str(exc.value))["code"] == "confirm_required"

    with pytest.raises(ToolError) as exc:
        await call_tool(mcp, TOOL, {**off, "confirm": False})
    assert json.loads(str(exc.value))["code"] == "confirm_required"

    await call_tool(mcp, "ics_session_set_mode", {"mode": "dry_run"})
    preview = await call_tool(mcp, TOOL, off)
    assert preview["action"] == "disable_semantic_index" and preview["target"] == "abc"
    assert route.call_count == 0

    done = await call_tool(mcp, TOOL, {**off, "confirm": True})
    assert done["semantic_index"] == "disabled" and route.call_count == 1

    await call_tool(mcp, "ics_session_set_mode", {"mode": "yolo"})
    await call_tool(mcp, TOOL, off)
    assert route.call_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["interactive", "dry_run", "yolo"])
@respx.mock(assert_all_called=False)
async def test_switching_on_does_not_ask(real_client, respx_mock, make_mcp, mode):
    mcp = make_mcp(session_tool, search_index)
    mock_resolve(respx_mock)
    route = _route(respx_mock, _answer("enabled"))
    await call_tool(mcp, "ics_session_set_mode", {"mode": mode})

    result = await call_tool(mcp, TOOL, {"slug_or_id": "abc", "enabled": True})

    assert result["semantic_index"] == "enabled" and route.call_count == 1


@pytest.mark.asyncio
@respx.mock(assert_all_called=False)
async def test_an_explicit_refusal_stops_switching_on_too(real_client, respx_mock, make_mcp):
    mcp = make_mcp(session_tool, search_index)
    mock_resolve(respx_mock)
    route = _route(respx_mock, _answer("enabled"))
    await call_tool(mcp, "ics_session_set_mode", {"mode": "yolo"})

    with pytest.raises(ToolError) as exc:
        await call_tool(mcp, TOOL, {"slug_or_id": "abc", "enabled": True, "confirm": False})

    assert json.loads(str(exc.value))["code"] == "confirm_required"
    assert route.call_count == 0


@pytest.mark.asyncio
async def test_the_catalogue_marks_the_tool_destructive_with_an_optional_confirm(settings):
    tool = next(t for t in await list_tools(build_mcp(settings)) if t.name == TOOL)

    assert tool.annotations.destructiveHint is True
    assert tool.annotations.idempotentHint is True
    assert set(tool.parameters["required"]) == {"slug_or_id", "enabled"}
    assert tool.parameters["properties"]["confirm"]["type"] == "boolean"


# --- a refusal from ICS ----------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [True, False])
@respx.mock(assert_all_called=False)
async def test_a_refusal_from_ics_reaches_the_agent_with_its_code(
    real_client, respx_mock, make_mcp, enabled
):
    """ICS tells a person who does not manage the document that it does not exist."""
    mcp = make_mcp(search_index)
    mock_resolve(respx_mock)
    route = _route(
        respx_mock,
        httpx.Response(404, json={"code": "asset_not_found", "detail": "asset not found"}),
    )

    with pytest.raises(ToolError) as exc:
        await call_tool(mcp, TOOL, {"slug_or_id": "abc", "enabled": enabled, "confirm": True})

    error = json.loads(str(exc.value))
    assert error["code"] == "asset_not_found"
    assert "you do not manage" in error["hint"]
    assert "Nothing was changed" in error["hint"]
    # One request, no retry and no second attempt by another route.
    assert route.call_count == 1


@pytest.mark.asyncio
@respx.mock(assert_all_called=False)
async def test_an_ics_without_the_switch_is_told_apart_from_a_refusal(
    real_client, respx_mock, make_mcp
):
    """A 404 without an ICS code comes from the router of an ICS that predates the switch."""
    mcp = make_mcp(search_index)
    mock_resolve(respx_mock)
    _route(respx_mock, httpx.Response(404, json={"detail": "Not Found"}))

    with pytest.raises(ToolError) as exc:
        await call_tool(mcp, TOOL, {"slug_or_id": "abc", "enabled": True})

    error = json.loads(str(exc.value))
    assert error["code"] == "not_found"
    assert "does not have the switch" in error["hint"]


# --- the descriptions ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_tool_says_what_switching_off_does_and_who_may(settings):
    tool = next(t for t in await list_tools(build_mcp(settings)) if t.name == TOOL)
    description = _flat(tool.description)

    assert "sends no more of its text to the embedding provider" in description
    assert "still finds it by words" in description
    assert "An owner of the document, an owner of its project or an administrator" in description
    assert "switching on does not ask" in description


@pytest.mark.asyncio
async def test_the_help_describes_the_tool(settings):
    mcp = build_mcp(settings)

    tools = _flat((await call_tool(mcp, "ics_help", {"topic": "tools"}))["content_markdown"])
    assert "`ics_asset_set_semantic_index(slug_or_id, enabled)`" in tools
    assert "does not make `semantic` `partial`" in tools

    selection = _flat(
        (await call_tool(mcp, "ics_help", {"topic": "tool-selection"}))["content_markdown"]
    )
    assert "`ics_asset_set_semantic_index(slug, enabled=false)`" in selection

    confirm = _flat((await call_tool(mcp, "ics_help", {"topic": "confirm"}))["content_markdown"])
    assert "`ics_asset_set_semantic_index(enabled=false)`" in confirm


def test_the_readme_names_the_tool():
    readme = _flat((ROOT / "README.md").read_text(encoding="utf-8"))
    assert "`ics_asset_set_semantic_index(slug_or_id, enabled, confirm?)`" in readme


def test_the_changelog_names_the_tool():
    """The entry is under [Unreleased] until a release moves it under its version."""
    changelog = _flat((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))

    assert "New tool `ics_asset_set_semantic_index`" in changelog
    assert "takes one document out of the search by meaning, or back" in changelog
