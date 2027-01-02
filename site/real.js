/* All leagues and all their forecasts on the first page. They are those of the program itself, written when the
   site was built. A game that has begun when the page is read is left out. */
(async function () {
  "use strict";
  const at = (id) => document.getElementById(id);
  const make = (name, attrs, ...inside) => {
    const node = document.createElement(name);
    for (const [k, v] of Object.entries(attrs || {})) if (k === "onclick") node.addEventListener("click", v); else if (v !== null) node.setAttribute(k, v);
    node.append(...inside.flat(Infinity).filter((x) => x !== null && x !== ""));
    return node;
  };
  const pct = (p) => (p > 0 && p < 0.005 ? "<1%" : p > 0.995 && p < 1 ? ">99%" : `${Math.round(p * 100)}%`);
  const plain = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ß/g, "ss").toLowerCase();
  const many = (n, one) => `${n.toLocaleString("en")} ${one}${n === 1 ? "" : "s"}`;
  let told;
  try { const back = await fetch("app/leagues/forecasts.json"); if (!back.ok) return; told = await back.json(); } catch { return; }

  const now = Date.now();
  const leagues = told.leagues.map((l) => Object.assign(l, { level: l.games.some((g) => g[4] > 0.02), games: l.games.map(([when, home, away, win, draw, lose, onward]) => {
    const timed = when.length > 10, time = new Date(timed ? when : `${when}T23:59:00`);
    return { league: l, when, date: when.slice(0, 10), time, timed, home, away, chances: [win, draw, lose], onward, seek: plain(`${home} ${away}`), day: time.toLocaleDateString("en-CA") };
  }).filter((g) => g.time > now).sort((a, b) => a.time - b.time) }));
  const total = leagues.reduce((n, l) => n + l.games.length, 0);
  const day = (g, long) => {
    const ahead = Math.round((new Date(`${g.day}T12:00:00`) - new Date(`${new Date().toLocaleDateString("en-CA")}T12:00:00`)) / 864e5);
    const date = g.time.toLocaleDateString("en-GB", { weekday: long ? "long" : "short", day: "numeric", month: long ? "long" : "short", ...(g.time.getFullYear() !== new Date().getFullYear() ? { year: "numeric" } : {}) });
    return ahead === 0 ? `Today, ${date}` : ahead === 1 ? `Tomorrow, ${date}` : date;
  };

  const link = (g) => `app/index.html#${[g.league.id, g.date, g.home, g.away].map(encodeURIComponent).join("/")}`;

  /* Games ------------------------------------------------------------------------------------- */
  const row = (g) => {
    const best = Math.max(...g.chances), cell = (p) => make("td", { class: p === best ? "best" : null }, pct(p));
    return make("tr", {}, make("td", { class: "at" }, g.timed ? g.time.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : ""),
      make("th", { scope: "row" }, make("a", { href: link(g) }, make("span", { class: g.chances[0] === best ? "best" : null }, g.home), make("span", { class: "versus" }, " against "), make("span", { class: g.chances[2] === best ? "best" : null }, g.away)),
        g.onward === undefined ? null : make("small", {}, `Goes through: ${g.onward >= 0.5 ? g.home : g.away} ${pct(Math.max(g.onward, 1 - g.onward))}`)),
      cell(g.chances[0]), g.league.level ? cell(g.chances[1]) : make("td", { class: "none" }, "–"), cell(g.chances[2]));
  };
  const games = (some, label, headed) => {
    const body = [];
    let last = "";
    for (const g of some) {
      if (headed && g.day !== last) body.push(make("tr", { class: "day" }, make("th", { colspan: "5", scope: "colgroup" }, day(g))));
      last = g.day;
      body.push(row(g));
    }
    return make("table", { class: "coming", "aria-label": label }, make("thead", {}, make("tr", {}, make("td", {}), make("td", {}), ...["Home", "Draw", "Away"].map((t) => make("th", { scope: "col" }, t)))), make("tbody", {}, body));
  };

  /* The next game of each league, at the top of the page. */
  const soon = () => {
    const next = leagues.filter((l) => l.games.length).map((l) => l.games[0]).sort((a, b) => a.time - b.time).slice(0, 4);
    if (!next.length) return;
    at("soon").append(make("h2", { id: "soon-title" }, "Next up"), make("ol", {}, next.map((g) => {
      const [win, draw, lose] = g.chances, parts = g.league.level ? [win, draw, lose] : [win, lose];
      const bar = make("span", { class: "split", "aria-hidden": "true" }, parts.map((p, i) => { const part = make("i", { class: i === 0 ? "one" : i === parts.length - 1 ? "two" : null }); part.style.flexGrow = String(p); return part; }));
      return make("li", {}, make("a", { href: link(g) },
        make("small", {}, `${g.league.title} · ${day(g).replace(/^(Today|Tomorrow),.*/, "$1")}${g.timed ? ` · ${g.time.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}` : ""}`),
        make("span", { class: "side" }, make("span", {}, g.home), make("b", {}, pct(win))), make("span", { class: "side" }, make("span", {}, g.away), make("b", {}, pct(lose))), bar,
        g.league.level ? make("small", {}, `Draw ${pct(draw)}`) : null));
    })));
    at("soon").hidden = false;
  };

  /* What came of the last games, whether it was told well or not. */
  const ended = () => {
    const p = told.played;
    if (!p) return;
    const title = new Map(leagues.map((l) => [l.id, l.title]));
    at("played-said").textContent = `Every game was forecast before it began. The likeliest result came in ${p.right} of ${many(p.games, "game")}. By its own chances, about ${Math.round(p.expected)} were to be expected.`;
    at("played").querySelector("ol").append(...p.latest.map(([id, when, home, away, win, draw, lose, one, two]) => {
      const came = one > two ? win : one === two ? draw : lose, hit = came === Math.max(win, draw, lose);
      const side = (name, goals, other) => make("span", { class: goals > other ? "side won" : "side" }, make("span", {}, name), make("b", {}, String(goals)));
      return make("li", {}, make("small", {}, `${title.get(id) || id} · ${new Date(when.length > 10 ? when : `${when}T12:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}`),
        side(home, one, two), side(away, two, one), make("small", { class: hit ? "hit" : null }, `${one === two ? "Draw" : `${one > two ? home : away} win`} was given ${pct(came)}`));
    }));
    at("played").hidden = false;
  };

  /* One league -------------------------------------------------------------------------------- */
  /* How the title race went: a line for each of the first three, and what was told on the day that is pointed at. */
  const drawn = (name, attrs, ...inside) => {
    const e = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
    e.append(...inside);
    return e;
  };
  const went = (l) => {
    if (!l.way) return null;
    const { days, sides } = l.way, W = 480, H = 128, top = 8, low = H - 8, last = days.length - 1;
    const at0 = Date.parse(days[0]), x = (i) => 4 + (W - 8) * (Date.parse(days[i]) - at0) / (Date.parse(days[last]) - at0), y = (p) => low - (low - top) * p;
    const date = (i) => new Date(`${days[i]}T12:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
    const mark = drawn("g", { class: "at" });
    const svg = drawn("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", "aria-hidden": "true" },
      ...[0, 0.5, 1].map((p) => drawn("path", { class: "line", d: `M0 ${y(p)}H${W}` })),
      ...sides.map(([, ...p], n) => drawn("path", { class: `side s${n}`, d: `M${p.map((v, i) => `${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join("L")}` })).reverse(), mark);
    const said = make("output", {}), slide = make("input", { type: "range", min: 0, max: last, step: 1, value: last, "aria-label": `Day of the title race, ${l.title}` });
    const show = (i) => {
      slide.value = String(i);
      const text = `${date(i)}: ${sides.map(([name, ...p]) => `${name} ${pct(p[i])}`).join(", ")}`;
      slide.setAttribute("aria-valuetext", text);
      said.replaceChildren(make("span", {}, i === last ? "Now" : date(i)), ...sides.map(([, ...p], n) => make("b", { class: `its s${n}` }, pct(p[i]))));
      mark.replaceChildren(drawn("path", { class: "rule", d: `M${x(i)} 0V${H}` }), ...sides.map(([, ...p], n) => drawn("path", { class: `dot s${n}`, d: `M${x(i)} ${y(p[i])}h0` })));
    };
    const plot = make("div", { class: "over" }, svg, ...["100%", "50%", "0%"].map((p) => make("span", { "aria-hidden": "true" }, p)), slide);
    slide.addEventListener("input", () => show(Number(slide.value)));
    plot.addEventListener("pointermove", (e) => {
      if (e.pointerType !== "mouse") return;
      const box = svg.getBoundingClientRect(), want = (e.clientX - box.left) / box.width * W;
      show(days.reduce((best, _, i) => (Math.abs(x(i) - want) < Math.abs(x(best) - want) ? i : best), 0));
    });
    plot.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") show(last); });
    show(last);
    return [make("h4", {}, "How the race went"), make("div", { class: "went" }, said, plot, make("div", { class: "ends-of", "aria-hidden": "true" }, make("span", {}, date(0)), make("span", {}, date(last))), make("p", {}, `The chance to ${l.goal?.went || "finish first"}, worked out again from only the results known on each day.${l.playoffs || l.bracket ? " Who wins it is hard to tell: over 22 past seasons such chances were only a little better than the same for every team." : ""}`))];
  };
  const race = (l) => {
    const some = l.bracket ? l.bracket.filter((t) => t[6] > 0).map((t) => [t[0], t[6]]) : l.playoffs ? l.playoffs.map((t) => [t[0], t[6]]) : l.season ? l.season.map((t) => [t[0], t[3]]).sort((a, b) => b[1] - a[1]) : l.cup;
    if (!some) return null;
    return [make("h4", {}, l.bracket && some[0][1] === 1 ? "Won the Super Bowl" : l.cup ? "Wins the cup" : l.goal?.race || "Finishes first"), make("ol", { class: "race-of" }, some.slice(0, 3).map(([name, p], n) => {
      const fill = make("i", { class: l.way ? `s${n}` : null });
      fill.style.width = `${p * 100}%`;
      return make("li", {}, make("span", {}, name), make("span", { class: "rail", "aria-hidden": "true" }, fill), make("b", {}, pct(p)));
    }))];
  };
  /* The next game on which the first place hangs most. */
  const stake = (l) => {
    for (const [when, home, away, side, win, draw, lose] of l.stakes || []) {
      const g = l.games.find((x) => x.when === when && x.home === home && x.away === away);
      if (!g) continue;
      const way = (name, p) => (p === null ? null : make("div", {}, make("dt", {}, name), make("dd", {}, pct(p))));
      return [make("h4", {}, "Matters most next"), make("a", { class: "stake", href: link(g) }, make("b", {}, `${home} \u2013 ${away}`), make("small", {}, `${day(g)} · Chance of ${side} ${l.goal?.stake || "to finish first"}`),
        make("dl", {}, way("with a win", win), way("with a draw", draw), way("with a defeat", lose)))];
    }
    return null;
  };
  /* Whose place in the play-offs is open, and who is sure of one. */
  const open = (l) => {
    if (!l.playoffs) return null;
    const by = [...l.playoffs].sort((a, b) => b[3] - a[3]), some = by.filter((t) => t[3] > 0.005 && t[3] < 0.995), sure = by.filter((t) => t[3] >= 0.995);
    return [make("h4", {}, "Makes the play-offs"), make("ol", { class: "race-of open" }, some.map(([name, , , p]) => {
      const fill = make("i", {});
      fill.style.width = `${p * 100}%`;
      return make("li", {}, make("span", {}, name), make("span", { class: "rail", "aria-hidden": "true" }, fill), make("b", {}, pct(p)));
    })), sure.length ? make("p", { class: "sure" }, `In, or as good as: ${sure.map((t) => t[0]).join(", ")}.`) : null];
  };
  const shaded = (p) => { const c = make("td", { class: p >= 0.5 ? "best" : p === 0 ? "none" : null }, p === 0 ? "·" : pct(p)); c.style.background = `rgba(61,155,255,${(0.5 * p).toFixed(3)})`; return c; };
  const conferences = (l) => make("div", {}, ["AFC", "NFC"].map((c) => make("table", { class: "standings", "aria-label": `${l.title}, ${c}` },
    make("thead", {}, make("tr", {}, ["", c, "Record", "Play-offs", "Division", "1st seed", "Title"].map((t) => make("th", { scope: "col" }, t)))),
    make("tbody", {}, l.playoffs.filter((t) => t[1] === c).sort((a, b) => b[3] - a[3] || b[4] - a[4] || b[5] - a[5] || b[6] - a[6]).map((t, i) => make("tr", {}, make("td", {}, String(i + 1)),
      make("th", { scope: "row" }, t[0]), make("td", {}, t[2]), t.slice(3).map(shaded)))))));
  const rounds = (l) => make("table", { class: "standings", "aria-label": `${l.title}, the play-offs` },
    make("thead", {}, make("tr", {}, ["", "Reaches", "Seed", "Last 8", "Last 4", "Final", "Title"].map((t) => make("th", { scope: "col" }, t)))),
    make("tbody", {}, l.bracket.map((t, i) => make("tr", {}, make("td", {}, String(i + 1)), make("th", { scope: "row" }, t[0]), make("td", {}, `${t[1]} ${t[2]}`), t.slice(3).map(shaded)))));
  const table = (l) => {
    if (l.bracket) return rounds(l);
    if (l.playoffs) return conferences(l);
    const wide = l.season[0].length > 4, heads = ["", "Side", "Now", "End", "1st", ...(wide ? ["Top 4", "Last 3"] : [])];
    return make("table", { class: "standings", "aria-label": `${l.title}, the table at the end` }, make("thead", {}, make("tr", {}, heads.map((t) => make("th", { scope: "col" }, t)))),
      make("tbody", {}, l.season.map((t, i) => make("tr", {}, make("td", {}, String(i + 1)), make("th", { scope: "row" }, t[0]), make("td", {}, String(t[1])), make("td", { class: "best" }, t[2].toFixed(1)),
        t.slice(3).map(shaded)))));
  };
  const opened = new Set();
  const more = (key, label, put) => {
    const inside = make("div", {}), button = make("button", { type: "button", class: "unfold" });
    const draw = () => {
      const on = opened.has(key);
      button.textContent = on ? "Show less" : label;
      button.setAttribute("aria-expanded", String(on));
      inside.replaceChildren(...[put(on)].filter(Boolean));
    };
    button.addEventListener("click", () => { if (opened.has(key)) opened.delete(key); else opened.add(key); draw(); });
    draw();
    return [inside, button];
  };
  const FIRST = 5;
  const card = (l, some) => make("section", { class: "league", id: `league-${l.id}`, "aria-labelledby": `name-${l.id}` },
    make("header", {}, make("div", {}, make("h3", { id: `name-${l.id}` }, l.title), make("small", {}, `${l.sport} · results through ${new Date(`${l.through}T12:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}`)),
      make("a", { href: `app/index.html#${encodeURIComponent(l.id)}`, "aria-label": `Explore ${l.title}` }, "Explore")),
    seek ? null : race(l), seek ? null : went(l), seek ? null : open(l), seek ? null : stake(l), seek || !(l.season || l.bracket) ? null : more(`table ${l.id}`, l.bracket ? "Whole bracket" : "Whole table", (on) => (on ? table(l) : null)),
    some.length ? [make("h4", {}, seek ? many(some.length, "game") : "Next games"),
      some.length > FIRST ? more(`games ${l.id}`, `All ${some.length} games`, (on) => games(on ? some : some.slice(0, FIRST), `${l.title}, games to come`, true)) : games(some, `${l.title}, games to come`, true)]
      : make("p", { class: "none" }, "No game is set at the moment."));

  /* One team in all its leagues. Whom somebody follows is kept in this browser only. */
  const KEPT = "statseye-team";
  const teams = new Map();
  for (const l of leagues) {
    const of = (name) => { if (!teams.has(name)) teams.set(name, { name, seek: plain(name), games: [], ends: [] }); return teams.get(name); };
    for (const g of l.games) { of(g.home).games.push(g); of(g.away).games.push(g); }
    for (const t of l.season || []) of(t[0]).ends.push([l, t]);
    for (const t of l.bracket || []) of(t[0]).ends.push([l, t]);
    for (const [name, p] of l.cup || []) if (p > 0) of(name).ends.push([l, p]);
  }
  for (const t of teams.values()) t.games.sort((a, b) => a.time - b.time);
  let followed = null;
  try { followed = localStorage.getItem(KEPT); } catch { /* It is asked again next time. */ }
  const follow = (name) => {
    followed = name;
    try { if (name) localStorage.setItem(KEPT, name); else localStorage.removeItem(KEPT); } catch { /* It lasts until the page is closed. */ }
    mine();
    draw();
  };
  const team = (t, own) => {
    const fact = (name, value) => make("div", {}, make("dt", {}, name), make("dd", {}, value));
    const heads = t.ends.map(([l, x]) => make("div", { class: "end" }, make("h4", {}, make("a", { href: `#league-${l.id}` }, l.title)),
      make("dl", {}, typeof x === "number" ? fact("Wins the cup", pct(x)) : l.bracket ? [fact("Seed", `${x[1]} ${x[2]}`), ...["Last 8", "Last 4", "Super Bowl", "Title"].map((name, n) => fact(name, pct(x[n + 3])))] : l.playoffs ? ["Record", "Play-offs", "Wins the division", "First seed", "Super Bowl"].map((name, n) => { const v = l.playoffs.find((r) => r[0] === t.name)[n + 2]; return fact(name, n ? pct(v) : v); }) : [fact("Points now", String(x[1])), fact("At the end", x[2].toFixed(1)), fact(l.goal?.race || "Finishes first", pct(x[3])),
        x[4] ? fact("Top 4", pct(x[4])) : null, x[5] ? fact("Last 3", pct(x[5])) : null])));
    const next = t.games.slice(0, 4), on = followed === t.name;
    return make("article", { class: "club", "aria-label": t.name },
      make("header", {}, make("h3", {}, t.name), make("button", { type: "button", class: "unfold", "aria-pressed": String(on), onclick: () => {
        follow(on ? null : t.name);
        const again = [...document.querySelectorAll(".club button")].find((x) => x.closest(".club").getAttribute("aria-label") === t.name);
        (again || at("board-seek")).focus();
      } }, on ? "Following" : "Follow")),
      heads.length ? make("div", { class: "ends" }, heads) : null,
      next.length ? make("ol", {}, next.map((g) => {
        const home = g.home === t.name, win = g.chances[home ? 0 : 2], rail = make("i", {});
        rail.style.width = `${win * 100}%`;
        return make("li", {}, make("a", { href: link(g) }, make("small", {}, `${day(g)} · ${g.league.title}`), make("span", {}, `${home ? "Home to" : "Away to"} ${home ? g.away : g.home}`),
          make("span", { class: "rail", "aria-hidden": "true" }, rail), make("b", {}, `${pct(win)} to win`)));
      })) : make("p", { class: "none" }, "No game is set at the moment."),
      own ? make("p", { class: "fine" }, "Your team is kept in this browser only.") : null);
  };
  const mine = () => {
    const t = teams.get(followed);
    at("mine").hidden = !t;
    at("mine").replaceChildren(...(t ? [team(t, true)] : []));
  };

  /* The page ---------------------------------------------------------------------------------- */
  let sport = "", seek = "", way = "league", days = 7;
  const list = at("board-list"), said = at("board-said");
  const draw = () => {
    const here = leagues.filter((l) => !sport || l.sport === sport).map((l) => [l, l.games.filter((g) => !seek || g.seek.includes(seek))]).filter(([, some]) => some.length || !seek);
    const n = here.reduce((sum, [, some]) => sum + some.length, 0);
    said.hidden = !seek && !sport;
    said.textContent = here.length ? `${many(n, "game")} in ${many(here.length, "league")}` : "No game to come has such a name.";
    /* While somebody types there are many. A few are told of in full. */
    const found = seek.length > 2 ? [...teams.values()].filter((t) => t.seek.includes(seek) && (!sport || t.games.some((g) => g.league.sport === sport) || t.ends.some(([l]) => l.sport === sport))) : [];
    at("board-teams").replaceChildren(...(found.length <= 3 ? found : found.filter((t) => t.seek === seek)).filter((t) => t.name !== followed).map((t) => team(t)));
    at("board-jump").replaceChildren(...(way === "league" && here.length > 1 ? here.map(([l]) => make("a", { href: `#league-${l.id}` }, l.title)) : []));
    list.className = way;
    if (way === "league") return list.replaceChildren(...here.map(([l, some]) => card(l, some)));
    const all = here.flatMap(([, some]) => some).sort((a, b) => a.time - b.time), dates = [...new Set(all.map((g) => g.day))];
    list.replaceChildren(...dates.slice(0, days).map((d) => {
      const today = all.filter((g) => g.day === d), of = [...new Set(today.map((g) => g.league))];
      return make("section", { class: "date" }, make("h3", {}, day(today[0], true)), make("div", { class: "parts" }, of.map((l) => make("div", { class: "league" },
        make("header", {}, make("h4", {}, make("a", { href: `app/index.html#${encodeURIComponent(l.id)}` }, l.title))), games(today.filter((g) => g.league === l), `${l.title}, ${day(today[0])}`, false)))));
    }), dates.length > days ? make("button", { type: "button", class: "unfold", onclick: () => { days += 14; draw(); } }, `Show later days (${dates.length - days} more)`) : "");
  };
  const choose = (box, some, get, set) => {
    const put = () => box.replaceChildren(...some.map(([value, name, count]) => make("button", { type: "button", "aria-pressed": String(get() === value), onclick: () => { set(value); put(); box.querySelector("[aria-pressed=true]").focus(); draw(); } }, name, count ? make("small", {}, ` ${count}`) : "")));
    put();
  };
  const sports = [...new Set(leagues.map((l) => l.sport))];
  choose(at("board-sports"), [["", "All", leagues.length], ...sports.map((s) => [s, s, leagues.filter((l) => l.sport === s).length])], () => sport, (v) => { sport = v; });
  choose(at("board-ways"), [["league", "By league"], ["day", "By day"]], () => way, (v) => { way = v; days = 7; });
  at("board-seek").addEventListener("input", (e) => { seek = plain(e.target.value.trim()); draw(); });
  at("board-made").textContent = `${many(total, "game")} and ${leagues.filter((l) => l.season || l.cup || l.bracket).length} seasons and cups in ${many(leagues.length, "league")}. Updated ${new Date(told.made).toLocaleString("en-GB", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" })}, in your time.`;
  draw();
  soon();
  ended();
  mine();
  at("forecasts").hidden = false;
})();
