"""What a visitor actually downloads to use the explorer.

Gradio ships a Brotli middleware but gates it on a file extension in the request
path (``BrotliMiddleware._is_compressible_file_type`` returns ``False`` when the
path has no dot), so it only ever compresses static assets. Gradio's own
endpoints carry no extension and are served uncompressed. The config is the
heavy one: it carries the whole widget tree, including the ~5000-card catalogue,
so a visitor pays 912 KB of it before the first paint on every load, and the
deployed Space is fronted by a proxy that adds no compression of its own
(issue #93). Compressed it is 198 KB.

Brotli specifically, not gzip: gzip manages 3.2x on this payload and Brotli 4.6x,
which is 90 KB a visit. The gap used to be far wider. The catalogue once shipped
three times over, the copies sat far apart, and only Brotli's larger window
spanned the distance to spot them as repeats (3x against 17x). Shipping it once
(#220) took that redundancy away and most of the ratio with it, but Brotli still
wins by enough to keep.

The page shell is in the rule too. Every launch renders in the browser
(``app.launch_kwargs``, ADR 0029), so the root embeds that same widget tree and is
1,072 KB, or 223 KB compressed.

The page shell is also where a shared link's preview card is read from, by a
fetcher that runs no script. Gradio's template writes its own card there and
delivers the app's ``head`` through the script, so the card is swapped in the
page as it goes out (``_WriteOwnShell``, issue #320). The page's title is written
in the same pass, because the template has none (issue #341).

The event stream deliberately stays out. It is a chunked ``text/event-stream``,
and compressing it risks buffering the incremental updates it exists to deliver,
which is the very failure this was meant to make less likely.
"""

import re

from gradio.brotli_middleware import BrotliMiddleware
from starlette.datastructures import MutableHeaders
from starlette.middleware import Middleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from graph7ph.theme import preview_tags, theme_head, title_tag

# The page shell and the config. Every other endpoint is either small or already
# covered by Gradio's own middleware.
_COMPRESSIBLE_PATHS = frozenset({"/", "/config"})


class _CompressPageAndConfig(BrotliMiddleware):
    """Gradio's Brotli middleware, pointed at the endpoints it skips."""

    def _is_compressible_file_type(self, scope: Scope) -> bool:
        # A replacement for the base rule rather than an addition to it, so that
        # this middleware and Gradio's own never both claim a response: this one
        # takes the two endpoints, Gradio's keeps the static assets it handles.
        return scope.get("path", "") in _COMPRESSIBLE_PATHS


# A preview tag as Gradio's page template writes them: a ``<meta>`` whose property
# or name opens with ``og:`` or ``twitter:``. Nothing else in the page can match,
# because the one part of it the app's data reaches is the config, and Gradio writes
# that with every ``<`` escaped.
_GRADIO_PREVIEW_TAG = re.compile(
    rb"""<meta\b[^>]*\b(?:property|name)\s*=\s*["'](?:og|twitter):[^>]*>\s*"""
)


def _with_own_head(page: bytes) -> bytes:
    """The page with Gradio's preview tags gone, and the app's title, ground and
    card where the first one stood.

    There rather than at the end of the head, because the head also carries the
    whole config: a megabyte a fetcher would have to read through to reach them.
    """
    first = _GRADIO_PREVIEW_TAG.search(page)
    if first is None:
        # A template with no preview tags at all is one this was not written for:
        # the page goes out as Gradio made it, and the suite says so (test_serve).
        return page
    kept, rest = page[: first.start()], page[first.start() :]
    own = f"{title_tag()}\n{theme_head()}\n{preview_tags()}\n".encode()
    return kept + own + _GRADIO_PREVIEW_TAG.sub(b"", rest)


class _WriteOwnShell:
    """Write the app's title, preview card and palettes into the page shell, and pass
    everything else through.

    A link pasted into a chat unfurls from the page as served, by a fetcher that
    runs no script. Gradio's template writes two sets of preview tags of its own
    there (title "Gradio", "Click to try out the app!", its image, its address) and
    has no setting for them, while the ``head`` an app passes reaches the page only
    through its script. So the page is held back, corrected and sent on (issue #320).
    It is one response per visit, already built whole in memory by the template.

    The template has no ``<title>`` either: the tab is named by the script. The
    title goes in with the card, so the page has its name as served (issue #341).

    And the page is given its ground here, so that it is painted before its script
    has run, in the palette the reader's system asks for or the one they pressed
    the switch for (``theme.theme_head``, issues #327 and #451). Gradio's element
    is told nothing about the theme: it follows the system's setting, and the head's
    script holds its dark rules to the palette on the page. It used to be told to draw
    dark, which a light palette would have had to undo.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] != "/":
            await self.app(scope, receive, send)
            return
        start: Message = {}
        held: list[bytes] = []

        async def hold(message: Message) -> None:
            nonlocal start
            if message["type"] == "http.response.start":
                start = message
            elif message["type"] == "http.response.body":
                held.append(message.get("body", b""))
                if message.get("more_body"):
                    return
                page = b"".join(held)
                headers = MutableHeaders(raw=start["headers"])
                if headers.get("content-type", "").startswith("text/html"):
                    page = _with_own_head(page)
                    headers["content-length"] = str(len(page))
                await send(start)
                await send({"type": "http.response.body", "body": page})
            else:
                await send(message)

        await self.app(scope, receive, hold)


# Quality 4 is Gradio's own choice for the same middleware: most of the ratio for
# a fraction of the CPU, which is what a free CPU-only Space has to spend.
#
# The title and preview card are written inside the compression, so what is
# compressed is the page as corrected.
APP_KWARGS = {
    "middleware": [
        Middleware(_CompressPageAndConfig, quality=4),
        Middleware(_WriteOwnShell),
    ]
}
"""Passed to ``Blocks.launch(app_kwargs=...)``, which forwards them to FastAPI."""
