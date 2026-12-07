"""`ics_assets_search` asks ICS for 10 hits unless the caller sets `limit`."""

from __future__ import annotations

import json

import httpx
import pytest
import respx
from fastmcp.exceptions import ToolError

from ics_mcp.server import build_mcp
from ics_mcp.tools import discovery
from tests.conftest import ICS, call_tool, list_tools

EMPTY_PAGE = {"items": [], "total": 0, "offset": 0, "limit": 10, "has_more": False}


def _search_route(respx_mock):
    return respx_mock.get(f"{ICS}/api/assets/search-mcp").mock(
        return_value=httpx.Response(200, json=EMPTY_PAGE)
    )


@respx.mock(assert_all_called=False)
async def test_an_omitted_limit_asks_ics_for_ten_hits(real_client, respx_mock, make_mcp):
    route = _search_route(respx_mock)
    await call_tool(make_mcp(discovery), "ics_assets_search", {"q": "okr"})
    assert route.calls.last.request.url.params["limit"] == "10"


@pytest.mark.parametrize("limit", [1, 7, 20])
@respx.mock(assert_all_called=False)
async def test_an_explicit_limit_is_passed_through(real_client, respx_mock, make_mcp, limit):
    route = _search_route(respx_mock)
    await call_tool(make_mcp(discovery), "ics_assets_search", {"q": "okr", "limit": limit})
    assert route.calls.last.request.url.params["limit"] == str(limit)


@respx.mock(assert_all_called=False)
async def test_50_is_accepted_and_51_is_rejected(real_client, respx_mock, settings):
    route = _search_route(respx_mock)
    mcp = build_mcp(settings)

    await call_tool(mcp, "ics_assets_search", {"q": "okr", "limit": 50})
    assert route.calls.last.request.url.params["limit"] == "50"

    with pytest.raises(ToolError) as rejected:
        await call_tool(mcp, "ics_assets_search", {"q": "okr", "limit": 51})
    error = json.loads(str(rejected.value))
    assert (error["code"], error["field"]) == ("invalid_argument", "limit")
    assert route.call_count == 1, "the rejected call must not reach ICS"


async def test_the_description_and_the_schema_show_the_new_default(make_mcp):
    tools = {tool.name: tool for tool in await list_tools(make_mcp(discovery))}
    tool = tools["ics_assets_search"].to_mcp_tool()
    assert "(default 10, maximum 50)" in tool.description
    assert "default 20" not in tool.description
    limit = tool.inputSchema["properties"]["limit"]
    assert (limit["default"], limit["minimum"], limit["maximum"]) == (10, 1, 50)
