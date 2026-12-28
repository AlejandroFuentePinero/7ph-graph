"""Compression of the explorer's own endpoints (issue #93).

Gradio compresses static assets but not its own extensionless endpoints, which
is where the widget tree (three copies of the card catalogue) is served from.
These build a stand-in app with the same shape, big dropdowns and all, rather
than the real graph: what is under test is the middleware wiring, not the data.
"""

import html
import re

import gradio as gr
import pytest
from starlette.testclient import TestClient

from graph7ph import theme
from graph7ph.app import build_app, launch_kwargs
from graph7ph.build import build_graph
from graph7ph.models import load_snapshot
from graph7ph.serve import APP_KWARGS, _CompressPageAndConfig

# Big enough that a failure to compress is unambiguous, and repetitive in the way
# a card catalogue is: the same list twice, far enough apart that only Brotli's
# window spans the gap.
_CHOICES = [f"Card Number {i} of the Ancient Guildpact" for i in range(4000)]


@pytest.fixture(scope="module")
def client():
    with gr.Blocks() as demo:
        gr.Dropdown(choices=_CHOICES, label="Card")
        gr.Dropdown(choices=_CHOICES, label="Second card")
    # Launched, as the app is, rather than assembled with `App.create_app`: since
    # Gradio 6 the theme is set at launch, and the page template reads it, so an app
    # that was never launched answers `/config` and fails on `/`. The server it
    # binds is not used; the requests below go to the same ASGI app in process.
    demo.launch(prevent_thread_lock=True, app_kwargs=APP_KWARGS)
    yield TestClient(demo.app)
    demo.close()


def _preview_tags(page: str) -> dict[str, list[str]]:
    """Every preview tag in a served page: what each says, by name, in page order.

    Read more loosely than the app writes them (either quote, either attribute, any
    order), so a tag of Gradio's that the app failed to remove is still found here.
    """
    found: dict[str, list[str]] = {}
    for tag in re.findall(r"<meta\b[^>]*>", page):
        name = re.search(r"""(?:property|name)\s*=\s*["']((?:og|twitter):[^"']+)""", tag)
        if name:
            content = re.search(r"""content\s*=\s*["']([^"']*)""", tag)
            found.setdefault(name.group(1), []).append(html.unescape(content.group(1)))
    return found


def test_the_page_as_served_carries_the_apps_own_preview_card_and_no_other(client):
    """A link pasted into a chat unfurls from tags in the page as the server sends it:
    a preview fetcher runs no script. Gradio's template writes two sets of its own
    there ("Gradio", "Click to try out the app!", its image, its address), and hands
    the app's ``head`` to the page's script, which a fetcher never runs. So the card
    #115 designed reached nobody, on gradio 5 as on 6 (issue #320).

    Read with a plain GET, which is all a fetcher does. Each tag once, so there is no
    second title for a platform to prefer, and that also fails the day Gradio's
    template writes a tag in a shape the app no longer removes.
    """
    page = client.get("/").text

    card = _preview_tags(page)
    description = card.pop("og:description")
    assert card.pop("twitter:description") == description
    assert len(description) == 1
    assert "knowledge graph of the Australian 7 Point Highlander metagame" in description[0]
    # The people are players on every surface, the card a link unfurls to included
    # (issue #464).
    assert "events, players, decks, and cards" in description[0]
    assert card == {
        "og:type": ["website"],
        "og:title": ["7 Point Highlander Graph"],
        "og:url": ["https://www.7phgraph.com"],
        "twitter:card": ["summary"],
        "twitter:title": ["7 Point Highlander Graph"],
    }
    # Near the top, ahead of the megabyte of config the head also carries: a fetcher
    # that reads only the start of a page still finds the card.
    assert page.index("og:title") < page.index("window.gradio_config")


def test_the_page_is_otherwise_what_gradio_wrote(client):
    """The card is swapped in the page as it goes out, so the swap must cost the page
    nothing else: the config the browser boots from arrives whole."""
    page = client.get("/").text

    assert page.rstrip().endswith("</html>")
    config = client.get("/config").json()
    assert f'"app_id":{config["app_id"]}' in page.replace(" ", "")


def test_the_page_as_served_carries_one_title_and_it_is_the_tabs(tmp_path, snapshot_dir):
    """The tab's name is in the page as the server sends it, not only set by the
    page's script a moment later. Gradio's template has no ``<title>``: the server
    renderer used to write one, and it went when the page moved to rendering in the
    browser (ADR 0029). Without it a reader that runs no script finds an untitled
    page, and a tab shows the bare address until the script arrives (issue #341).

    The real app, because the name under test is the one it gives ``gr.Blocks``:
    the served title and the title the script sets are held to the same words. One
    title only, which also fails the day Gradio's template writes its own.
    """
    artifact = tmp_path / "graph"
    build_graph(load_snapshot(snapshot_dir), artifact)
    demo = build_app(artifact)
    demo.launch(prevent_thread_lock=True, **launch_kwargs())
    try:
        served = TestClient(demo.app)
        page = served.get("/").text

        assert re.findall(r"<title\b[^>]*>(.*?)</title>", page, re.S | re.I) == ["7PH Graph"]
        # What the script puts in the tab once it runs.
        assert served.get("/config").json()["title"] == "7PH Graph"
        # Ahead of the megabyte of config, as the preview card is.
        assert page.index("<title>") < page.index("window.gradio_config")
    finally:
        demo.close()


def test_the_page_as_served_paints_the_ground_its_readers_system_asks_for(client):
    """Issue #451: a first visit gets the palette the reader's system asks for, and
    the page has no way to ask the server which that is. So the page goes out with
    both grounds, picked by the browser from the system's setting before any script
    runs, and Gradio's element is no longer told to draw dark. A press of the switch
    is kept in the browser, and the head reads it back before the page draws
    (the browser test grades each of these on a running page)."""
    page = client.get("/").text
    head = page[: page.index("window.gradio_config")]

    element = re.search(r"<gradio-app\b[^>]*>", page).group(0)
    assert "theme_mode" not in element
    assert "prefers-color-scheme: light" in head
    for tokens in theme.PALETTES.values():
        assert f"--bg: {tokens['bg']};" in head


@pytest.mark.parametrize("path", ["/", "/config"])
def test_the_page_and_its_config_are_compressed(client, path):
    response = client.get(path, headers={"Accept-Encoding": "br"})

    assert response.status_code == 200
    assert response.headers["content-encoding"] == "br"


@pytest.mark.parametrize("path", ["/", "/config"])
def test_compression_is_what_makes_the_payload_small(client, path):
    """The header alone would pass if the body were compressed to no effect."""
    response = client.get(path, headers={"Accept-Encoding": "br"})

    # httpx decodes the body, so the decoded length is what a visitor would have
    # paid uncompressed and content-length is what they actually pay.
    on_the_wire = int(response.headers["content-length"])
    assert on_the_wire < len(response.content) / 10


def test_a_client_that_cannot_take_brotli_still_gets_the_page(client):
    response = client.get("/config", headers={"Accept-Encoding": "identity"})

    assert response.status_code == 200
    assert "content-encoding" not in response.headers


def test_the_event_stream_is_never_compressed():
    """Compressing a chunked ``text/event-stream`` buffers the updates it exists
    to deliver incrementally, which is the failure this was meant to reduce, so
    the stream has to stay outside the rule however the rule grows."""
    middleware = _CompressPageAndConfig(app=None)

    assert not middleware._is_compressible_file_type(
        {"type": "http", "path": "/gradio_api/queue/data"}
    )
