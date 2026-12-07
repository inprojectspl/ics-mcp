"""Advisory checks of the images in a bundle that is being published.

An agent that reads a bundle through ICS gets text and `alt`, never pixels, and the
search index holds text only, so an image without a description is invisible to both.
The checks run on the bytes the tool is about to send: they add no request and never
fail a publication, they only come back as warnings next to the result.
"""

from __future__ import annotations

import posixpath
import re
import unicodedata
from collections.abc import Sequence
from html.parser import HTMLParser
from urllib.parse import unquote

#: The warnings returned at most; `image_warnings_total` carries the real count.
MAX_WARNINGS = 50
#: Text read per file and in all, so a huge bundle cannot make the check slow.
_MAX_TEXT_PER_FILE = 5 * 1024 * 1024
_MAX_TEXT_TOTAL = 30 * 1024 * 1024

_IMAGE_SUFFIXES = frozenset(
    {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif", ".bmp", ".tif", ".tiff"}
)
_PAGE_SUFFIXES = frozenset({".html", ".htm"})
_MARKDOWN_SUFFIXES = frozenset({".md", ".markdown"})
#: Files whose text can mention an image: pages, notes, styles, scripts, data.
_REFERENCING_SUFFIXES = _PAGE_SUFFIXES | _MARKDOWN_SUFFIXES | {".css", ".js", ".mjs", ".json"}

#: Alt texts that say nothing about the image (English and Polish, folded to ASCII).
_GENERIC_ALT = frozenset(
    {
        "image",
        "img",
        "picture",
        "photo",
        "screenshot",
        "screen shot",
        "screen",
        "graphic",
        "figure",
        "diagram",
        "chart",
        "obraz",
        "obrazek",
        "zdjecie",
        "zrzut",
        "zrzut ekranu",
        "grafika",
        "ilustracja",
        "wykres",
        "rysunek",
        "schemat",
    }
)
_MARKDOWN_IMAGE = re.compile(r"!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?[^)]*\)")
_TRAILING_NUMBER = re.compile(r"\s*\d+$")
_SEPARATORS = re.compile(r"[\s_\-.]+")

type Warning = dict[str, str | None]


def _fold(text: str) -> str:
    """Lower case, ASCII letters only, separators collapsed to single spaces."""
    text = text.casefold().replace("ł", "l")
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return _SEPARATORS.sub(" ", text).strip()


def _is_generic(alt: str, src: str) -> bool:
    folded = _fold(alt)
    base = _TRAILING_NUMBER.sub("", folded)
    name = posixpath.basename(unquote(src.split("?", 1)[0].split("#", 1)[0]))
    return (
        folded in _GENERIC_ALT
        or base in _GENERIC_ALT
        or (bool(name) and folded in {_fold(name), _fold(posixpath.splitext(name)[0])})
    )


class _Images(HTMLParser):
    """The `<img>` tags of one page: `(src, alt, decorative)` with `alt` None when the
    attribute is missing."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.images: list[tuple[str, str | None, bool]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "img":
            return
        values = {name.lower(): value for name, value in attrs}
        src = (values.get("src") or "").strip()
        if not src:
            return
        decorative = (values.get("role") or "").lower() in {"presentation", "none"} or (
            (values.get("aria-hidden") or "").lower() == "true"
        )
        self.images.append((src, values.get("alt"), decorative))


def _resolve(page: str, src: str) -> str | None:
    """Bundle path an `src` points to, or None for a URL or a data URI."""
    bare = src.split("#", 1)[0].split("?", 1)[0]
    if not bare or re.match(r"^([a-z][a-z0-9+.-]*:|//)", bare, re.IGNORECASE):
        return None
    bare = unquote(bare)
    joined = (
        bare.lstrip("/") if bare.startswith("/") else posixpath.join(posixpath.dirname(page), bare)
    )
    return posixpath.normpath(joined)


def _label(src: str) -> str:
    return src if len(src) <= 80 else src[:60] + "..."


def _finding(code: str, page: str | None, image: str, alt: str | None, message: str) -> Warning:
    return {"code": code, "page": page, "image": _label(image), "alt": alt, "message": message}


def _page_images(path: str, text: str) -> list[tuple[str, str | None, bool]]:
    suffix = posixpath.splitext(path)[1].lower()
    if suffix in _PAGE_SUFFIXES:
        parser = _Images()
        try:
            parser.feed(text)
            parser.close()
        except (AssertionError, ValueError):  # a page the parser cannot read: no findings
            pass
        return parser.images
    return [(m.group(2), m.group(1), False) for m in _MARKDOWN_IMAGE.finditer(text)]


def image_warnings(files: Sequence[tuple[str, bytes]]) -> tuple[list[Warning], int]:
    """Warnings about the images of a bundle given as `(path, bytes)` pairs, and the
    total number found (the list holds at most `MAX_WARNINGS`).

    - `image_without_alt`: an `<img>` without `alt`, or a Markdown image without a
      description. `alt=""` marks a decorative image on purpose and is left alone,
      like `role="presentation"` and `aria-hidden="true"`.
    - `image_alt_generic`: an `alt` that is the file name or a word like "image" or
      "screenshot" (also numbered), which tells the reader nothing.
    - `image_unreferenced`: an image file that no page, note, style or script of the
      bundle mentions by name.
    """
    found: list[Warning] = []
    seen: set[tuple[str, str, str]] = set()
    texts: list[str] = []
    budget = _MAX_TEXT_TOTAL

    def add(finding: Warning) -> None:
        key = (str(finding["code"]), str(finding["page"]), str(finding["image"]))
        if key not in seen:
            seen.add(key)
            found.append(finding)

    for path, raw in files:
        suffix = posixpath.splitext(path)[1].lower()
        if suffix not in _REFERENCING_SUFFIXES or budget <= 0:
            continue
        text = raw[:_MAX_TEXT_PER_FILE].decode("utf-8", errors="replace")
        budget -= len(text)
        texts.append(text)
        if suffix in _PAGE_SUFFIXES | _MARKDOWN_SUFFIXES:
            for src, alt, decorative in _page_images(path, text):
                if decorative:
                    continue
                if alt is None or (alt == "" and suffix in _MARKDOWN_SUFFIXES):
                    add(
                        _finding(
                            "image_without_alt",
                            path,
                            src,
                            None,
                            f"Image {_label(src)} on {path} has no alt text. Say what it shows "
                            "and why it matters, put any text or numbers it carries into the "
                            'page, or use alt="" if it is only decoration.',
                        )
                    )
                elif alt.strip() and _is_generic(alt, src):
                    add(
                        _finding(
                            "image_alt_generic",
                            path,
                            src,
                            alt,
                            f"Image {_label(src)} on {path} has a generic alt text ({alt!r}). "
                            "Say what the image shows and why it is there.",
                        )
                    )

    haystack = "\n".join(texts)
    for path, _ in files:
        name = posixpath.basename(path)
        if posixpath.splitext(path)[1].lower() in _IMAGE_SUFFIXES and name not in haystack:
            add(
                _finding(
                    "image_unreferenced",
                    None,
                    path,
                    None,
                    f"Image file {path} is not mentioned by any page, note, style or script of "
                    "the bundle. Use it or leave it out.",
                )
            )
    return found[:MAX_WARNINGS], len(found)
