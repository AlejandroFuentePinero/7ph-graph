"""PROTOTYPE for issue #398. Throwaway: no tests, never merged into main.

The question: two pilots ask "has it changed between us, and when?" What on the
Pilots tab's "Head-to-head" lets them see at a glance whether one pulled away, the
two stayed level, or one turned the corner in a particular year? Three variants on
the real app and the real record, switched by ``?variant=`` and by the pill at the
foot of the page.

    GRADIO_SERVER_PORT=7398 uv run python -m graph7ph.prototype_398

The pill's words each draw an example pair: a turn between two years of three
decided events or more, one leader every year, three shared events, the most
shared events on record (41), a thin turn (years of one or two results), and a
pair that never met.

A year is the year of each event's first registered deck, as the chart's year
marks. A year's count is of the events both pilots finished; a level finish is
for neither, as in the middle box.

- ``today``: the page as it is on main (#422).
- ``a`` Years in the box: the head's middle box keeps its figure over the whole
  record, and its one bar becomes a bar a year, each as long as that year's
  decided events, the first pilot's share at its left in their hue. Nothing on
  the chart changes.
- ``b`` Running count: a card of its own under the Finishes card, holding a line
  that steps up an event the first pilot finished ahead and down one the second
  did, the first pilot named in its top right corner and the second in its bottom
  right. Its slope is who is winning at that stretch; a turn is a peak or a
  trough. The head is as on main. (The owner's lean on 2026-12-14, with the names
  and the card of its own asked for then.)

On every variant the boxes are held apart as the Community page's are.
- ``c`` Years on the chart: each year's run of the chart is tinted in the hue
  of that year's leader, none where level, and the year's name carries its
  count under it. Nothing is added above or below the chart.

How it is bolted on: ``_head_to_head`` in ``app`` is wrapped at launch, so the
view's own head and card carry every variant's parts, each on show under its key.
``app.py`` gains one hidden block for the pill's example pairs, each line marked
``PROTOTYPE #398``.
"""

import argparse
import html
import json
import re
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from graph7ph import palette, theme
from graph7ph.db import open_for_reading, rows

VARIANTS = [("today", "Today"), ("a", "Years in the box"), ("b", "Running count"),
            ("c", "Years on the chart")]

HUE_A, HUE_B = palette.CATEGORICAL[0], palette.CATEGORICAL[1]


def _shown(keys: str, body: str) -> str:
    classes = " ".join(f"p398-{key}" for key in keys.split())
    return f"<div class='p398 {classes}'>{body}</div>"


def _swatch(colour: str) -> str:
    return f"<span class='key-dot' style='background:{colour}'></span>"


def _decided(meeting) -> int | None:
    """+1 where the first pilot finished ahead, -1 where the second did, 0 level,
    ``None`` where either has no finish."""
    a, b = (deck.placement for deck in meeting.decks)
    if a is None or b is None:
        return None
    return (a < b) - (a > b)


def _runs(meetings) -> dict[int, list[int]]:
    """Each year's run of events, by their place in order, oldest first."""
    runs: dict[int, list[int]] = {}
    for at, meeting in enumerate(meetings):
        runs.setdefault(meeting.date.year, []).append(at)
    return runs


def _tally(meetings, run: list[int]) -> tuple[int, int, int]:
    """Ahead, behind and level over a run of events both pilots finished."""
    said = [_decided(meetings[at]) for at in run]
    return said.count(1), said.count(-1), said.count(0)


# --- a: a bar a year in the middle box ---------------------------------------------------

_TRACK = re.compile(
    r"<div class='lb-track' title='[^']*'><span>[\d,]*</span>"
    r"<span class='h2h-split'[^>]*><i></i><i></i></span><span>[\d,]*</span></div>")


