/* The real games on the first page. They are those of the program itself, with the forecasts that were locked
   for its track record, and only those that have not begun when the page is read. */
(async function () {
  "use strict";
  const box = document.getElementById("next"), list = document.getElementById("next-games");
  const make = (name, attrs, ...inside) => {
    const node = document.createElement(name);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    node.append(...inside);
    return node;
  };
  const pct = (p) => (p < 0.005 ? "<1%" : p > 0.995 ? ">99%" : `${Math.round(p * 100)}%`);
  const when = (g) => (g.start ? new Date(g.start) : new Date(`${g.date}T12:00:00`));
  const said = (g) => when(g).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", ...(g.start ? { hour: "2-digit", minute: "2-digit" } : {}) });
  const read = async (path) => { const back = await fetch(path); if (!back.ok) throw new Error(path); return back.json(); };
  let told, leagues;
  try { [told, leagues] = await Promise.all([read("app/leagues/track.json"), read("app/leagues/leagues.json")]); } catch { return; }
  const title = Object.fromEntries(leagues.map((l) => [l.id, l.title]));
  const ahead = told.waiting.filter((g) => title[g.league] && when(g) > Date.now()).sort((a, b) => when(a) - when(b));
  /* The next ones, of several leagues. */
  const many = {}, some = ahead.filter((g) => (many[g.league] = (many[g.league] || 0) + 1) <= 2).slice(0, 6);
  if (!some.length) return;
  list.replaceChildren(...some.map((g) => {
    const bar = make("span", { class: "split", "aria-hidden": "true" });
    ["home", "even", "away"].forEach((k, i) => { const part = make("i", { class: k }); part.style.flex = `${g.chances[i]} 0 0`; if (g.chances[i] >= 0.005) bar.append(part); });
    const side = (name, p) => make("span", { class: p === Math.max(...g.chances) ? "side likely" : "side" }, make("b", {}, name), make("strong", {}, pct(p)));
    return make("li", {}, make("a", { href: `app/index.html#${encodeURIComponent(g.league)}` },
      make("small", {}, `${title[g.league]} · ${said(g)}`), side(g.home, g.chances[0]), side(g.away, g.chances[2]), bar,
      make("small", {}, g.chances[1] > 0.02 ? `Draw ${pct(g.chances[1])}` : "A draw is very unlikely")));
  }));
  document.getElementById("next-more").textContent = `${ahead.length.toLocaleString("en")} games of ${new Set(ahead.map((g) => g.league)).size} leagues are forecast. Each forecast is published before the game begins, and scored after it.`;
  box.hidden = false;
})();
