/* The landing page. Every number that it draws is one that the program gave of an invented file, put
   into invented.js by tools/build_site.py. */
(function () {
  "use strict";
  const told = window.STATSEYE_INVENTED, at = (id) => document.getElementById(id);
  const pct = (p) => `${Math.round(p * 100)}%`;
  const make = (name, attrs = {}, ...inside) => {
    const node = document.createElement(name);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    node.append(...inside);
    return node;
  };
  const head = (names) => make("thead", {}, make("tr", {}, ...names.map((n) => make("th", { scope: "col" }, n))));

  /* The game of the first screen ------------------------------------------------------------- */

  const home = at("home"), away = at("away"), read = at("read");
  for (const [list, now] of [[home, told.first[0]], [away, told.first[1]]])
    list.replaceChildren(...told.sides.map((s) => new Option(s, s, s === now, s === now)));

  function game() {
    const a = told.games[`${home.value} ${away.value}`];
    const by = (x) => `${x >= 0 ? a.home : a.away} by ${Math.max(1, Math.round(Math.abs(x)))}`;
    const usual = `Each dot is one of 100 ways the game may end, all as likely. The filled ones are the middle 80: from ${by(a.low)} to ${by(a.high)}.`;
    at("win").textContent = pct(a.win);
    at("lose").textContent = pct(a.lose);
    at("printed").textContent = [...told.notes, a.text].join("\n");
    at("typed").textContent = `${a.home} ${a.away}`;
    read.textContent = usual;
    StatsEye.spread(at("plot"), a, { read: (said) => { read.textContent = said ? `${said}.` : usual; } });
    return a;
  }
  /* A side cannot play itself: whoever was chosen takes the place of the other. */
  const last = {};
  const keep = () => { last.home = home.value; last.away = away.value; };
  for (const [list, other, name] of [[home, away, "home"], [away, home, "away"]])
    list.addEventListener("change", () => {
      if (list.value === other.value) other.value = last[name];
      keep();
      const a = game();
      at("said").textContent = `${a.home} at home win ${pct(a.win)}, ${a.away} win ${pct(a.lose)}.`;
    });
  keep();
  game();

  /* The season and the race -------------------------------------------------------------------- */

  const shades = [[0.5, "h6"], [0.35, "h5"], [0.2, "h4"], [0.1, "h3"], [0.05, "h2"], [0.005, "h1"], [0, "none"]];
  const place = (p) => make("td", { class: `cell ${shades.find(([least]) => p >= least)[1]}` },
    p === 0 ? "\u00b7" : p < 0.005 ? "<1" : String(Math.round(p * 100)));
  const nth = (n) => n + (["st", "nd", "rd"][n - 1] || "th");
  at("season").append(make("table", { class: "heat" },
    head(["Club", "Points", ...told.season.map((_, k) => nth(k + 1))]),
    make("tbody", {}, ...told.season.map((s) => make("tr", {},
      make("th", { scope: "row" }, s.name), make("td", {}, s.mean.toFixed(1)), ...s.places.map(place))))));

  at("race").append(make("table", {},
    head(["Rider", "Wins, of 100 races", "To win", "First three", "Out"]),
    make("tbody", {}, ...told.race.map((r) => make("tr", {},
      make("th", { scope: "row" }, r.name),
      make("td", { class: "left" }, make("div", { class: "hundred", "aria-hidden": "true" },
        ...Array.from({ length: r.dots }, () => make("i")))),
      make("td", {}, pct(r.win)),
      make("td", {}, pct(r.three)), make("td", { class: "soft" }, pct(r.out)))))));
})();
