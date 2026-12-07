"""Advisory warnings about the images of a bundle that is being published."""

from __future__ import annotations

import base64
import json

import respx

from ics_mcp._image_checks import MAX_WARNINGS, image_warnings
from ics_mcp.tools import write_html
from tests.conftest import ASSET_ID, ICS, asset_meta, call_tool

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


def codes(files: list[tuple[str, bytes]]) -> list[tuple[str, str | None, str]]:
    found, total = image_warnings(files)
    assert total == len(found)
    return [(str(w["code"]), w["page"], str(w["image"])) for w in found]


def page(body: str, path: str = "index.html") -> tuple[str, bytes]:
    return path, f"<html><body>{body}</body></html>".encode()


def test_image_without_alt_is_reported_with_its_page():
    files = [page('<img src="img/a.png">'), ("img/a.png", PNG)]
    assert codes(files) == [("image_without_alt", "index.html", "img/a.png")]


def test_empty_alt_marks_a_decorative_image_and_is_left_alone():
    files = [
        page(
            '<img src="img/a.png" alt="">'
            '<img src="img/b.png" role="presentation">'
            '<img src="img/c.png" aria-hidden="true">'
        ),
        ("img/a.png", PNG),
        ("img/b.png", PNG),
        ("img/c.png", PNG),
    ]
    assert codes(files) == []


def test_a_real_description_is_not_flagged():
    files = [
        page('<img src="img/a.png" alt="Project view: status filter set to Done, 12 results">'),
        ("img/a.png", PNG),
    ]
    assert codes(files) == []


def test_generic_alt_texts_are_flagged():
    alts = [
        "image",
        "Screenshot 3",
        "zrzut ekranu",
        "Zdjęcie 2",
        "ff-01-pulpit.png",
        "ff-01-pulpit",
        "IMG",
    ]
    for alt in alts:
        files = [
            page(f'<img src="img/ff-01-pulpit.png" alt="{alt}">'),
            ("img/ff-01-pulpit.png", PNG),
        ]
        assert codes(files) == [("image_alt_generic", "index.html", "img/ff-01-pulpit.png")], alt


def test_the_alt_text_is_returned_with_a_generic_finding():
    found, _ = image_warnings([page('<img src="a.png" alt="Screenshot 2">'), ("a.png", PNG)])
    assert found[0]["alt"] == "Screenshot 2"
    assert "generic alt" in str(found[0]["message"])


def test_relative_paths_resolve_from_the_page_that_uses_them():
    files = [
        page('<img src="../img/a.png" alt="A chart of monthly costs by team">', "pages/p.html"),
        ("img/a.png", PNG),
        ("img/unused.png", PNG),
    ]
    assert codes(files) == [("image_unreferenced", None, "img/unused.png")]


def test_an_image_used_by_a_stylesheet_or_script_is_not_unreferenced():
    files = [
        page("<p>text</p>"),
        ("style.css", b".hero { background: url(img/hero.jpg) }"),
        ("app.js", b"show('img/slide-2.png')"),
        ("img/hero.jpg", PNG),
        ("img/slide-2.png", PNG),
        ("img/lost.png", PNG),
    ]
    assert codes(files) == [("image_unreferenced", None, "img/lost.png")]


def test_markdown_images_need_a_description_too():
    files = [
        ("notes.md", b"![](img/a.png)\n\n![Chart of costs per team](img/b.png)\n"),
        ("img/a.png", PNG),
        ("img/b.png", PNG),
    ]
    assert codes(files) == [("image_without_alt", "notes.md", "img/a.png")]


def test_a_data_uri_image_without_alt_is_flagged_and_its_label_is_short():
    uri = "data:image/png;base64," + base64.b64encode(PNG * 40).decode()
    found, total = image_warnings([page(f'<img src="{uri}">')])
    assert total == 1 and found[0]["code"] == "image_without_alt"
    assert len(str(found[0]["image"])) <= 64