def _years_box(meetings) -> str:
    runs = _runs(meetings)
    tallies = {year: _tally(meetings, run) for year, run in runs.items()}
    widest = max(sum(t) for t in tallies.values()) or 1
    out = []
    for year, (ahead, behind, level) in tallies.items():
        n = ahead + behind + level
        bar = (f"<span class='h2h-split' style='--a:{ahead};--b:{behind};--n:{n};"
               f"--w:{n / widest:.4f}'><i></i><i></i></span>" if n else "")
        out.append(f"<span class='y'>{year}</span><span class='c'>{ahead:,}</span>"
                   f"<span class='w'>{bar}</span><span class='c'>{behind:,}</span>")
    return f"<div class='p398-yrs'>{''.join(out)}</div>"


# --- b: the running count ---------------------------------------------------------------


def lane_card(meetings, labels: tuple[str, str]) -> str:
    """The running count as a card of its own, under the Finishes card: a line up an
    event the first pilot finished ahead and down one the second did, on its own
    axis of shared events with the year marks, the first pilot named in the top
    right corner and the second in the bottom right. Empty under the chart's floor."""
    from graph7ph import app
    n = len(meetings)
    if n < app._FINISHES_CHART_FLOOR:
        return ""
    count, points = 0, []
    for at, meeting in enumerate(meetings):
        count += _decided(meeting) or 0
        points.append((at + 0.5, count))
    top = max(1, max(abs(c) for _, c in points))
    line = [(0, top)] + [(x, top - c) for x, c in points] + [(n, top - points[-1][1])]
    path = " ".join(f"{x:g},{y:g}" for x, y in line)
    area = f"{path} {n},{top} 0,{top}"
    runs = _runs(meetings)
    starts = "".join(f"<span class='fin-rule' style='--at:{run[0]}'></span>"
                     f"<span class='fin-tick' style='--at:{run[0]}'></span>"
                     for run in list(runs.values())[1:])
    years = "".join(
        f"<span class='fin-year' style='--at:{(run[0] + run[-1] + 1) / 2:g}'>{year}</span>"
        for year, run in runs.items() if len(run) >= n / 10)
    said = html.escape(f"{labels[0]} ahead, less {labels[1]} ahead, event by event", quote=True)
    svg = (
        f"<svg viewBox='0 0 {n} {2 * top}' preserveAspectRatio='none' role='img' "
        f"aria-label='{said}'>"
        "<defs><clipPath id='p398-up'>"
        f"<rect x='0' y='0' width='{n}' height='{top}'/></clipPath>"
        f"<clipPath id='p398-down'><rect x='0' y='{top}' width='{n}' height='{top}'/>"
        "</clipPath></defs>"
        f"<polygon points='{area}' fill='{HUE_A}' fill-opacity='0.35' clip-path='url(#p398-up)'/>"
        f"<polygon points='{area}' fill='{HUE_B}' fill-opacity='0.35' clip-path='url(#p398-down)'/>"
        f"<polyline points='{path}' fill='none' stroke='var(--text)' stroke-width='1.5' "
        "vector-effect='non-scaling-stroke' stroke-linejoin='round'/></svg>")
    marks = (f"<i class='hi'>+{top:,}</i><i class='mid'>Level</i><i class='lo'>+{top:,}</i>")
    names = (f"<b class='who hi'>{_swatch(HUE_A)}{html.escape(labels[0])} ahead</b>"
             f"<b class='who lo'>{_swatch(HUE_B)}{html.escape(labels[1])} ahead</b>")
    return (
        app._chart_heading("Running count at shared events")
        + f"<div class='p398-lane' style='--n:{n}'>"
        "<div class='fin-ytitle'>Events ahead</div>"
        f"<div class='p398-lane-plot'><div class='p398-lane-data'><span class='zero'></span>"
        f"{svg}{marks}</div>{starts}{names}</div>"
        f"<div class='fin-years'>{years}</div>"
        "<div class='fin-xtitle'>Shared events, oldest to newest</div></div>")


# --- c: the chart's years tinted -------------------------------------------------------


def _tints(meetings) -> str:
    out = []
    for run in _runs(meetings).values():
        ahead, behind, _ = _tally(meetings, run)
        if ahead == behind:
            continue
        hue = HUE_A if ahead > behind else HUE_B
        out.append(f"<span class='p398 p398-c p398-tint' style='--at:{run[0]};"
                   f"--len:{len(run)};--c:{hue}'></span>")
    return "".join(out)


