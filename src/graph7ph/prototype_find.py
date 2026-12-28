"""PROTOTYPE, not production: three cases for the Player leaderboard's finder.

Three variants of the "Find players" field on the existing Player leaderboard tab,
switchable with `?variant=now|a|b|c` and the floating bar at the foot of the page.
The question: how should the search read as a search (a frame, a magnifier)?
Throwaway: styles and one page script, nothing else in the app changes.
"""

_GLASS = (
    "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' "
    "fill='none' stroke='black' stroke-width='2.2' stroke-linecap='round'%3E%3Ccircle cx='11' "
    "cy='11' r='7'/%3E%3Cpath d='M20 20l-3.8-3.8'/%3E%3C/svg%3E\")"
)

CSS = """
/* ---- PROTOTYPE: the leaderboard finder ---- */
/* Shared by the three cases: a magnifier leads the field, the caret goes. */
html:is([data-find=a],[data-find=b],[data-find=c]) #find-players .icon-wrap { display: none; }
html:is([data-find=a],[data-find=b],[data-find=c]) #find-players .wrap-inner {
  box-sizing: border-box; align-items: center; gap: 0.6rem;
}
html:is([data-find=a],[data-find=b],[data-find=c]) #find-players .wrap-inner::before {
  content: ""; flex: none; width: 18px; height: 18px; background: currentColor;
  -webkit-mask: GLASS center / contain no-repeat; mask: GLASS center / contain no-repeat;
}
html:is([data-find=a],[data-find=b],[data-find=c]) #find-players input { outline: none; }
html:is([data-find=a],[data-find=b],[data-find=c]) #find-players input::placeholder {
  color: var(--text-dim); opacity: 1;
}
html:is([data-find=a],[data-find=b]) #find-players span[data-testid="block-info"] {
  position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%);
}
html:is([data-find=a],[data-find=b]) .gradio-container .control-panel:has(#find-players) {
  background: transparent; border: 0; padding: 0;
}
html:is([data-find=a],[data-find=b],[data-find=c]) .gradio-container #find-players {
  overflow: visible !important;
}

/* A. The framed field: the Community search's frame, at the head of the board. */
html[data-find=a] .gradio-container #find-players { flex: 0 1 40rem; max-width: 40rem; }
html[data-find=a] #find-players .container > .wrap {
  background: var(--surface); border-radius: 10px;
  box-shadow: inset 0 0 0 1.5px var(--accent);
}
html[data-find=a] #find-players .container > .wrap:focus-within {
  outline: 2px solid var(--accent); outline-offset: 2px;
}
html[data-find=a] #find-players .wrap-inner { min-height: 50px; padding: 4px 16px; color: var(--accent); }
html[data-find=a] #find-players input { font-size: 16px; color: var(--text); }

/* B. In the table's card: a quiet toolbar field under the captions. */
html[data-find=b] .gradio-container .control-panel:has(#find-players) { margin: 0.9rem 0 0.2rem; }
html[data-find=b] .gradio-container #find-players { flex: 0 1 24rem; max-width: 24rem; }
html[data-find=b] #find-players .container > .wrap {
  background: var(--surface-2); border: 1px solid var(--border); border-radius: 8px;
}
html[data-find=b] #find-players .container > .wrap:focus-within { border-color: var(--accent); }
html[data-find=b] #find-players .wrap-inner { min-height: 40px; padding: 2px 12px; color: var(--text-dim); }
html[data-find=b] #find-players input { font-size: 14px; color: var(--text); }

/* C. A bar that follows the table: label and a pill on one line, stuck to the top. */
html[data-find=c] .gradio-container { overflow: clip !important; }
html[data-find=c] .gradio-container .control-panel:has(#find-players) {
  position: sticky; top: 0; z-index: 30; padding: 0.6rem 1rem;
  box-shadow: 0 6px 14px -10px rgba(0, 0, 0, 0.45);
}
html[data-find=c] .gradio-container .control-panel .control-panel:has(#find-players) {
  position: static; padding: 0; margin: 0; border: 0; background: transparent; box-shadow: none;
}
html[data-find=c] #find-players .container {
  display: flex; flex-flow: row wrap; align-items: center; gap: 0.5rem 1rem;
}
html[data-find=c] #find-players span[data-testid="block-info"] { margin: 0; color: var(--text); }
html[data-find=c] #find-players .container > .wrap {
  flex: 1 1 16rem; background: var(--surface); border: 1.5px solid var(--text-dim);
  border-radius: 999px;
}
html[data-find=c] #find-players .container > .wrap:focus-within { border-color: var(--accent); }
html[data-find=c] #find-players .wrap-inner { min-height: 42px; padding: 2px 16px; color: var(--text); }
html[data-find=c] #find-players input { font-size: 15px; color: var(--text); }

/* The switcher: plainly not part of the design. */
#proto-bar {
  position: fixed; left: 50%; bottom: 14px; transform: translateX(-50%); z-index: 9999;
  display: flex; align-items: center; gap: 10px; padding: 6px 8px;
  background: #111; color: #fff; border-radius: 999px; font: 600 13px/1 system-ui, sans-serif;
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.4);
}
#proto-bar button {
  width: 30px; height: 30px; border: 0; border-radius: 50%; background: #333; color: #fff;
  font-size: 15px; cursor: pointer;
}
#proto-bar span { min-width: 15rem; text-align: center; }
""".replace("GLASS", _GLASS)

JS = """
() => {
  const names = {
    now: 'As it is now',
    a: 'A. Framed field',
    b: 'B. In the table card',
    c: 'C. Bar that follows the table',
  };
  const keys = Object.keys(names);
  const asked = new URLSearchParams(location.search).get('variant');
  const current = keys.includes(asked) ? asked : 'a';
  document.documentElement.dataset.find = current;
  const go = (step) => {
    const next = keys[(keys.indexOf(current) + step + keys.length) % keys.length];
    const params = new URLSearchParams(location.search);
    params.set('variant', next);
    location.search = params.toString();
  };
  const bar = document.createElement('div');
  bar.id = 'proto-bar';
  bar.innerHTML = '<button aria-label="Previous case">&#8592;</button><span></span>'
    + '<button aria-label="Next case">&#8594;</button>';
  bar.querySelector('span').textContent = names[current];
  const [back, on] = bar.querySelectorAll('button');
  back.onclick = () => go(-1);
  on.onclick = () => go(1);
  document.body.append(bar);
  document.addEventListener('keydown', (event) => {
    if (event.target.closest('input, textarea, [contenteditable]')) return;
    if (event.key === 'ArrowLeft') go(-1);
    if (event.key === 'ArrowRight') go(1);
  });
  if (current === 'b') {
    const place = () => {
      let panel = document.querySelector('#find-players')?.closest('.control-panel');
      while (panel?.parentElement?.closest('.control-panel')) {
        panel = panel.parentElement.closest('.control-panel');
      }
      const head = document.querySelector('.standings-card .titled')?.closest('.block');
      if (panel && head && head.nextElementSibling !== panel) head.after(panel);
    };
    place();
    new MutationObserver(place).observe(document.body, {childList: true, subtree: true});
  }
}
"""
