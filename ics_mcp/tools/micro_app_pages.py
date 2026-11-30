"""A page with fixed content published as a micro-application (ICS ADR-0035).

An agent often has a finished page: one HTML file with inline scripts and a
library from a CDN, maybe a folder of images (a Claude artifact, a report
with a map). This tool packages it as it is: the files under `public/`, a
manifest without collections, a document view from Markdown and one role
everyone who can open the app holds. The plan and apply steps stay ICS's.
"""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlparse

from fastmcp import FastMCP
from pydantic import Field

from ics_mcp._helpers import map_ics_errors
from ics_mcp._runtime import runtime
from ics_mcp._uploads import too_large
from ics_mcp.config import get_settings
from ics_mcp.errors import ICSError, raise_tool_error
from ics_mcp.tools._annotations import MUTATING
from ics_mcp.tools.micro_applications import (
    MAX_PACKAGE_FILES,
    MAX_PUBLIC_BYTES,
    _asset_id,
    _uuid_or_error,
)

# Mirrors the broker's default trusted CDN hosts: scripts elsewhere are blocked.
TRUSTED_CDN_HOSTS = frozenset(
    {
        "cdn.jsdelivr.net",
        "cdnjs.cloudflare.com",
        "unpkg.com",
        "esm.sh",
        "cdn.skypack.dev",
        "fonts.googleapis.com",
        "fonts.gstatic.com",
        "ajax.googleapis.com",
        "cdn.tailwindcss.com",
        "d3js.org",
        "cdn.plot.ly",
    }
)
_SCRIPT_SRC = re.compile(r"<script\b[^>]*?\ssrc\s*=\s*[\"']?([^\"'\s>]+)", re.I)
_FETCH = re.compile(r"\bfetch\s*\(\s*[\"'`](https?://[^\"'`]+)", re.I)
_ROLE = "reader"
_PERMISSION = "page.view"


def page_warnings(html: str) -> list[str]:
    """What the page CSP will block: scripts off the trusted CDNs and
    requests to hosts the manifest does not declare."""
    out: list[str] = []
    for src in _SCRIPT_SRC.findall(html):
        host = urlparse(src).hostname
        if host and host.lower() not in TRUSTED_CDN_HOSTS:
            out.append(
                f"script {src} is not on a trusted CDN and will not load; copy it into the page folder"
            )
    for url in _FETCH.findall(html):
        host = urlparse(url).hostname
        if host:
            out.append(f"fetch to {host} needs the host in `connect`")
    return out


def _page_files(page: Path) -> tuple[list[tuple[str, bytes]], str]:
    """(path under public/, bytes) and the entry's HTML text."""
    if page.is_file():
        if page.suffix.lower() not in (".html", ".htm"):
            raise_tool_error(
                ICSError(
                    "invalid_argument",
                    "page_path must be an .html file or a folder",
                    field="page_path",
                )
            )
        files = [("index.html", page.read_bytes())]
    elif page.is_dir():
        files = [
            (p.relative_to(page).as_posix(), p.read_bytes())
            for p in sorted(page.rglob("*"))
            if p.is_file()
            and not p.is_symlink()
            and not any(part.startswith(".") for part in p.relative_to(page).parts)
        ]
    else:
        raise_tool_error(
            ICSError("invalid_argument", "page_path does not exist", field="page_path")
        )
    entry = next((b for p, b in files if p == "index.html"), None)
    if entry is None:
        raise_tool_error(
            ICSError("invalid_argument", "the page folder needs an index.html", field="page_path")
        )
    if len(files) + 2 > MAX_PACKAGE_FILES:
        raise_tool_error(
            ICSError(
                "package_too_many_files",
                f"at most {MAX_PACKAGE_FILES - 2} page files",
                field="page_path",
            )
        )
    if sum(len(b) for _, b in files) > MAX_PUBLIC_BYTES:
        too_large("The page")
    return files, entry.decode("utf-8", errors="replace")