def _years_tallied(meetings) -> str:
    n = len(meetings)
    out = []
    for year, run in _runs(meetings).items():
        if len(run) < n / 10:
            continue
        ahead, behind, _ = _tally(meetings, run)
        out.append(f"<span class='fin-year' style='--at:{(run[0] + run[-1] + 1) / 2:g}'>"
                   f"{year}<b>{ahead:,}<i>–</i>{behind:,}</b></span>")
    return _shown("c", f"<div class='fin-years p398-cyears'>{''.join(out)}</div>")


# --- the view's head and card, with every variant's parts --------------------------------


def wrap(original):
    def head_to_head(pilots, records, boxes, pages, majors=frozenset()):
        from graph7ph import app
        head, card = original(pilots, records, boxes, pages, majors)
        meetings = app._shared_events(records)
        if not head or len(meetings) < app._FINISHES_CHART_FLOOR or "h2h-split" not in head:
            return head, card
        labels = (pilots[0][1], pilots[1][1])
        head_a = _TRACK.sub(lambda _: _years_box(meetings), head, count=1)
        head = _shown("today b c", head) + _shown("a", head_a)
        card = re.sub(r"(<div class='fin-plot[^']*'>)",
                      lambda m: m.group(1) + _tints(meetings), card, count=1)
        card = card.replace("<div class='fin-xtitle'>",
                            _years_tallied(meetings) + "<div class='fin-xtitle'>", 1)
        return head, card
    return head_to_head


# The hidden block that answers a click on one of the pill's example pairs: it hands
# the two keys to the app, which sets both pickers and draws.
PICK_JS = """
document.addEventListener('click', (event) => {
  const link = event.target.closest('a[data-p398-a]');
  if (!link) return;
  event.preventDefault();
  const tab = [...document.querySelectorAll('[role=tablist] [role=tab]')]
    .find((tab) => tab.textContent.trim() === 'Pilots');
  if (tab.getAttribute('aria-selected') !== 'true') tab.click();
  trigger('click', {a: link.dataset.p398A, b: link.dataset.p398B});
});
"""

SETTLE_JS = "async () => { await new Promise((done) => setTimeout(done, 900)); }"