def test_external_images_are_checked_for_alt_but_not_for_use():
    files = [
        page('<img src="https://example.com/x.png" alt="Logo of the vendor, linked to its site">')
    ]
    assert codes(files) == []


def test_a_repeated_image_is_reported_once_per_page():
    files = [page('<img src="a.png"><img src="a.png"><img src="a.png">'), ("a.png", PNG)]
    assert len(codes(files)) == 1


def test_the_list_is_capped_and_the_total_is_real():
    imgs = "".join(f'<img src="i{n}.png">' for n in range(MAX_WARNINGS + 7))
    found, total = image_warnings([page(imgs)])
    assert len(found) == MAX_WARNINGS and total == MAX_WARNINGS + 7


def test_pages_that_are_not_text_do_not_break_the_check():
    files = [("index.html", b"\xff\xfe<img src=a.png><<<"), ("a.png", PNG)]
    assert image_warnings(files)[1] >= 0


def test_a_bundle_without_images_has_no_findings():
    assert image_warnings([page("<h1>Report</h1>"), ("style.css", b"h1{}")]) == ([], 0)


HTML_OUT = {
    "id": ASSET_ID,
    "slug": "report",
    "title": "Report",
    "kind": "html_bundle",
    "entry_path": "index.html",
    "file_count": 2,
    "size_bytes": 99,
    "security_status": "clean",
}


def html_payload(body: str) -> dict:
    return {
        "payload": {
            "title": "Report",
            "entry_path": "index.html",
            "files": [
                {"path": "index.html", "content_text": f"<h1>Report</h1>{body}"},
                {"path": "img/a.png", "content_base64": base64.b64encode(PNG).decode()},
            ],
        }
    }


@respx.mock
async def test_create_html_succeeds_and_returns_the_warnings(real_client, respx_mock, make_mcp):
    mcp = make_mcp(write_html)
    post = respx_mock.post(f"{ICS}/api/assets/html-json").respond(201, json=HTML_OUT)
    result = await call_tool(mcp, "ics_asset_create_html", html_payload('<img src="img/a.png">'))
    assert post.call_count == 1  # the publication is never held back
    assert "image_warnings" not in json.loads(
        post.calls[0].request.content
    )  # the check adds nothing to the request
    assert result["slug"] == "report"
    assert result["image_warnings_total"] == 1
    warning = result["image_warnings"][0]
    assert (warning["code"], warning["page"], warning["image"]) == (
        "image_without_alt",
        "index.html",
        "img/a.png",
    )


@respx.mock
async def test_create_html_with_described_images_returns_no_warnings(
    real_client, respx_mock, make_mcp
):
    mcp = make_mcp(write_html)
    respx_mock.post(f"{ICS}/api/assets/html-json").respond(201, json=HTML_OUT)
    body = '<img src="img/a.png" alt="Bar chart: costs per team, highest for Support">'
    result = await call_tool(mcp, "ics_asset_create_html", html_payload(body))
    assert result["image_warnings"] == []
    assert result["image_warnings_total"] == 0


@respx.mock
async def test_replace_bundle_returns_the_warnings(real_client, respx_mock, make_mcp):
    mcp = make_mcp(write_html)
    respx_mock.get(f"{ICS}/api/assets/by-slug/abc/meta").respond(
        200, json=asset_meta(kind="html_bundle")
    )
    post = respx_mock.post(f"{ICS}/api/assets/{ASSET_ID}/versions").respond(
        201,
        json={
            "id": ASSET_ID,
            "version": 2,
            "entry_path": "index.html",
            "file_count": 2,
            "size_bytes": 99,
            "security_status": "clean",
        },
    )
    args = {
        "slug_or_id": "abc",
        "entry_path": "index.html",
        "files": html_payload('<img src="img/a.png" alt="image">')["payload"]["files"],
        "confirm": True,
    }
    result = await call_tool(mcp, "ics_asset_html_replace_bundle", args)
    assert post.call_count == 1
    assert result["version"] == 2
    assert result["image_warnings_total"] == 1
    assert result["image_warnings"][0]["code"] == "image_alt_generic"
