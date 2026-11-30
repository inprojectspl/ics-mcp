"""`ics_microapp_from_page`: a finished page planned as a micro-application
without data (ICS ADR-0035)."""

from __future__ import annotations

import base64
import json

import httpx
import pytest
import respx
from fastmcp.exceptions import ToolError

from ics_mcp.config import get_settings
from ics_mcp.tools import micro_app_pages
from tests.conftest import ICS, call_tool

PLANS = f"{ICS}/api/micro-applications/plans"
PAGE = """<!doctype html><html><head>
<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js"></script>
<script src="https://evil.example/lib.js"></script>
</head><body><script>fetch("https://api.example.org/x"); draw();</script></body></html>"""


def _plan_route(respx_mock):
    return respx_mock.post(PLANS).mock(
        return_value=httpx.Response(
            201, json={"plan_id": "plan_1", "release_digest": "sha256:d", "expected_generation": 0}
        )
    )


@pytest.mark.asyncio
@respx.mock(assert_all_called=True)
async def test_a_folder_is_planned_as_it_is_with_a_default_role(
    real_client, respx_mock, make_mcp, tmp_path
):
    (tmp_path / "index.html").write_text(PAGE)
    (tmp_path / "topo").mkdir()
    (tmp_path / "topo" / "a.webp").write_bytes(b"RIFF\x00")
    (tmp_path / ".DS_Store").write_bytes(b"x")
    route = _plan_route(respx_mock)
    out = await call_tool(
        make_mcp(micro_app_pages),
        "ics_microapp_from_page",
        {"page_path": str(tmp_path), "title": "Report", "document_markdown": "# Report\n"},
    )
    sent = {f["path"]: f for f in json.loads(route.calls[0].request.content)["files"]}
    assert sorted(sent) == [
        "microapp.json",
        "public/ics-document.md",
        "public/index.html",
        "public/topo/a.webp",
    ]
    assert base64.b64decode(sent["public/index.html"]["content_base64"]).decode() == PAGE
    m = json.loads(sent["microapp.json"]["content_text"])
    assert m["database"] == {"collections": {}} and m["endpoints"] == []
    assert m["defaultRoles"] == ["reader"] and m["roles"]["reader"]["permissions"] == ["page.view"]
    assert m["document"] == {"file": "public/ics-document.md"}
    assert sent["public/ics-document.md"]["content_text"] == "# Report\n"
    assert any("evil.example" in w for w in out["warnings"])
    assert any("api.example.org" in w for w in out["warnings"])
    assert not any("cdnjs" in w for w in out["warnings"])


@pytest.mark.asyncio
@respx.mock(assert_all_called=True)
async def test_one_html_file_becomes_the_entry(real_client, respx_mock, make_mcp, tmp_path):
    page = tmp_path / "artifact.html"
    page.write_text("<p>hi</p>")
    route = _plan_route(respx_mock)
    out = await call_tool(
        make_mcp(micro_app_pages),
        "ics_microapp_from_page",
        {"page_path": str(page), "title": "Hi", "connect": ["tiles.example.org"]},
    )
    sent = {f["path"]: f for f in json.loads(route.calls[0].request.content)["files"]}
    assert "public/index.html" in sent
    m = json.loads(sent["microapp.json"]["content_text"])
    assert m["frontend"]["connect"] == ["tiles.example.org"]
    assert any("document_markdown" in w for w in out["warnings"])


@pytest.mark.asyncio
async def test_a_folder_without_an_entry_or_over_http_is_refused(
    real_client, make_mcp, tmp_path, monkeypatch
):
    (tmp_path / "other.html").write_text("x")
    with pytest.raises(ToolError) as exc:
        await call_tool(
            make_mcp(micro_app_pages),
            "ics_microapp_from_page",
            {"page_path": str(tmp_path), "title": "X"},
        )
    assert "index.html" in str(exc.value)
    monkeypatch.setattr(get_settings(), "mcp_transport", "http")
    with pytest.raises(ToolError) as exc:
        await call_tool(
            make_mcp(micro_app_pages),
            "ics_microapp_from_page",
            {"page_path": str(tmp_path), "title": "X"},
        )
    assert "only available over stdio" in str(exc.value)