def _page_css() -> str:
    keys = [key for key, _ in VARIANTS]
    hide = ",\n".join(f'html[data-p398="{key}"] .p398:not(.p398-{key})' for key in keys)
    stack = theme.GRAPH_STACK_PX
    return f"""
{hide} {{ display: none !important; }}
html[data-p398="c"] #pilot-head-to-head .fin-years:not(.p398-cyears) {{ display: none; }}

/* a: a bar a year under the box's figure. */
.p398-yrs {{
  display: grid; grid-template-columns: max-content max-content minmax(0, 1fr) max-content;
  align-items: center; column-gap: 0.5rem; row-gap: 0.35rem; margin-top: 0.6rem;
  font-size: 13px; font-variant-numeric: tabular-nums; color: var(--text-dim);
}}
.p398-yrs .y {{ font-weight: 600; }}
.p398-yrs .c {{ text-align: right; min-width: 1.4rem; }}
.p398-yrs .c:last-child {{ text-align: left; }}
.p398-yrs .w {{ display: block; }}
.p398-yrs .h2h-split {{ width: calc(var(--w) * 100%); }}

/* b: the running count, a card of its own. The plot keeps a band clear above and
   under the data for the two names, in the right corners. */
.p398-lane {{ margin-top: 0.9rem; padding-left: 4.4rem; }}
.p398-lane .fin-ytitle {{ margin-left: -4.4rem; }}
.p398-lane-plot {{
  position: relative; height: 200px;
  border-left: 1px solid var(--text-mute); border-bottom: 1px solid var(--text-mute);
}}
.p398-lane-data {{ position: absolute; left: 0; right: 0; top: 30px; bottom: 30px; }}
.p398-lane-data svg {{ position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }}
.p398-lane-data .zero {{
  position: absolute; left: 0; right: 0; top: 50%; border-top: 1px solid var(--text-mute);
}}
.p398-lane-data i {{
  position: absolute; right: calc(100% + 0.6rem); transform: translateY(-50%);
  white-space: nowrap; font-style: normal; font-size: 12px; color: var(--text-mute);
  font-variant-numeric: tabular-nums;
}}
.p398-lane-data i.hi {{ top: 0; }}
.p398-lane-data i.mid {{ top: 50%; }}
.p398-lane-data i.lo {{ top: 100%; }}
.p398-lane-plot .who {{
  position: absolute; right: 0.6rem; display: inline-flex; align-items: center; gap: 0.4rem;
  font-size: 13px; font-weight: 600; color: var(--text); white-space: nowrap;
}}
.p398-lane-plot .who.hi {{ top: 6px; }}
.p398-lane-plot .who.lo {{ bottom: 6px; }}

/* The page's boxes held apart as the Community page's are: 20px between stacked
   boxes, 16px between boxes side by side. The head's own margin never reached
   the page (1px measured between the head and the Finishes card). */
#pilot-head-to-head .tiles.h2h-head {{ gap: 16px; margin-bottom: 0; }}
#pilot-head-to-head .block:has(> .html-container .h2h-head) {{ margin-bottom: 20px; }}

/* c: a year's run tinted in its leader's hue, and its count under its name. */
.p398-tint {{
  position: absolute; top: 0; bottom: 0; z-index: -3; pointer-events: none;
  left: calc(var(--at) / var(--n) * 100%); width: calc(var(--len) / var(--n) * 100%);
  background: color-mix(in srgb, var(--c) 16%, transparent);
}}
.p398-cyears {{ height: 2.7rem; }}
.p398-cyears .fin-year {{ display: flex; flex-direction: column; align-items: center; }}
.p398-cyears .fin-year b {{
  font-weight: 500; font-size: 12px; color: var(--text-mute); white-space: nowrap;
}}
.p398-cyears .fin-year b i {{ font-style: normal; padding: 0 0.15em; }}

@media (max-width: {stack}px) {{
  .p398-lane {{ padding-left: 3.9rem; padding-right: 10px; }}
  .p398-lane .fin-ytitle {{ margin-left: -3.9rem; }}
  .p398-lane-plot {{ height: 160px; }}
}}

/* The pill: not part of any design. */
#proto-bar {{
  position: fixed; left: 50%; bottom: 14px; transform: translateX(-50%); z-index: 99999;
  display: flex; flex-wrap: wrap; align-items: center; justify-content: center;
  gap: 0.25rem; padding: 0.3rem 0.35rem; width: max-content;
  border-radius: 20px; background: #fdf6e3; color: #111; max-width: calc(100vw - 16px);
  font: 600 13px/1 system-ui, sans-serif; box-shadow: 0 8px 28px rgba(0, 0, 0, 0.6);
}}
#proto-bar button, #proto-bar a {{
  min-width: 28px; height: 28px; border: 0; border-radius: 999px; cursor: pointer;
  background: #111; color: #fdf6e3; font: inherit; padding: 0 0.45rem;
  display: inline-flex; align-items: center; justify-content: center; text-decoration: none;
}}
#proto-bar span {{ padding: 0 0.45rem; white-space: nowrap; color: #111; }}
#proto-bar .sep {{ width: 1px; height: 18px; padding: 0; background: #11111155; margin: 0 0.3rem; }}
"""