def page_package(
    files: list[tuple[str, bytes]],
    *,
    title: str,
    description: str | None,
    document_markdown: str | None,
    connect: list[str] | None,
) -> list[dict[str, Any]]:
    """The complete package of a page: its files under public/ and a manifest
    without collections whose one role everyone who opens the app holds."""
    doc = document_markdown or f"# {title}\n\n{description or ''}\n".rstrip() + "\n"
    manifest: dict[str, Any] = {
        "apiVersion": "ics.microapp/v1alpha1",
        "kind": "micro_application",
        "metadata": {"title": title, **({"description": description} if description else {})},
        "frontend": {"entry": "public/index.html", **({"connect": connect} if connect else {})},
        "runtime": {"profile": "js-capabilities-v1", "sdkVersion": "1.0", "idleSeconds": 600},
        "database": {"collections": {}},
        "capabilities": {},
        "endpoints": [],
        "document": {"file": "public/ics-document.md"},
        "permissions": {_PERMISSION: {"label": "View the page"}},
        "roles": {_ROLE: {"label": "Reader", "permissions": [_PERMISSION]}},
        "defaultRoles": [_ROLE],
        "compatibility": {"schemaMin": 1, "schemaMax": 1},
        "limitsRequested": {"wallMs": 5000, "maxDbCalls": 20, "maxResponseBytes": 262144},
    }
    out = [
        {
            "path": "microapp.json",
            "content_text": json.dumps(manifest, ensure_ascii=False, indent=2),
        },
        {"path": "public/ics-document.md", "content_text": doc},
    ]
    out += [
        {"path": f"public/{p}", "content_base64": base64.b64encode(b).decode()} for p, b in files
    ]
    return out


def register(mcp: FastMCP) -> None:
    @mcp.tool(
        name="ics_microapp_from_page",
        title="Publish a page as a micro-application",
        description=(
            "Plans a finished page as a micro-application without writing a manifest: a "
            "local `.html` file, or a folder with `index.html` and its images, fonts and "
            "scripts (stdio). Inline `<script>` and libraries from trusted CDNs (cdnjs, "
            "jsDelivr, unpkg, ...) run as they are; up to 500 files and 64 MiB. The app gets "
            "no collections, a document view from `document_markdown` (the page's content "
            "as Markdown, so agents can read it; give it) and one role, `reader`, that "
            "everyone who can open the app holds. `connect` lists hosts the page fetches "
            "from. `warnings` names scripts and requests the page CSP will block. Then "
            "ics_microapp_apply with the returned plan; `asset_id` plans the next release of "
            "an app made this way. For an app that keeps data use ics_microapp_plan."
        ),
        annotations=MUTATING,
    )
    @map_ics_errors
    async def ics_microapp_from_page(
        page_path: str,
        title: Annotated[str, Field(min_length=1, max_length=500)],
        description: Annotated[str | None, Field(max_length=5000)] = None,
        document_markdown: Annotated[str | None, Field(max_length=200_000)] = None,
        connect: Annotated[list[str] | None, Field(max_length=20)] = None,
        asset_id: str | None = None,
        project_id: str | None = None,
        change_note: Annotated[str | None, Field(max_length=500)] = None,
    ) -> dict[str, Any]:
        if get_settings().mcp_transport == "http":
            raise_tool_error(
                ICSError(
                    "invalid_argument", "page_path is only available over stdio.", field="page_path"
                )
            )
        files, html = _page_files(Path(page_path).expanduser())
        body: dict[str, Any] = {
            "files": page_package(
                files,
                title=title,
                description=description,
                document_markdown=document_markdown,
                connect=connect,
            )
        }
        if asset_id:
            body["asset_id"] = await _asset_id(asset_id)
        if project_id:
            body["project_id"] = _uuid_or_error(project_id, "project_id")
        if change_note:
            body["change_note"] = change_note
        result = await runtime.require_ics().post_json("/api/micro-applications/plans", body)
        result["warnings"] = page_warnings(html)
        if not document_markdown:
            result["warnings"].append(
                "no document_markdown: agents reading the app see only its title; pass the page's content as Markdown"
            )
        result["next"] = (
            "ics_microapp_apply(plan_id, digest=release_digest, expected_generation), then "
            "ics_microapp_status(operation_id=...); everyone who can open the app reads it"
        )
        return result
