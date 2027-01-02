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
    const usual = `The middle 80 outcomes range from ${by(a.low)} to ${by(a.high)}.`;
    for (const role of ["home", "away"]) {
      at(role + "-key").textContent = a[role];
      at(role + "-badge").setAttribute("href", "#" + a[role]);
    }
    at("share").style.width = 100 * a.win + "%";
    at("win").textContent = pct(a.win);
    at("lose").textContent = pct(a.lose);
    read.textContent = usual;
    StatsEye.spread(at("plot"), a, { read: (said) => { read.textContent = said ? `${said}.` : usual; } });
    return a;
  }
  let previous = game();
  function update() {
    previous = game();
    const { home, away, win, lose } = previous;
    at("said").textContent = `${home} at home win ${pct(win)}, ${away} win ${pct(lose)}.`;
  }
  for (const [list, other] of [[home, away], [away, home]]) {
    list.addEventListener("change", () => {
      if (list.value === other.value) other.value = previous[list.id];
      update();
    });
  }
  at("swap").addEventListener("click", () => {
    [home.value, away.value] = [away.value, home.value];
    update();
  });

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
  at("fixture").textContent = `${story.home} drew 0–0 against ${story.away} on ${date}. What would one more goal change?`;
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


  /* Grade three different result files against one saved set of predictions. */
  const round = told.round;
  const method = at("round-method");
  const states = document.querySelectorAll("[data-results]");
  const dateText = date => new Date(date + "T00:00Z").toLocaleDateString("en-GB", {
    timeZone: "UTC", day: "numeric", month: "long", year: "numeric"
  });
  at("round-day").textContent = dateText(round.games[0].date);
  at("round-cutoff").textContent =
    `${round.prior} earlier results through ${dateText(round.through)}.`;
  let selected = "partial";
  function review(state) {
    selected = state;
    const { scored, errors, statuses } = round.states[state];
    for (const button of states)
      button.setAttribute("aria-pressed", String(button.dataset.results === state));
    at("round-count").textContent = `${scored} of ${round.games.length} scored`;
    at("round-note").textContent = {
      pending: "Laurel are new to the league. Switch between Blend and the experimental Debut model to see how their first match changes.",
      partial: "Cinder’s game moved by a week. It stays unmatched. Eastfen have no score yet. Only Ashwick’s result counts.",
      final: "All three results match the original fixtures. A single round is too small to choose a model."
    }[state];
    at("round-error").textContent = scored
      ? `Half Brier error ${errors[method.value].toFixed(6)} · Lower is better`
      : "The error score appears after a result comes in.";
    at("round-fixtures").replaceChildren(...round.games.map((g, i) => {
      const ps = g.probabilities[method.value];
      const result = { scored: g.score, unmatched: "Check date", unplayed: "Unplayed" }[statuses[i]];
      return make("div", { class: "fixture" },
        make("div", {}, make("strong", {}, `${g.home} v ${g.away}`),
          make("b", { class: statuses[i] }, result)),
        make("div", { class: "odds", "aria-hidden": "true" },
          ...ps.map(p => make("i", { style: `flex:${p}` }))),
        make("div", { class: "chance" },
          ...["Home", "Draw", "Away"].map((label, j) =>
            make("span", {}, `${label} ${(100 * ps[j]).toFixed(1)}%`))));
    }));
  }
  for (const button of states) button.addEventListener("click", () => review(button.dataset.results));
  method.addEventListener("change", () => review(selected));
  review(selected);

  /* The season and the race -------------------------------------------------------------------- */

  const shades = [[0.5, "h6"], [0.35, "h5"], [0.2, "h4"], [0.1, "h3"], [0.05, "h2"], [0.005, "h1"], [0, "none"]];
  const place = (p) => make("td", { class: `cell ${shades.find(([least]) => p >= least)[1]}` },
    p === 0 ? "\u00b7" : p < 0.005 ? "<1" : String(Math.round(p * 100)));
  const nth = (n) => n + (["st", "nd", "rd"][n - 1] || "th");
  at("places").append(make("table", { class: "heat" },
    head(["Club", "Points", ...told.season.map((_, k) => nth(k + 1))]),
    make("tbody", {}, ...told.season.map((s) => make("tr", {},
      make("th", { scope: "row" }, s.name), make("td", {}, s.mean.toFixed(1)), ...s.places.map(place))))));

  at("riders").append(make("table", {},
    head(["Rider", "Win probability", "Win", "Top 3"]),
    make("tbody", {}, ...told.race.map((r) => make("tr", {},
      make("th", { scope: "row" }, r.name),
      make("td", {}, make("div", { class: "win-bar", "aria-hidden": "true" },
        make("i", { style: `width:${100 * r.win}%` }))),
      make("td", {}, pct(r.win)), make("td", {}, pct(r.three)))))));

  // Use real links so each example can be shared and the Back button works offline.
  const links = document.querySelectorAll(".modes a");
  function navigate() {
    const hash = location.hash.slice(1);
    const requested = at(hash);
    if (requested instanceof HTMLDetailsElement) {
      requested.open = true;
      requested.scrollIntoView({ block: "nearest" });
      return;
    }
    const view = requested?.classList.contains("panel") ? hash : "stage";
    for (const link of links) {
      const panel = at(link.hash.slice(1));
      panel.hidden = panel.id !== view;
      if (panel.hidden) link.removeAttribute("aria-current");
      else link.setAttribute("aria-current", "location");
    }
  }
  document.querySelector('a[href="#begin"]').addEventListener("click", () => {
    at("begin").open = true;
  });
  window.addEventListener("hashchange", navigate);
  navigate();
})();