_PAGE_JS = """
() => {
  const VARIANTS = __VARIANTS__;
  const EXAMPLES = __EXAMPLES__;
  const url = new URL(location.href);
  let at = VARIANTS.findIndex((v) => v[0] === url.searchParams.get("variant"));
  if (at < 0) at = 1;
  const bar = document.createElement("div");
  bar.id = "proto-bar";
  const prev = document.createElement("button"); prev.textContent = "\\u2190";
  const label = document.createElement("span");
  const next = document.createElement("button"); next.textContent = "\\u2192";
  bar.append(prev, label, next);
  const sep = document.createElement("span"); sep.className = "sep"; bar.append(sep);
  for (const [text, title, a, b] of EXAMPLES) {
    const pick = document.createElement("a");
    pick.href = "#"; pick.dataset.p398A = a; pick.dataset.p398B = b;
    pick.textContent = text; pick.title = title;
    bar.append(pick);
  }
  document.body.append(bar);
  function apply() {
    const [key, name] = VARIANTS[at];
    document.documentElement.dataset.p398 = key;
    url.searchParams.set("variant", key);
    history.replaceState(null, "", url);
    label.textContent = "#398 \\u00b7 " + (key === "today" ? "" : key.toUpperCase() + " ") + name;
  }
  function step(by) { at = (at + by + VARIANTS.length) % VARIANTS.length; apply(); }
  prev.addEventListener("click", () => step(-1));
  next.addEventListener("click", () => step(1));
  document.addEventListener("keydown", (event) => {
    if (event.target.closest("input, textarea, select, [contenteditable], [role=tab], [role=radio]")) return;
    if (event.key === "ArrowLeft") step(-1);
    if (event.key === "ArrowRight") step(1);
  });
  apply();
}
"""


def _examples(db: Path) -> list[tuple[str, str, str, str]]:
    """The pairs the issue asks to be shown, picked off the record."""
    conn = open_for_reading(db)
    field: dict[str, dict[str, int | None]] = defaultdict(dict)
    for pilot, event, placement in rows(conn.execute(
        """MATCH (p:Pilot)<-[:PILOTED_BY]-(d:Deck)-[:PLAYED_AT]->(e:Event)
           RETURN p.pilot, e.event, d.placement""")):
        field[event][pilot] = placement
    year = {event: date.year for event, date in rows(conn.execute(
        "MATCH (f:Deck)-[:PLAYED_AT]->(e:Event) RETURN e.event, min(f.createdAt)"))}
    shared: Counter = Counter()
    per: dict = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for event, entered in field.items():
        for a, b in combinations(sorted(entered), 2):
            shared[a, b] += 1
            pa, pb = entered[a], entered[b]
            if None not in (pa, pb) and pa != pb:
                per[a, b][year[event]][0 if pa < pb else 1] += 1

    def leaders(pair, floor):
        return {y: x > z for y, (x, z) in per[pair].items() if x + z >= floor and x != z}

    charted = sorted((p for p, n in shared.items() if n >= 3), key=lambda p: (-shared[p], p))
    most = charted[0]
    def swing(pair):
        # The smaller of each side's widest year: both sides led clearly somewhere.
        margins = [x - z for x, z in per[pair].values() if x + z >= 3]
        return min(max(margins), -min(margins))

    turn = max((p for p in charted if len(set(leaders(p, 3).values())) == 2),
               key=lambda p: (swing(p), shared[p]))
    steady = next(p for p in charted if p != most and len(leaders(p, 3)) >= 3
                  and len(set(leaders(p, 3).values())) == 1)
    thin = next(p for p in charted if shared[p] == 10 and len(set(leaders(p, 1).values())) == 2
                and len(set(leaders(p, 3).values())) < 2)
    three = min(p for p, n in shared.items() if n == 3)
    pilots = sorted({pilot for entered in field.values() for pilot in entered})
    never = next((a, b) for a, b in combinations(pilots, 2) if (a, b) not in shared)
    return [
        ("turn", "The leader changes between two years of 3+ decided events", *turn),
        ("steady", "One leader in every year with 3+ decided events", *steady),
        ("3", "Three shared events", *three),
        (str(shared[most]), "The most shared events on record", *most),
        ("thin turn", "Ten shared events, the leader changes only on thin years", *thin),
        ("never", "A pair that never met", *never),
    ]


def main() -> None:
    from graph7ph import app

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=Path("data/graph"))
    args = parser.parse_args()

    app._head_to_head = wrap(app._head_to_head)
    kwargs = app.launch_kwargs()
    kwargs["css"] += _page_css()
    kwargs["js"] = (_PAGE_JS
                    .replace("__VARIANTS__", json.dumps(VARIANTS))
                    .replace("__EXAMPLES__", json.dumps(_examples(args.db))))
    app.build_app(args.db).launch(**kwargs)


if __name__ == "__main__":
    main()
