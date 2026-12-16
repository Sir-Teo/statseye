"""The season report as one page. It holds its own data and asks the network for nothing."""

import json
from collections.abc import Mapping
from functools import cache
from html import escape
from importlib.resources import files


@cache
def _page(name: str) -> str:
    """A page with the styles and the helpers that pages share put in where it asks for them."""
    read = lambda n: files(__package__).joinpath(n).read_text(encoding="utf-8")  # noqa: E731
    text = read(name)
    for mark, part in (("__KIT_CSS__", "kit.css"), ("__KIT_JS__", "kit.js")):
        if mark in text:
            text = text.replace(mark, read(part))
    return text


def render(body: Mapping, page: str = "page.html") -> str:
    """The page for one document, of ``explain`` unless another is named.

    Names in it are only ever shown as text.
    """
    data = json.dumps(body, separators=(",", ":"), sort_keys=True, allow_nan=False)
    # Nothing in the data can end the element that holds it or open another.
    for mark, safe in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026")):
        data = data.replace(mark, safe)
    before, middle, after = (
        _page(page).replace("__TITLE__", escape(body["title"])).partition("__DATA__")
    )
    return before + (data if middle else "") + after


__all__ = ["render"]
