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

  /* One result, with the same draws for the remaining fixtures throughout. */
  const story = told.story;
  const scores = at("what-if").querySelectorAll("[data-score]");
  const dots = Array.from({ length: 100 }, () => make("i"));
  const original = story.outcomes["0-0"].refit;
  const share = (count) => `${(100 * count / story.played).toFixed(1)}%`;
  const titles = (count) => `${count.toLocaleString("en")} titles`;
  const change = (count) => count === 0 ? "No change"
    : `${count > 0 ? "+" : "−"}${titles(Math.abs(count))}`;
  const date = new Date(story.date).toLocaleDateString("en-GB", { dateStyle: "long", timeZone: "UTC" });
  at("fixture").textContent = `On ${date}, ${story.home} drew 0–0 at home to ${story.away} in our invented league. Change the score and see how often ${story.home} finish first.`;
  at("choose-score").textContent = `Result for ${story.home}`;
  at("club").textContent = story.home;
  at("original").textContent = titles(original);
  at("titles").append(...dots);

  function replay(score) {
    const { same, refit } = story.outcomes[score];
    for (const button of scores) button.setAttribute("aria-pressed", String(button.dataset.score === score));
    at("standings").textContent = change(same - original);
    at("learned").textContent = change(refit - same);
    at("title-chance").textContent = share(refit);
    at("other-chance").textContent = share(story.played - refit);
    const wins = Math.round(100 * refit / story.played);
    dots.forEach((dot, i) => dot.classList.toggle("champion", i < wins));
    at("title-count").textContent = `With ${story.remaining} games left, ${story.home} finish first in ${refit.toLocaleString("en")} of ${story.played.toLocaleString("en")} simulated seasons.`;
  }
  for (const button of scores) button.addEventListener("click", () => replay(button.dataset.score));
  replay("1-0");
  at("what-if").hidden = false;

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
    head(["Rider", "Wins, of 100 races", "To win"]),
    make("tbody", {}, ...told.race.map((r) => make("tr", {},
      make("th", { scope: "row" }, r.name),
      make("td", { class: "left" }, make("div", { class: "hundred", "aria-hidden": "true" },
        ...Array.from({ length: r.dots }, () => make("i")))),
      make("td", {}, pct(r.win)))))));
})();
