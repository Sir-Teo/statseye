/* The page of "statseye gui". It holds no number of its own: every one comes from the program, or from
   a recording of what the program said (window.STATSEYE_RECORDED, see tools/record_demo.py). The
   program answers from this computer or, where there is a window.STATSEYE_INSIDE, from within the
   page (see web/engine.js). Whatever comes from a file is put in as text and never as markup. */
(function () {
  "use strict";
  const recorded = window.STATSEYE_RECORDED || null, inside = window.STATSEYE_INSIDE || null;
  const main = document.getElementById("main"), where = document.getElementById("where");
  const status = document.getElementById("said");

  /* Building and saying ------------------------------------------------------------------ */

  function el(name, attrs, ...inside) {
    const node = document.createElement(name);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === undefined || v === null || v === false) continue;
      if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else if (k === "class") node.className = v;
      else if (k in node && typeof v !== "string") node[k] = v;
      else node.setAttribute(k, v);
    }
    node.append(...inside.flat(Infinity).filter((x) => x !== null && x !== undefined && x !== false));
    return node;
  }
  const MONTHS = "January February March April May June July August September October November December".split(" ");
  const day = (iso) => { const [y, m, d] = iso.split("-"); return `${+d} ${MONTHS[m - 1]} ${y}`; };
  const brief = (iso) => { const [y, m, d] = iso.split("-"); return `${+d} ${MONTHS[m - 1].slice(0, 3)} ${y}`; };
  const pct = (p) => (p > 0 && p < 0.005 ? "under 1%" : p < 1 && p >= 0.995 ? "over 99%" : `${Math.round(p * 100)}%`);
  const many = (n, one, more) => `${n.toLocaleString("en")} ${n === 1 ? one : more || one + "s"}`;
  const num = (x, places = 1) => { const s = Math.abs(x).toFixed(places); return x < 0 && +s ? "\u2212" + s : s; };
  const points = (x) => { const s = num(x); return x > 0 && +s ? "+" + s : s; };
  const unitOf = (f) => f.kind === "games" ? "game" : f.ranked_by ? "event" : "race";
  const listed = (some, word = "and") => (some.length < 2 ? some.join("") : `${some.slice(0, -1).join(", ")} ${word} ${some[some.length - 1]}`);
  const ordinal = (n) => n + (n % 100 > 10 && n % 100 < 14 ? "th" : ["th", "st", "nd", "rd"][n % 10] || "th");
  const plain = (text) => text.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const announce = (text) => { status.textContent = text; };
  /* Whoever goes by keyboard or by ear is brought to what has changed. What they left is gone. */
  const visit = (node) => { if (!node.matches("a,button,input,select")) node.tabIndex = -1; node.focus({ preventScroll: true }); };
  const reveal = (node) => { const box = node.getBoundingClientRect(); if (box.top < 16 || box.bottom > innerHeight) node.scrollIntoView({ block: "start" }); };
  const pause = (ms) => new Promise((go) => setTimeout(go, ms));

  /* The program, or the recording of it ---------------------------------------------------- */

  class Refused extends Error {
    constructor(told) { super(told.refused); this.told = told; }
  }
  const keyOf = (what, asked) => {
    const told = Object.keys(asked).sort().filter((k) => asked[k]).map((k) => `${k}=${asked[k]}`).join("&");
    return told ? `${what}?${told}` : what;
  };
  const query = (asked) => new URLSearchParams(Object.entries(asked).filter(([, v]) => v !== "" && v !== undefined)).toString();

  async function call(method, path, asked = {}, body, raw = false) {
    let back;
    if (inside) {
      try { back = await inside(method, path, asked, body); } catch (why) { throw new Refused({ refused: why.message }); }
      if (raw && back.status < 400) return back.text;
      const told = JSON.parse(back.text);
      if (back.status >= 400) throw new Refused(told);
      return told;
    }
    try {
      back = await fetch(`api/${path}?${query(asked)}`, { method, body, headers: method === "POST" ? { "X-StatsEye": "1" } : {} });
    } catch {
      throw new Refused({ refused: "StatsEye does not answer. If it was stopped, start it again with: statseye gui" });
    }
    if (raw && back.ok) return back.text();
    const told = await back.json();
    if (back.status >= 400) throw new Refused(told);
    return told;
  }

  const live = {
    start: () => call("GET", "start"),
    open: (file) => call("POST", "open", { name: encodeURIComponent(file.name) }, file),
    again: (held, names, way) => call("POST", "again", { held, names: JSON.stringify(names), way }),
    confirmBlanks: (held) => call("POST", "again", { held, blank_as_dnf: "1" }),
    sample: (name) => call("POST", "sample", { name }),
    practice: () => call("GET", "practice"),
    known: (file, what, body) => call("POST", "known", { file, what }, body),
    file: (file) => call("GET", "file", { file }),
    work: (file) => call("GET", "work", { file }),
    round: asked => call("POST", "round", asked, undefined, true),
    scoreRounds: (file, body) => call("POST", "score-rounds", { file }, body),
    learn: (file, what, { about, sport, draws }) => call("POST", "learn", { file, what, about, sport, draws }),
    stop: (file, job) => call("POST", "stop", { file, job }),
    ask: (file, what, asked) => call("GET", `ask/${what}`, { ...asked, file }),
    explore: (method, asked) => call(method, "explore", asked),
  };
  const kept = recorded && {
    start: async () => ({ ...recorded.start, first: null }),
    sample: async (name) => recorded.files[name].file,
    work: async (file) => recorded.files[file].work,
    learn: async () => ({}),
    stop: async (file) => recorded.files[file].work,
    ask: async (file, what, asked) => {
      const told = recorded.files[file].answers[keyOf(what, asked)];
      if (!told) {
        /* What the program itself refuses is refused in its words. */
        const lost = what === "game" ? [asked.home, asked.away].filter((n) => !recorded.files[file].file.names.includes(n)) : [];
        throw new Refused({ refused: what === "game" && asked.home === asked.away ? "A side cannot meet itself. Name two."
          : lost.length ? `Not in the file: ${lost.join(", ")}.` : "This was not recorded. The installed program answers it." });
      }
      if (Array.isArray(told)) {
        const [index, ...values] = told;
        const game = Object.fromEntries(recorded.game_keys[index].map((k, i) => [k, values[i]]));
        return { ...recorded.files[file].game_defaults, ...game };
      }
      if (told.rival_keys) {
        const { rival_keys: keys, rivals, ...answer } = told;
        return { ...answer, rivals: rivals.map(row => row === null ? null :
          Object.fromEntries(keys.map((k, i) => [k, row[i]]))) };
      }
      if (told.event_keys) {
        const { event_keys: keys, events, ...report } = told;
        return { ...report, events: events.map(row => Object.fromEntries(keys.map((k, i) => [k, row[i]]))) };
      }
      return told.refused ? Promise.reject(new Refused(told)) : told;
    },
  };
  const program = recorded ? kept : live;

  /* What is open ---------------------------------------------------------------------------- */

  let begin = null, open = null, turn = 0, dropped = null, ready = false;   /* Whether the program has answered of a file. */
  const saved = (name, text, kind) => {
    const link = el("a", { href: URL.createObjectURL(new Blob([text], { type: kind })), download: name });
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  };
  const cell = (x) => {
    let s = x === null || x === undefined ? "" : String(x);
    if (typeof x === "string" && /^[=+\-@\t\r]/.test(s)) s = "'" + s;   /* Or a spreadsheet would run it. */
    return /[",\r\n]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s;
  };
  const csv = (rows) => rows.map((r) => r.map(cell).join(",")).join("\r\n") + "\r\n";

  function share(name, text, rows, source = "") {
    const done = el("span", { role: "status" });
    const f = open.found, over = f.kind === "races" ? many(f.over, unitOf(f)) : `${many(f.over, "game")} with a score`;
    const scope = f.by_competition ? "in this competition" : "in the file";
    const origin = source || `${over} ${scope}, the last on ${day(f.to)}`;
    const from = `From ${f.name} (${origin}). Told by StatsEye.${open.warning ? ` ${open.warning}` : ""}`;
    return el("div", { class: "share" },
      el("button", { type: "button", onclick: async () => {
        const whole = `${text}\n${from}\n`;
        try { await navigator.clipboard.writeText(whole); done.textContent = "Copied."; }
        catch {
          const box = el("textarea", { class: "hidden" });
          box.value = whole; document.body.append(box); box.select();
          done.textContent = document.execCommand("copy") ? "Copied." : "The browser does not allow copying. Download the CSV instead.";
          box.remove();
        }
      } }, "Copy as text"),
      el("button", { type: "button", onclick: () => { saved(`${name.slice(0, 80)}.csv`, "\ufeff" + csv(rows), "text/csv"); done.textContent = "Saved."; } }, "Download CSV"),
      done);
  }

  function warning(told, work, about) {
    const selected = work === "rest" ? told.about : about;
    if (told.winner_order) {
      const { position, wins, draws } = told.winner_order;
      const side = position === "home" ? "first" : "second";
      const results = draws ? `all ${many(wins, "decisive game")}. There ${draws === 1 ? "was" : "were"} also ${many(draws, "draw")}` : "every game";
      return `Including training, the ${side} side won ${results}. Check whether the file lists sides by result. If it does, the order gives away the winner. Use the pre-match order and keep each score with its side.`;
    }
    if (told.rough) return `Only ${many(told.rough, "game")}${selected ? ` in ${selected}` : ""}. With fewer than 20 results, StatsEye uses starting settings. Treat this forecast as a rough estimate.`;
    if (work === "who" && !selected && open.found.competitions.length > 1)
      return "This forecast combines competitions. Choose a single competition if the rules differ, for example if only some games can end in a draw.";
    return "";
  }

  function refusal(why, again) {
    if (!(why instanceof Refused)) { console.error(why); why = new Refused({ refused: `This went wrong on the page: ${why.message}` }); }
    announce(why.message);
    return el("div", { class: "refused" }, el("p", {}, why.message), again && el("p", { class: "gap" }, again));
  }

  /* A table scrolls in a box of its own, whose edge fades while there is more behind it. */
  const wide = new ResizeObserver((some) => some.forEach((x) => edge(x.target.closest(".scroll"))));
  const edge = (box) => box && box.classList.toggle("more", box.scrollWidth - box.clientWidth - box.scrollLeft > 3);
  const scroll = (label, ...inside) => {
    const box = el("div", { class: "scroll", tabindex: "0", role: "region", "aria-label": label, onscroll: () => edge(box) }, ...inside);
    wide.observe(box);
    for (const x of box.children) wide.observe(x);
    return box;
  };
  const head = (...names) => el("thead", {}, el("tr", {}, names.flat().filter(Boolean).map((n) => (typeof n === "string" ? el("th", { scope: "col" }, n) : n))));
  const left = (text) => el("th", { scope: "col", class: "name" }, text);

  /* The start ------------------------------------------------------------------------------- */

  const pictograms = {
    league: "M7 3h10v5a5 5 0 0 1-10 0zM7 5H3v2a5 5 0 0 0 5 5m9-7h4v2a5 5 0 0 1-5 5m-4 1v5m-5 3h10m-8 0v-3h6v3",
    season: "M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2m2-2v4m10-4v4M3 10h18M8 15l3 3 5-5",
    races: "M8 17a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0zm15 0a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0zm-11 0v-4l-4-2 4-5 3 4h4m-2-6a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0",
    singles: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M5 7a9 9 0 0 1 0 10m14 0a9 9 0 0 1 0-10",
    archery: "M20 11a8.5 8.5 0 1 1-7-7m3 8a4.5 4.5 0 1 1-5-4m0 5L21 3m-4 0v4h4",
    swimming: "M2 14q2.5 3 5 0 2.5 3 5 0 2.5 3 5 0 2.5 3 5 0M2 19q2.5 3 5 0 2.5 3 5 0 2.5 3 5 0 2.5 3 5 0M7 11l4-3-4-3 6-2m6 5a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
    climbing: "M2 20l9-16 5 9 2-3 5 10zM7 11l3 2 2-2 2 1",
    golf: "M10 18V3l10 4-10 4M6 15c-6 1-5 6 4 6s10-5 4-6",
    running: "M18 4a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0M5 10l3-3h5l3 4h5m-8-4-3 6 5 2-2 6M8 16l-2 3H2",
    futsal: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 8l4 3-1.5 5h-5L8 11zM12 8V3m4 8 4-2m-5.5 7 2.5 3.5m-7.5-3.5L7 19.5M8 11 4 9",
    upload: "M12 15V3m-5 5 5-5 5 5M3 14v4q0 2 2 2h14q2 0 2-2v-4",
  };

  function icon(name) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", pictograms[name] || pictograms.league);
    svg.append(path);
    return svg;
  }

  function importBox(note) {
    const input = el("input", { type: "file", accept: ".csv,.txt,.tsv,text/csv", onchange: () => {
      const file = input.files[0];
      input.value = "";  // Allow the same file to be chosen again after a correction.
      if (file) openFile(file, note);
    } });
    /* Cells copied from a spreadsheet come with tabs between them, which the reader knows. */
    const cells = el("textarea", { id: "paste", rows: "6", autocomplete: "off", autocapitalize: "off", spellcheck: "false", wrap: "off",
      placeholder: "date\thome\taway\thome_score\taway_score" });
    const paste = el("details", { class: "paste" }, el("summary", {}, "Or paste from a spreadsheet"),
      el("label", { for: "paste", class: "small" }, "Copy the cells with their column names, then paste them here."), cells,
      el("button", { type: "button", onclick: () => (cells.value.trim() ? openFile(new File([cells.value], "Pasted results"), note) : visit(cells)) }, "Use these results"));
    const drop = el("section", { class: "drop" }, icon("upload"),
      el("div", {}, el("h2", {}, "Drop a file anywhere on this page"),
        el("p", { class: "small" }, inside ? "It is read in your browser and sent nowhere." : "Your file stays on this computer.")),
      el("label", { class: "file" }, "Choose a file", input), paste);
    drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
    drop.addEventListener("dragleave", () => drop.classList.remove("over"));
    drop.addEventListener("drop", (e) => {
      drop.classList.remove("over");   /* The page itself takes the file, wherever it is let go. */
    });
    dropped = (file) => openFile(file, note);
    return el("details", { class: "guide" }, el("summary", {}, "Use a spreadsheet or CSV file"), drop);
  }

  /* Real leagues, where the page was built with some. Each is a file beside this page. */
  function realLeagues(note) {
    const some = begin.leagues || [];
    if (!some.length) return null;
    /* Sports with a single league share a heading, so that none stands alone in a row. */
    const OTHERS = "Other sports", sports = [...new Set(some.map((l) => l.sport))], lone = some.filter((l) => some.filter((m) => m.sport === l.sport).length === 1);
    const kinds = lone.length < 2 ? sports.map((s) => [s, some.filter((l) => l.sport === s)])
      : [...sports.filter((s) => !lone.some((l) => l.sport === s)).map((s) => [s, some.filter((l) => l.sport === s)]), [OTHERS, lone]];
    return [el("h2", { class: "sample-heading" }, "Pick a league"),
      ...kinds.flatMap(([title, leagues]) => [el("h3", { class: "sport" }, title),
        el("ul", { class: "picks leagues", "aria-label": `${title} leagues` }, leagues.map((l) => el("li", {},
          el("button", { type: "button", onclick: () => openLeague(l, note) }, el("b", {}, l.title),
            el("span", {}, `${title === OTHERS ? `${l.sport} · ` : ""}Results through ${brief(l.through)}`)))))]),
      el("p", { class: "small gap" }, `Scores from ${listed([...new Set(some.map((l) => `${l.source} (${l.license})`))])}.`)];
  }
  /* A link to one game of a league: its day and the two sides after the league, each put as a part of an address. */
  const gameOf = (wish) => {
    try {
      const [id, date, home, away] = wish.split("/").map(decodeURIComponent);
      const league = away && begin.leagues?.find((l) => l.id === id);
      return league ? { league, game: { date, home, away, link: wish } } : null;
    } catch { return null; }
  };
  async function openLeague(l, note, first, wanted) {
    const mine = ++turn;
    reading(note, l.title);
    try {
      const back = await fetch(`leagues/${l.id}.csv`);
      if (!back.ok) throw new Refused({ refused: `${l.title} could not be loaded. Reload the page and try again.` });
      const told = await program.open(new File([await back.blob()], l.title));
      /* What everybody would wait for was learned when the site was built. Without it, it is learned here. */
      await Promise.all(l.learned.map(async (what) => {
        try {
          const kept = await fetch(`leagues/${l.id}-${what}.bin`);
          if (kept.ok) await program.known(told.file, what, await kept.blob());
        } catch (why) { console.warn(why); }
      }));
      if (mine === turn) show({ ...told, real: l, wanted }, first);
    } catch (why) { if (mine === turn) toldLeague(note, why); }
  }
  const toldLeague = (note, why) => told(note, why instanceof Refused ? why : new Refused({ refused: "The league could not be loaded. Check your connection and try again." }));

  /* A league that is typed in. It is kept in this browser only, and read as any file is. */
  const KEPT = "statseye-league", typedIn = () => {
    try {
      const was = JSON.parse(localStorage.getItem(KEPT));
      const games = was.games.filter((g) => ["date", "home", "away", "one", "two"].every((k) => typeof g[k] === "string"));
      return { name: String(was.name), games, decided: was.decided === true };
    } catch { return { name: "My league", games: [] }; }
  };
  const keepLeague = (kept) => { try { localStorage.setItem(KEPT, JSON.stringify(kept)); return true; } catch { return false; } };

  /* A whole league in a link. It stands after the #, which a browser never sends to a server. */
  const LINKED = "league=", MOST_LINKED = 2000, through = (bytes, how) => new Response(new Blob([bytes]).stream().pipeThrough(how));
  async function leagueLink(kept) {
    const sides = [...new Set(kept.games.flatMap((g) => [g.home, g.away]))], at = new Map(sides.map((s, i) => [s, i]));
    const told = JSON.stringify([1, kept.name, kept.decided ? 1 : 0, sides, kept.games.map((g) => [g.date, at.get(g.home), at.get(g.away), g.one, g.two])]);
    return `${location.origin}${location.pathname}#${LINKED}${await packed(told)}`;
  }
  async function packed(text) {
    const small = new Uint8Array(await through(text, new CompressionStream("deflate-raw")).arrayBuffer());
    let raw = "";
    for (const b of small) raw += String.fromCharCode(b);
    return btoa(raw).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
  }
  async function unpacked(text) {
    const bytes = Uint8Array.from(atob(text.replaceAll("-", "+").replaceAll("_", "/")), (c) => c.charCodeAt(0));
    const reader = through(bytes, new DecompressionStream("deflate-raw")).body.getReader(), parts = [];
    for (let size = 0, part; !(part = await reader.read()).done; parts.push(part.value)) {
      if ((size += part.value.length) > 1e6) { reader.cancel(); throw new Error("too long"); }
    }
    return JSON.parse(await new Blob(parts).text());
  }
  /* Anybody can write such a link, so only what the form itself could hold is taken from it. */
  async function linkedLeague(text) {
    const [kind, name, decided, sides, games] = await unpacked(text);
    const word = (x) => typeof x === "string" && x.trim() !== "" && x.length <= 60 && !/[\u0000-\u001f]/.test(x);
    const day = (x) => /^\d{4}-\d\d-\d\d$/.test(x) && !Number.isNaN(Date.parse(x)), number = (x) => typeof x === "string" && /^\d{0,4}$/.test(x);
    if (kind !== 1 || typeof name !== "string" || name.length > 60 || !sides.every(word) || games.length > MOST_LINKED) throw new Error("not a league");
    return { name: name.replace(/[\u0000-\u001f]/g, " "), decided: decided === 1, games: games.map(([date, home, away, one, two]) => {
      if (!day(date) || ![home, away].every((i) => Number.isInteger(i) && sides[i]) || home === away || !number(one) || !number(two) || (one === "") !== (two === "")) throw new Error("not a game");
      return { date, home: sides[home], away: sides[away], one, two };
    }) };
  }
  async function openLinked(packed) {
    showStart(null, true);
    const note = main.querySelector(".note");
    let kept;
    try { kept = await linkedLeague(packed); }
    catch { return told(note, new Refused({ refused: "This link is broken or cut short. Ask for it again." })); }
    const own = typedIn(), same = JSON.stringify([own.name, own.games]) === JSON.stringify([kept.name, kept.games]);
    return openTyped(kept, note, same ? null : packed);
  }
  const isoDay = (ahead = 0) => { const d = new Date(Date.now() + ahead * 864e5); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); };
  const scored = (g) => g.one !== "" && g.two !== "";

  function showLeague(why) {
    open = null; turn++; dropped = null;
    address("mine");
    document.title = "Your league, StatsEye";
    where.replaceChildren(el("button", { type: "button", class: "plain", onclick: () => showStart() }, "Back to the start"));
    const kept = typedIn(), note = el("div", { class: "note" }), list = el("ul", { class: "typed", "aria-label": "Games" });
    const lack = el("p", { class: "small", role: "status" }), names = el("datalist", { id: "typed-names" });
    const go = el("button", { type: "button", class: "main", onclick: () => openTyped(kept, note) }, "See forecasts");
    const keep = () => {
      const over = kept.games.filter(scored), won = over.some((g) => +g.one !== +g.two);
      if (over.some((g) => +g.one === +g.two)) kept.decided = false;   /* One did end level. */
      always.checked = kept.decided === true;
      const held = keepLeague(kept), more = Math.max(0, 2 - over.length);
      go.disabled = more > 0 || !won;
      lack.textContent = (more ? `Add ${many(more, over.length ? "more result" : "result")} to get a forecast.` : !won ? "Add a result with a winner to get a forecast."
        : `${many(over.length, "result")}. ${over.length < 20 ? "A rough forecast for now. It gets better with more." : ""}`)
        + (held ? "" : " This browser does not keep the scores. Save a copy before you leave.");
      names.replaceChildren(...sides().map((n) => el("option", { value: n })));
      tools.hidden = !kept.games.length;
    };
    const sides = () => [...new Set(kept.games.flatMap((g) => [g.home, g.away]))].sort();
    /* The same side however it was typed this time. */
    const same = (name) => { const n = name.trim().replace(/\s+/g, " "); return sides().find((s) => plain(s) === plain(n)) || n; };
    const box = (label, more) => el("input", { type: "text", "aria-label": label, autocomplete: "off", ...more });
    const score = (label, more) => box(label, { class: "score", inputmode: "numeric", maxlength: "4", placeholder: "–", ...more });
    const number = (input) => { input.value = input.value.replace(/\D/g, ""); return input.value; };

    const row = (g) => {
      const when = el("small", {}), put = () => { when.textContent = scored(g) ? brief(g.date) : `${brief(g.date)}, to come`; };
      const change = (key) => (e) => {
        g[key] = number(e.target);
        if (scored(g) && g.date > isoDay()) g.date = isoDay();   /* It was played sooner than was written. */
        put(); keep();
      };
      const vs = `${g.home} against ${g.away}`;
      const item = el("li", {}, el("b", {}, g.home),
        score(`${g.home}, score in ${vs}`, { value: g.one, oninput: change("one") }), score(`${g.away}, score in ${vs}`, { value: g.two, oninput: change("two") }),
        el("b", {}, g.away), when,
        el("button", { type: "button", class: "plain", "aria-label": `Remove ${vs}`, onclick: () => { kept.games.splice(kept.games.indexOf(g), 1); item.remove(); keep(); visit(home); } }, "Remove"));
      put();
      return item;
    };
    const home = box("Home side or player", { id: "typed-home", list: "typed-names", placeholder: "Home", maxlength: "60", autocapitalize: "words" });
    const away = box("Away side or player", { id: "typed-away", list: "typed-names", placeholder: "Away", maxlength: "60", autocapitalize: "words" });
    const one = score("Home score"), two = score("Away score"), date = el("input", { type: "date", id: "typed-date", value: isoDay(), required: true });
    const form = el("form", { class: "add", onsubmit: (e) => {
      e.preventDefault();
      const g = { date: date.value || isoDay(), home: same(home.value), away: same(away.value), one: number(one), two: number(two) };
      const wrong = !g.home ? [home, "Name the home side."] : !g.away ? [away, "Name the away side."]
        : plain(g.home) === plain(g.away) ? [away, "A side cannot play itself. Name two."]
        : (g.one === "") !== (g.two === "") ? [g.one === "" ? one : two, "Enter both scores, or leave both empty for a game to come."] : null;
      if (wrong) { note.replaceChildren(refusal(new Refused({ refused: wrong[1] }))); return visit(wrong[0]); }
      if (!scored(g) && g.date <= isoDay()) g.date = isoDay(1);
      if (scored(g) && g.date > isoDay()) g.date = isoDay();
      note.replaceChildren();
      kept.games.push(g);
      list.prepend(row(g));
      keep();
      announce(`Added ${g.home} against ${g.away}.`);
      for (const x of [home, away, one, two]) x.value = "";
      visit(home);
    } },
    home, away, one, two,
    el("label", { class: "small", for: "typed-date" }, "Played on ", date),
    el("button", { type: "submit" }, "Add game"));
    const again = el("button", { type: "button", class: "plain", onclick: () => {
      if (again.dataset.sure) { kept.games = []; kept.name = "My league"; kept.decided = false; keep(); return showLeague(); }
      again.dataset.sure = "1"; again.textContent = "Remove all games? Press again to confirm";
    } }, "Start over");
    const done = el("span", { role: "status" });
    const send = el("button", { type: "button", onclick: async () => {
      const url = await leagueLink(kept), title = kept.name.trim() || "My league";
      if (navigator.share && matchMedia("(pointer: coarse)").matches) {
        try { await navigator.share({ title, url }); return; } catch (why) { if (why.name === "AbortError") return; }
      }
      try { await navigator.clipboard.writeText(url); done.textContent = "Link copied. Whoever opens it sees these scores and forecasts."; }
      catch { done.replaceChildren(el("input", { type: "text", readonly: true, value: url, "aria-label": "Link to this league", onfocus: (e) => e.target.select() })); }
    } }, "Share a link");
    const tools = el("div", { class: "share" },
      inside && window.CompressionStream ? [send, done] : null,
      el("button", { type: "button", onclick: () => saved("my-league.csv", typedText(kept), "text/csv") }, "Save a copy"), again);
    const always = el("input", { type: "checkbox", id: "typed-decided", onchange: (e) => {
      const level = kept.games.find((g) => scored(g) && +g.one === +g.two);
      kept.decided = e.target.checked && !level;
      note.replaceChildren(e.target.checked && level ? refusal(new Refused({ refused: `${level.home} against ${level.away} ended level, so a draw can happen.` })) : "");
      keep();
    } });
    const called = el("input", { type: "text", id: "typed-name", value: kept.name, maxlength: "60", autocomplete: "off", oninput: (e) => { kept.name = e.target.value; keep(); } });
    const top = el("div", { class: "start" }, el("h1", {}, "Your league"),
      el("p", { class: "lead" }, "Add a few scores. Leave the score empty for games still to come."));
    list.append(...kept.games.map(row).reverse());
    main.replaceChildren(top, el("div", { class: "field" }, el("label", { for: "typed-name" }, "Name"), called),
      el("label", { class: "tick", for: "typed-decided" }, always, "Every game has a winner, as in basketball"), form, names, note,
      el("div", { class: "ready" }, go, lack), list, tools,
      el("p", { class: "small gap" }, "Your scores are kept in this browser only. Clearing its data removes them, so save a copy now and then."));
    keep();
    scrollTo(0, 0);
    if (why) told(note, why); else visit(kept.games.length ? top.firstChild : home);
  }
  /* It is one season, also where it goes on over New Year. */
  function typedText(kept) {
    const quoted = (x) => `"${String(x).replaceAll('"', '""')}"`;
    const rows = kept.games.map((g, n) => [g.date, g.home, g.away, scored(g) ? g.one : "", scored(g) ? g.two : "", n + 1, kept.decided ? 1 : 0, "This season"])
      .sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : a[5] - b[5]));
    return [["date", "home", "away", "home_score", "away_score", "game_id", "decided", "season"], ...rows].map((r) => r.map(quoted).join(",")).join("\r\n") + "\r\n";
  }
  async function openTyped(kept, note, linked) {
    const mine = ++turn, name = kept.name.trim() || "My league";
    reading(note, name);
    try { const back = await program.open(new File([typedText(kept)], name)); if (mine === turn) show({ ...back, typed: true, linked: linked && { packed: linked, kept } }); }
    catch (why) { if (mine === turn) told(note, why); }
  }

  function showStart(why, first) {
    open = null; turn++; dropped = null;
    address("");
    document.title = "StatsEye";
    where.replaceChildren(el("span", { class: "mode" }, recorded ? "Offline demo" : inside ? "Running in your browser" : "Running locally"));
    const top = el("div", { class: "start" },
      el("h1", {}, "Who’s likely to win?"),
      el("p", { class: "lead" }, recorded
        ? "Choose a fictional competition to explore its recorded forecasts."
        : begin.leagues ? "Pick a league, or add your own scores." : "Add your own scores to see who is likely to win."));
    const note = el("div", { class: "note" });
    const picks = el("ul", { class: "picks", "aria-label": "Sample competitions" },
      begin.samples.map((s) => el("li", {}, el("button", { type: "button", onclick: () => openSample(s.id, note) },
        icon(s.id), el("b", {}, s.title), el("span", {}, s.what), el("i", { "aria-hidden": "true" }, "→")))));
    main.replaceChildren(top, note);
    const own = !recorded && typedIn().games.length, real = !recorded && realLeagues(note);
    const soon = el("section", { class: "soon", hidden: true });
    if (real) { main.append(soon); comingNext(soon, note); }
    if (real) main.append(el("div", { class: "doors" },
      el("button", { type: "button", onclick: () => showPicks() }, el("b", {}, "You against StatsEye"), el("span", {}, "Call the coming games and see who knows better")),
      el("button", { type: "button", onclick: () => showRecord() }, el("b", {}, "Track record"), el("span", {}, "What was said before each game, and what came"))));
    if (!recorded) main.append(...[real].flat(Infinity).filter(Boolean),
      el("section", { class: "mine" }, el("div", {}, el("h2", {}, "Your own league"),
        el("p", { class: "small" }, own ? `${many(own, "game")} kept in this browser.` : "Friends, a club or a school. Type in a few scores, no file needed.")),
        el("button", { type: "button", class: "main", onclick: () => showLeague() }, own ? `Open ${typedIn().name.trim() || "My league"}` : "Add scores")),
      importBox(note),
      el("div", { class: "try-round" },
        el("p", {}, el("b", {}, "Track rounds"), " · Save forecasts before play and check them against the results."),
        el("button", { type: "button", class: "plain", onclick: () => openPractice(note) }, "Try a practice round")));
    if (real) main.append(el("details", { class: "guide" }, el("summary", {}, "Try a fictional competition"), picks));
    else main.append(recorded ? "" : el("h2", { class: "sample-heading" }, "Try a fictional competition"), picks);
    main.append(columns(), explorer());
    scrollTo(0, 0);
    if (why) told(note, why);
    else if (!first) visit(top.firstChild);
  }

  /* The track record ------------------------------------------------------------------------------- */

  let track = null;
  const loadTrack = async () => (track ||= await (async () => {
    const back = await fetch("leagues/track.json");
    if (!back.ok) throw new Error("no record");
    return back.json();
  })());
  const gameKey = (g) => `${g.league}|${g.id}`;
  const leagueTitle = (id) => (begin.leagues.find((l) => l.id === id) || { title: id }).title;
  const notBegun = (g) => (g.start ? Date.parse(g.start) > Date.now() : g.date > isoDay());
  const moment = (g) => (g.start ? new Date(g.start).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : "");
  const dayOf = (g) => { if (!g.start) return g.date; const d = new Date(g.start); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); };
  const top3 = (p) => p.indexOf(Math.max(...p));
  const way = (g, i) => [g.home, "Draw", g.away][i];

  /* A page of its own beside the files. It gives the place to fill, or nothing where somebody has left since. */
  async function aside(hash, title, lead) {
    open = null; dropped = null;
    const mine = ++turn;
    address(hash);
    document.title = `${title}, StatsEye`;
    where.replaceChildren(el("button", { type: "button", class: "plain", onclick: () => showStart() }, "All leagues"));
    const box = el("div", { class: "aside" }, el("p", { class: "small" }, "Loading"));
    main.replaceChildren(el("div", { class: "head" }, el("h1", {}, title), el("p", {}, lead)), box);
    scrollTo(0, 0);
    visit(main.querySelector("h1"));
    try { await loadTrack(); } catch { if (mine === turn) box.replaceChildren(el("p", { class: "rough" }, "The track record could not be loaded. Check your connection and reload the page.")); return null; }
    return mine === turn ? box : null;
  }
  function splitBar(p) {
    const bar = el("span", { class: "split", "aria-hidden": "true" });
    ["home", "even", "away"].forEach((k, i) => { if (p[i] >= 0.005) { const part = el("i", { class: k }); part.style.flex = `${p[i]} 0 0`; bar.append(part); } });
    return bar;
  }
  const chancesSaid = (g) => `${g.home} ${pct(g.chances[0])}${g.chances[1] > 0.02 ? `, draw ${pct(g.chances[1])}` : ""}, ${g.away} ${pct(g.chances[2])}`;
  const lockedAt = (iso) => `${day(iso.slice(0, 10))}, ${iso.slice(11, 16)} UTC`;

  async function showRecord() {
    const box = await aside("record", "Track record", "Every forecast here was published before its game began. None is changed or taken out afterwards.");
    if (!box) return;
    const t = track, a = t.all, parts = [];
    const fact = (name, value, more) => el("div", {}, el("dt", {}, name), el("dd", {}, value), more ? el("dd", {}, more) : null);
    if (!a.games) parts.push(el("section", { class: "panel" }, el("h2", {}, "The record has just begun"),
      el("p", { class: "gap" }, `The first forecasts were locked on ${lockedAt(t.began)}. ${many(t.waiting.length, "game")} wait for a result. The first scores come with the next update.`)));
    else {
      parts.push(el("dl", { class: "facts" },
        fact("Games scored", a.games.toLocaleString("en"), `since ${day(t.began.slice(0, 10))}`),
        fact("Likeliest result came", `${a.right} of ${a.games}`, `about ${Math.round(a.expected)} were to be expected from its own chances`),
        fact("Error of the chances", a.brier[0].toFixed(3), `${a.brier[1].toFixed(3)} for the league’s usual shares. Lower is better`)));
      if (a.games < t.enough) parts.push(el("p", { class: "rough gap" }, `This is too few games to say how good the forecasts are. Look again after ${t.enough}, and trust it after many hundreds.`));
      else parts.push(el("h2", {}, "Does it happen as often as it says?"),
        scroll("How often things came, by how likely they were told", el("table", {}, head(left("Told"), "On average", "It came", "Chances"),
          el("tbody", {}, t.bands.map(([n, p, c]) => el("tr", {}, el("th", { scope: "row", class: "name" }, `${Math.floor(Math.min(p, 0.999) * 10) * 10} to ${Math.floor(Math.min(p, 0.999) * 10) * 10 + 10}%`),
            el("td", {}, pct(p)), el("td", {}, pct(c)), el("td", {}, String(n))))))));
      if (t.live.games) parts.push(el("h2", {}, "Live"), el("p", { class: "gap" }, `Carried on from the score on the way, ${many(t.live.games, "forecast")} had an error of ${t.live.brier[0].toFixed(3)}. Those made before the game had ${t.live.brier[1].toFixed(3)}.`));
      parts.push(el("h2", {}, "By league"), scroll("The record of each league", el("table", {}, head(left("League"), "Games", "Came as likeliest", "Error", "Usual shares"),
        el("tbody", {}, Object.entries(t.leagues).sort((x, y) => y[1].games - x[1].games).map(([k, s]) => el("tr", {}, el("th", { scope: "row", class: "name" }, leagueTitle(k)),
          el("td", {}, String(s.games)), el("td", {}, String(s.right)), el("td", {}, s.brier[0].toFixed(3)), el("td", {}, s.brier[1].toFixed(3))))))));
      const list = el("ul", { class: "calls" }), more = el("button", { type: "button", onclick: () => put(40) }, "Show more"), all = t.scored.slice().reverse();
      const put = (n) => {
        const at = list.children.length;
        list.append(...all.slice(at, at + n).map((g) => el("li", {}, el("small", {}, `${brief(g.date)} · ${leagueTitle(g.league)}`),
          el("b", {}, `${g.home} ${g.score[0]} : ${g.score[1]} ${g.away}`), splitBar(g.chances),
          el("span", { class: top3(g.chances) === g.came ? "hit" : "miss" }, `Told ${pct(g.chances[g.came])} for what came`))));
        more.hidden = list.children.length >= all.length;
      };
      put(20);
      parts.push(el("h2", {}, "The latest results"), list, more);
    }
    const s = t.seasons || { scored: [], going: [] }, over = s.scored.filter((x) => !x.lost);
    if (over.length) parts.push(el("h2", {}, "Seasons that ended"),
      el("p", { class: "small gap" }, "What was told at the first lock of each month. Points off is how far the final points of a side were from those told, on average. Beside it stands the same for every side going on at the pace it had then."),
      scroll("Seasons that ended", el("table", {}, head(left("League"), left("Told on"), left("Came first"), "Its chance", "Points off", "At the same pace"),
        el("tbody", {}, over.map((x) => el("tr", {}, el("th", { scope: "row", class: "name" }, leagueTitle(x.league)), el("td", { class: "left" }, brief(x.locked.slice(0, 10))),
          el("td", { class: "left" }, x.first), el("td", {}, pct(x.chance)), el("td", {}, num(x.off[0])), el("td", {}, num(x.off[1]))))))));
    if (s.going.length) parts.push(el("h2", {}, "Seasons under way"),
      el("p", { class: "small gap" }, "Who is likeliest to end first, and that chance when this record began. It is scored when the season is over. Play-offs are left out."),
      el("ul", { class: "calls titles" }, s.going.map((x) => el("li", {}, el("small", {}, leagueTitle(x.league)), el("b", {}, x.first), splitBar([x.chance, 1 - x.chance, 0]),
        el("span", {}, pct(x.chance) === pct(x.began) ? `${pct(x.chance)} to end first` : `${pct(x.chance)} to end first, ${pct(x.began)} at the start`)))));
    const next = t.waiting.filter(notBegun);
    const list = el("ul", { class: "calls" }, next.slice(0, 12).map((g) => el("li", {}, el("small", {}, `${brief(dayOf(g))} ${moment(g)} · ${leagueTitle(g.league)}`),
      el("b", {}, `${g.home} against ${g.away}`), splitBar(g.chances), el("span", {}, chancesSaid(g)))));
    parts.push(el("h2", {}, "Locked and waiting"), el("p", { class: "small gap" }, next.length ? `${many(next.length, "game")} to come. Last locked on ${lockedAt(t.last)}.` : "Nothing is waiting. New forecasts come with the next update."), list,
      el("details", { class: "alone" }, el("summary", {}, "How this is kept honest"), el("ul", { class: "notes" },
        el("li", {}, "Each lock is one file, pushed to the public repository of StatsEye before the games begin. Anybody can see there when it came and that it was not changed."),
        el("li", {}, "The last lock before a game counts. A game that is moved keeps its forecast, and every locked game that is played is scored."),
        el("li", {}, "The error is half the Brier score: 0 is perfect. The usual shares are how often the home side wins, loses or draws in that league."),
        el("li", {}, "The chances of each season are locked too. The first lock of each month is scored when the season ends. What if and Cup have no real result to be scored by."),
        el("li", {}, "The site is updated by hand, so results can take some days."))));
    box.replaceChildren(...parts);
    announce(a.games ? `${a.games} games scored` : "No game is scored yet");
  }

  /* The next games of several leagues, on the first page. The record has them, so nothing is learned for it. */
  async function comingNext(box, note) {
    try { await loadTrack(); } catch { return; }
    const of = {}, known = new Set(begin.leagues.map((l) => l.id));
    const ahead = track.waiting.filter((g) => known.has(g.league) && notBegun(g)).sort((a, b) => ((a.start || a.date) < (b.start || b.date) ? -1 : 1));
    const some = ahead.filter((g) => (of[g.league] = (of[g.league] || 0) + 1) <= 2).slice(0, 6);
    if (!some.length) return;
    const side = (name, p, best) => el("span", { class: best ? "side likely" : "side" }, el("b", {}, name), el("strong", {}, pct(p)));
    box.append(el("h2", {}, "Coming next"), el("ul", {}, some.map((g) => el("li", {},
      el("button", { type: "button", onclick: () => openLeague(begin.leagues.find((l) => l.id === g.league), note) },
        el("small", {}, `${leagueTitle(g.league)} · ${brief(dayOf(g))} ${moment(g)}`),
        side(g.home, g.chances[0], top3(g.chances) === 0), side(g.away, g.chances[2], top3(g.chances) === 2), splitBar(g.chances),
        el("small", {}, g.chances[1] > 0.02 ? `Draw ${pct(g.chances[1])}` : "A draw is very unlikely"))))));
    box.hidden = false;
  }

  /* You against StatsEye. What is picked stays in this browser. */
  const PICKED = "statseye-picks", RIVAL = "picks=", MOST_PICKS = 3000;
  const picksKept = () => {
    try {
      const was = JSON.parse(localStorage.getItem(PICKED)), by = {};
      for (const [k, v] of Object.entries(was.picks)) if ([0, 1, 2].includes(v)) by[k] = v;
      return { name: typeof was.name === "string" ? was.name.slice(0, 40) : "", picks: by };
    } catch { return { name: "", picks: {} }; }
  };
  const keepPicks = (kept) => { try { localStorage.setItem(PICKED, JSON.stringify(kept)); return true; } catch { return false; } };
  async function rivalOf(text) {
    const [kind, name, some] = await unpacked(text);
    if (kind !== 1 || typeof name !== "string" || name.length > 40 || !Array.isArray(some) || some.length > MOST_PICKS) throw new Error("no picks");
    const picks = {};
    for (const [k, v] of some) { if (typeof k !== "string" || k.length > 120 || ![0, 1, 2].includes(v)) throw new Error("no pick"); picks[k] = v; }
    return { name: name.replace(/[\u0000-\u001f]/g, " ").trim() || "Your friend", picks };
  }

  async function showPicks(link) {
    const box = await aside(link ? RIVAL + link : "picks", "You against StatsEye", "Say who wins before you see what StatsEye says. The score counts when the results are in.");
    if (!box) return;
    const kept = picksKept(), at = turn;
    let rival = null, about = "", said = "";
    if (link) {
      try { rival = await rivalOf(link); } catch { said = "This link is broken or cut short. Ask for it again."; }
      if (at !== turn) return;
    }
    const score = el("div", {}), list = el("div", {}), more = el("button", { type: "button", onclick: () => { shown += 30; put(); } }, "Show more games");
    let shown = 30;
    const names = () => [["You", kept.picks], ...(rival ? [[rival.name, rival.picks]] : [])];
    function tally() {
      const over = track.scored.filter((g) => names().every(([, by]) => by[gameKey(g)] !== undefined)), n = Object.keys(kept.picks).length;
      const waits = track.waiting.filter((g) => kept.picks[gameKey(g)] !== undefined).length;
      const cells = [...names().map(([name, by]) => [name, over.filter((g) => by[gameKey(g)] === g.came).length]), ["StatsEye", over.filter((g) => top3(g.chances) === g.came).length]];
      score.replaceChildren(over.length
        ? el("div", { class: "versus" }, cells.map(([name, right]) => el("div", { class: right === Math.max(...cells.map((c) => c[1])) ? "best" : "" }, el("span", {}, name), el("b", {}, String(right)), el("small", {}, `of ${over.length} right`))))
        : el("p", { class: "gap" }, n ? `${many(waits, "pick")} ${waits === 1 ? "waits" : "wait"} for a result${rival ? `. ${rival.name} picked ${many(Object.keys(rival.picks).length, "game")}` : ""}.` : rival ? `${rival.name} picked ${many(Object.keys(rival.picks).length, "game")}. Pick the same ones to play against them.` : "Nothing is picked yet. Choose below."),
        over.length && over.length < 50 ? el("p", { class: "small gap" }, "In so few games luck decides most of it.") : "");
    }
    function row(g) {
      const key = gameKey(g), mine = kept.picks[key], line = el("li", {});
      const told = mine === undefined ? null : el("div", { class: "reveal" }, splitBar(g.chances), el("span", {}, `StatsEye: ${chancesSaid(g)}`),
        rival && rival.picks[key] !== undefined ? el("span", {}, `${rival.name}: ${way(g, rival.picks[key])}`) : null);
      line.append(el("small", {}, `${moment(g)} ${leagueTitle(g.league)}`.trim()), el("div", { class: "choice", role: "group", "aria-label": `${g.home} against ${g.away}` },
        [0, 1, 2].filter((i) => i !== 1 || g.chances[1] > 0.02).map((i) => el("button", { type: "button", "aria-pressed": String(mine === i), onclick: () => {
          if (!notBegun(g)) { announce("This game has begun"); return put(); }
          if (kept.picks[key] === i) delete kept.picks[key]; else kept.picks[key] = i;
          if (!keepPicks(kept)) said = "This browser keeps nothing, so your picks last only until you leave.";
          const fresh = row(g);
          line.replaceWith(fresh);
          fresh.querySelectorAll("button")[[...fresh.querySelectorAll("button")].findIndex((b) => b.textContent === way(g, i))].focus();
          tally(); note.textContent = said;
          announce(kept.picks[key] === undefined ? "Pick taken back" : `Picked. StatsEye says ${chancesSaid(g)}`);
        } }, way(g, i)))), told || "");
      return line;
    }
    function put() {
      /* What a friend picked comes first, as that is what the link is for. */
      const some = track.waiting.filter((g) => notBegun(g) && (!about || g.league === about));
      const first = rival ? some.filter((g) => rival.picks[gameKey(g)] !== undefined) : [];
      const days = new Map();
      for (const g of (first.length ? first : some).slice(0, shown)) { const d = dayOf(g); days.set(d, [...(days.get(d) || []), g]); }
      list.replaceChildren(...[...days].flatMap(([d, games]) => [el("h3", { class: "sport" }, day(d)), el("ul", { class: "calls pickable" }, games.map(row))]));
      if (!days.size) list.append(el("p", { class: "gap" }, "No game to come is locked here. New ones come with the next update."));
      more.hidden = (first.length || some.length) <= shown;
      tally();
    }
    const note = el("p", { class: "rough", role: "status" }, said), done = el("span", { role: "status" });
    const name = el("input", { type: "text", id: "picks-name", maxlength: "40", value: kept.name, autocomplete: "nickname", oninput: () => { kept.name = name.value.trim(); keepPicks(kept); } });
    const some = [...new Set(track.waiting.filter(notBegun).map((g) => g.league))].sort((a, b) => begin.leagues.findIndex((l) => l.id === a) - begin.leagues.findIndex((l) => l.id === b));
    box.replaceChildren(note, score, el("div", { class: "tools" }, chooser("League", [["", "All leagues"], ...some.map((k) => [k, leagueTitle(k)])], "", (v) => { about = v; shown = 30; put(); })),
      list, more, el("section", { class: "panel" }, el("h2", {}, "Play against a friend"),
        el("p", { class: "small gap" }, "Send them your picks in a link. They pick the same games, and the page counts for both. Nobody checks when a pick was made, so it is on trust."),
        el("div", { class: "share" }, el("div", { class: "field" }, el("label", { for: "picks-name" }, "Your name"), name), el("button", { type: "button", onclick: async () => {
          const all = Object.entries(kept.picks).slice(-MOST_PICKS);
          if (!all.length) { done.textContent = "Pick a game first."; return; }
          const url = `${location.origin}${location.pathname}#${RIVAL}${await packed(JSON.stringify([1, kept.name, all]))}`;
          try { await navigator.clipboard.writeText(url); done.textContent = "The link is copied."; }
          catch { done.replaceChildren("Copy this link: ", el("input", { type: "text", readonly: true, value: url, "aria-label": "Link to your picks", onfocus: (e) => e.target.select() })); }
        } }, "Copy a link"), done)));
    put();
  }

  // Use the same reader, forecast jobs and round scorer as a user's files.
  async function openPractice(note) {
    const mine = ++turn;
    note.replaceChildren(el("p", { role: "status" }, "Opening the practice league…"));
    try {
      const { fixtures, results } = await program.practice();
      if (mine !== turn) return;
      const back = await program.open(new File([fixtures], "adaptive.csv", { type: "text/csv" }));
      if (mine === turn) show({ ...back, practice: results });
    } catch (why) { if (mine === turn) told(note, why); }
  }

  function columns() {
    const box = el("div", { class: "cols" });
    const buttons = [["games", "Teams and players", "season.csv"], ["races", "Races and rankings", "races.csv"]].map(([kind, title, example]) =>
      el("button", { type: "button", onclick: (e) => put(kind, title, example, e.currentTarget) }, title));
    const link = el("a", { download: "" }, "Download an example file");
    const hint = el("p", { class: "gap" });
    function put(kind, title, example, button) {
      buttons.forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
      link.href = example;
      hint.replaceChildren(kind === "games"
        ? "Use one row per match and one pair of result columns. Keep the sides in pre-match order. Leave both results blank for a future match. Set neutral=1 when neither side is at home. "
        : "Use one row per starter. Pick one result column for the file. Equal results tie. Enter DNF for a non-finisher. Leave out non-starters or mark them DNS. Leave every result blank for a future event. ", link);
      box.replaceChildren(scroll(`Columns of a file: ${title}`, el("table", {}, head(left("Column"), left("Needed"), left("What goes in it")),
        el("tbody", {}, begin.columns[kind].map((c) => el("tr", {}, el("td", { class: "left" }, el("code", {}, c.name)), el("td", {}, c.needed === null ? "pick one" : c.needed ? "yes" : "no"), el("td", {}, c.what)))))));
    }
    put("games", "Teams and players", "season.csv", buttons[0]);
    return el("details", { class: "guide" }, el("summary", {}, recorded ? "Use your own CSV" : "CSV format and examples"),
      recorded ? el("p", { class: "gap" }, "To open a CSV on your computer, install StatsEye and run ", el("code", {}, "statseye gui"), ".") : null,
      el("div", { class: "tabs", role: "group", "aria-label": "Kind of file" }, buttons), hint, box);
  }

  const RULES = [["1-0-0", "1 for a win"], ["2-1-0", "2 for a win, 1 level"], ["3-1-0", "3 for a win, 1 level"]];

  /* What parts sides that are level, and points that no game gave. Both are read by the program. */
  function rulesFor(asked) {
    const one = `rule-${++ids}`, some = `rule-${++ids}`, two = `rule-${++ids}`;
    const said = { autocomplete: "off", autocapitalize: "off", spellcheck: "false", "aria-describedby": "rules-said" };
    return [el("div", { class: "field" }, el("label", { for: one }, "If level on points"),
      el("input", { type: "text", id: one, list: some, placeholder: "margin, scored", ...said, onchange: (e) => { asked.level = e.target.value.trim(); } }),
      el("datalist", { id: some }, ["margin, scored", "each other, margin, scored", "margin, scored, each other", "wins, margin, scored"].map((v) => el("option", { value: v })))),
    el("div", { class: "field" }, el("label", { for: two }, "Points taken or given"),
      el("textarea", { id: two, rows: "2", placeholder: "Ivy Bridge -2 2024-02-26", ...said, onchange: (e) => { asked.adjust = e.target.value.trim(); } }))];
  }

  /* The other application. With a file of games open it opens that file's own season, and the invented
     competitions stay one press away. */
  function explorer() {
    const box = el("div", { class: "beside" }), f = open && open.found, mine = f && f.kind === "games";
    const text = el("div", {}, el("p", {}, mine
      ? "Replay any day, change a result or see which games matter most to the title race."
      : "Change a result to see its effect on standings, playoff paths and title chances."));
    const side = el("div", { class: "busy" });
    box.append(text, side);
    const guide = el("details", { class: "guide" }, el("summary", {}, "Explore a whole season"), box);
    if (recorded || inside) {
      text.append(el("p", { class: "gap" }, "In the installed app, open a match CSV or try four fictional competitions."));
      return guide;
    }
    /* What is chosen here. The rule for points is that of the tab for the rest of the season. */
    const asked = {}, tools = el("div", { class: "tools gap" });
    if (mine) {
      const file = open.file, some = f.competitions, own = el("div", { class: "field", hidden: true });
      Object.assign(asked, { file, points: open.points || (f.level ? "3-1-0" : "1-0-0"), about: "", season: "", level: "", adjust: "" });
      const known = RULES.some(([v]) => v === asked.points), id = `own-${++ids}`;
      own.append(el("label", { for: id }, "Win, level, loss"), el("input", { type: "text", id, value: asked.points, placeholder: "3-1-0", onchange: (e) => { asked.points = e.target.value.trim(); } }));
      own.hidden = known;
      if (some.length > 1) asked.about = f.to_come.includes(open.league) ? open.league : f.to_come[0] || some[0];
      tools.append(chooser("Points", [...RULES, ["own", "Another rule"]], known ? asked.points : "own", (v) => { own.hidden = v !== "own"; if (v === "own") own.querySelector("input").focus(); else { asked.points = v; own.querySelector("input").value = v; } }), own,
        some.length > 1 ? chooser("Competition", some.map((c) => [c, c]), asked.about, (v) => { asked.about = v; }) : "",
        f.seasons.length > 1 ? chooser("Season", [["", "The one with games to come"], ...f.seasons.map((x) => [x, x])], asked.season, (v) => { asked.season = v; }) : "",
        ...rulesFor(asked));
      text.append(tools, el("p", { class: "small gap", id: "rules-said" },
        "The last two fields are optional. Ties default to total margin, then drawing lots. Choose the order using each other (head-to-head points per game), margin, scored or wins. ",
        "Enter one points adjustment per line, for example Ivy Bridge -2 2024-02-26. It applies from the end of that day, or from the start if you omit the date."),
        el("p", { class: "small gap" }, "The explorer receives your data in memory. Its accuracy on your league is unknown."));
    }
    const button = (label, more, plain) => el("button", { type: "button", class: plain ? "plain" : undefined, onclick: () => begins(more) }, label);
    const ready = () => side.replaceChildren(...(mine ? [button("Open this season", asked), button("Try four invented competitions", {}, true)] : [button("Open season explorer", {})]));
    const begins = async (more) => {
      /* A window has to be opened by the click itself, or the browser holds it back. */
      const wait = more.file ? "Finding what this sport is like. An ordinary file takes some seconds." : "This takes some seconds.";
      const view = window.open("", "_blank"), given = { ...more }, line = el("p", { role: "status" }, `Starting. ${wait}`);
      if (view) { view.document.title = "StatsEye"; view.document.body.textContent = `Starting the season application. ${wait}`; }
      side.replaceChildren(line);
      const from = Date.now();
      try {
        let told = await program.explore("POST", given);
        while (told.state === "starting") {
          await pause(300);
          told = await program.explore("GET", given.file ? { file: given.file } : {});
          const now = `${told.said ? told.said[0].toUpperCase() + told.said.slice(1) : "Starting"}. ${Math.round((Date.now() - from) / 1000)} s so far.`;
          line.textContent = now;
          if (view && !view.closed) view.document.body.textContent = now;
        }
        if (told.state !== "open") throw new Refused({ refused: `The season application did not start. ${told.said || "The window where StatsEye runs says why."}` });
        if (view && !view.closed) { view.opener = null; view.location.replace(told.address); }
        side.replaceChildren(el("p", { role: "status" }, "It is running, and ends with this program. ", el("a", { href: told.address, target: "_blank", rel: "noopener" }, "Open it")),
          mine ? el("button", { type: "button", class: "plain", onclick: ready }, "Choose again") : "");
      } catch (why) { if (view) view.close(); ready(); side.prepend(refusal(why)); }
    };
    ready();
    return guide;
  }

  /* A file held for a choice of columns, dates or how to read blank results. */
  function mapping(why) {
    const t = why.told || {}, box = refusal(why);
    if (!t.held) return { box, first: box };
    const retry = async (button, ask) => {
      const mine = ++turn;
      button.disabled = true;
      try { const back = await ask(); if (mine === turn) show(back); }
      catch (next) {
        if (mine !== turn) return;
        const m = mapping(next);
        box.replaceWith(m.box);
        visit(m.first);
        reveal(m.box);
      }
    };
    if (t.blank_results) {
      box.className = "asking";
      const lines = t.lines.slice(0, 5);
      const which = lines.length < t.blank_results ? "Examples on lines" : lines.length === 1 ? "Check line" : "Check lines";
      const download = el("button", { type: "button", onclick: () => {
        const rows = [["line", "competition", "date", "event", "name"], ...t.affected];
        saved("affected-rows.csv", "\ufeff" + csv(rows), "text/csv");
      } }, "Download affected rows");
      const confirm = el("button", { type: "button", class: "main",
        onclick: () => retry(confirm, () => program.confirmBlanks(t.held)) }, "Count these blanks as DNF");
      box.append(
        el("p", { class: "gap" }, el("b", {}, t.name || "This file"), " has ",
          many(t.blank_results, "blank result"), " in ", many(t.events, "event"), ` with finishers. ${which} ${listed(lines)}.`),
        el("p", { class: "gap" }, "Confirm only if all affected starters failed to finish. Otherwise, fill in missing results or mark non-starters DNS and open the file again. Events with all results blank stay scheduled."),
        el("div", { class: "share" }, download, confirm));
      return { box, first: box };
    }
    if (t.sure) box.className = "asking";
    const picks = {};
    const choose = (name, some, now, more) => {
      picks[name] = el("select", { id: `map-${name}`, ...more }, some.map(([v, said]) => el("option", { value: v, selected: v === now }, said)));
      return picks[name];
    };
    const result = t.rules && t.needed.at(-1);
    const paired = (c) => t.match_rules && t.needed.slice(-2).includes(c);
    const field = (c) => {
      const such = el("p", { class: "small", id: `such-${c}` });
      const tell = () => { const x = t.such[picks[c].value]; such.textContent = x ? `such as ${x}` : "\u00a0"; };
      const list = choose(c, [["", "Choose a column"], ...t.columns.map((x) => [x, x])], t.near[c] || "", { "aria-describedby": such.id, onchange: tell });
      tell();
      return el("div", { class: "field" }, el("label", { for: list.id }, c === result ? "Result column" : c), list, such);
    };
    const go = el("button", { type: "button", class: "main", onclick: () => {
      const names = {};
      for (const c of t.needed) {
        if (paired(c) && !picks.match.value) return visit(picks.match);
        const key = paired(c) ? c.split("_")[0] + "_" + picks.match.value : c === result ? picks.rule.value : c;
        if (!picks[c].value || !key) return visit(!picks[c].value ? picks[c] : picks.rule);
        if (key !== picks[c].value) names[key] = picks[c].value;
      }
      retry(go, () => program.again(t.held, names, picks.way.value));
    } }, t.sure ? "Yes, read it so" : "Read it so");
    box.append(el("div", { class: "map" }, t.needed.map(field),
      t.match_rules ? el("div", { class: "field" }, el("label", { for: "map-match" }, "How to compare results"),
        choose("match", [["", "Choose a rule"], ...Object.entries(t.match_rules)], t.match_rule, { required: true })) : null,
      result ? el("div", { class: "field" }, el("label", { for: "map-rule" }, "How to rank results"),
        choose("rule", [["", "Choose a rule"], ...Object.entries(t.rules)], t.rule, { required: true })) : null,
      el("div", { class: "field" }, el("label", { for: "map-way" }, "Dates are written as"), choose("way", Object.entries(t.ways), t.way || ""))),
      el("div", { class: "share" }, go));
    return { box, first: Object.values(picks).find((x) => x.required && !x.value) || t.needed.map((c) => picks[c]).find((x) => !x.value) || go };
  }

  function told(note, why) {
    const m = mapping(why);
    note.replaceChildren(m.box);
    visit(m.first);
    reveal(m.box);
  }
  function reading(note, name) {
    const first = inside && !ready ? ". The first time, StatsEye itself has to load, about 10 MB" : "";
    note.replaceChildren(el("p", { class: "gap ink" }, `Reading ${name}${first}`));
    announce(`Reading ${name}`);
    reveal(note);
  }
  async function openFile(file, note) {
    const mine = ++turn;
    if (file.size > begin.largest) return told(note, new Refused({ refused: `The file is larger than ${begin.largest / 2 ** 20} MB. Remove unused columns or older seasons and try again.` }));
    reading(note, file.name);
    try { const back = await program.open(file); if (mine === turn) show(back); }
    catch (why) { if (mine === turn) told(note, why); }
  }
  async function openSample(name, note, first) {
    const mine = ++turn;
    if (inside) reading(note, begin.samples.find((s) => s.id === name).title);
    try { const back = await program.sample(name); if (mine === turn) show(back, first); }
    catch (why) { if (mine === turn) told(note, why); }
  }

  /* The file that is open is in the address, so that it is there again when the page is loaded again. */
  function address(file) {
    try { history.replaceState(null, "", file ? `#${file}` : location.pathname + location.search); } catch { /* It is kept as it was. */ }
  }

  /* An open file ------------------------------------------------------------------------------ */

  const TABS = { game: "Two sides", coming: "Games to come", ...(recorded ? {} : { rounds: "Track rounds" }),
    sides: "Strengths", season: "Rest of the season", ...(recorded ? {} : { cup: "Cup" }),
    ...(recorded ? {} : { adaptive: "Adaptive league" }), history: "Check forecasts" };

  /* A league that came by link is not kept until somebody asks for it, as it would replace their own. */
  function sharedWith(kept) {
    const own = typedIn(), button = el("button", { type: "button", onclick: () => {
      if (own.games.length && !button.dataset.sure) { button.dataset.sure = "1"; button.textContent = `This replaces ${own.name.trim() || "My league"}. Press again to confirm`; return; }
      keepLeague(kept);
      showLeague();
    } }, "Keep a copy and add scores");
    return el("div", { class: "share" }, el("p", {}, "Somebody shared this league with you."), button);
  }

  function show(told, first) {
    turn++; ready = true; dropped = null;
    const f = told.found, own = begin.samples.find((s) => s.id === told.sample);
    open = { ...told, home: "", away: "", about: "", on: "", neutral: !!f.neutral, long: false, home_players: "", away_players: "", chosen: null, warning: "",
             single: !!told.real?.once, cupped: !!(told.real?.once || told.real?.phase), soccer: told.real?.sport === "Soccer", points: told.real ? told.real.points : f.kind === "games" && (told.sample === "season" || (told.typed && f.level)) ? "3-1-0" : "", tab: "game", checked: new Set() };
    address(told.practice ? "practice" : told.linked ? LINKED + told.linked.packed : told.typed ? "mine" : told.real ? told.real.id : told.file);
    document.title = `${f.name}, StatsEye`;
    where.replaceChildren(el("button", { type: "button", class: "plain", onclick: () => (told.typed && !told.linked ? showLeague() : showStart()) },
      recorded ? "Try another file" : told.linked ? "Back to the start" : told.typed ? "Add or change scores" : told.real ? "All leagues" : "Open another file"));
    const top = el("div", { class: "head" }, el("h1", {}, told.practice ? "Practice league" : own ? own.title : f.name),
      own ? el("p", {}, "Sample data. Download ", el("a", { href: f.name, download: "" }, f.name), ".") : null,
      told.linked ? sharedWith(told.linked.kept) : null,
      told.real ? el("p", { class: "ink" }, f.ahead ? `${many(f.ahead, unitOf(f))} to come. ` : "No game is set at the moment. ", `Results through ${day(f.to)}.`) : fileDetails(f),
      told.real?.note ? el("p", { class: "small" }, told.real.note) : null,
      told.real?.lost ? el("p", { class: "small" }, `${many(told.real.lost, "earlier game")} ${told.real.lost === 1 ? "has" : "have"} no score and no new date yet, and ${told.real.lost === 1 ? "is" : "are"} left out.`) : null);
    const look = el("div", {}), view = el("div", { class: "view", tabindex: "-1" }), notes = el("div", {});
    open.view = view; open.notes = notes;
    const labels = f.kind === "races" ? { races: f.ranked_by ? "Events" : "Races", history: TABS.history }
      : f.late ? { ...TABS, coming: "Unscored matches" } : TABS;
    const simple = told.typed || told.real;   /* No file was prepared, so only what needs no explaining. */
    const tabs = (simple ? ["coming", "game", "season", "cup", "sides", "history"] : Object.keys(labels)).filter((t) => (f.ahead || (t !== "coming" && t !== "season")) && (t !== "season" || told.real?.table !== false));
    const bar = el("div", { class: "tabs", role: "tablist", "aria-label": "What to ask" });
    const pick = (t, focus) => {
      open.tab = t;
      for (const b of bar.children) { const on = b.dataset.tab === t; b.setAttribute("aria-selected", String(on)); b.tabIndex = on ? 0 : -1; if (on) { bar.scrollLeft = b.offsetLeft - bar.offsetLeft - 60; if (focus) b.focus(); } }
      view.setAttribute("aria-labelledby", `tab-${t}`);
      render();
    };
    open.pick = pick;
    bar.append(...tabs.map((t) => el("button", { type: "button", role: "tab", id: `tab-${t}`, "data-tab": t, onclick: () => pick(t) }, labels[t], t === "coming" ? [" ", el("small", {}, String(f.ahead))] : null)));
    bar.addEventListener("keydown", (e) => {
      const at = tabs.indexOf(open.tab), last = tabs.length - 1;
      const to = { ArrowLeft: at ? at - 1 : last, ArrowRight: at < last ? at + 1 : 0, Home: 0, End: last }[e.key];
      if (to !== undefined) { e.preventDefault(); pick(tabs[to], true); }
    });
    view.setAttribute("role", "tabpanel");
    main.replaceChildren(top, look, bar, view, notes, explorer());
    pick(told.practice ? "rounds" : told.sample === "season" ? "season" : tabs[0]);
    doubts(look);
    scrollTo(0, 0);
    if (!first) visit(top.querySelector("h1"));
    announce(`${f.name} is open. ${found(open.found)}`);
  }

  // One chooser controls both tabs. Replace the entire field summary when it changes,
  // so even counts and ranking examples come from the same results as the forecast.
  function fileDetails(file) {
    const details = (f) => [el("p", { class: "ink" }, found(f)), also(f), f.preview ? (f.kind === "games" ? matchResult(f) : ranking(f)) : null];
    if (!file.by_competition) return details(file);
    const mine = open, labels = file.competitions, summary = el("div", {});
    const select = (about) => {
      mine.about = mine.checkAbout = about;
      mine.found = { ...file, ...file.by_competition[about] };
      summary.replaceChildren(...details(mine.found));
    };
    select(labels[0]);
    if (labels.length === 1) return summary;
    const change = (about) => {
      select(about);
      mine.showDoubts();
      render();
      announce(`${about}. ${found(mine.found)}`);
    };
    return [el("div", { class: "fields gap" },
      chooser("Competition", labels.map((label) => [label, label]), mine.about, change),
      el("p", { class: "small" }, "Forecasts and checks use only the selected competition.")), summary];
  }

  function found(f) {
    const races = f.kind === "races", one = unitOf(f);
    if (races && !f.races) return "No event has at least two starters. Check the date, event name and competition on each row.";
    const when = f.from === f.to ? `on ${day(f.to || f.until)}` : `${day(f.from)} to ${day(f.to)}`;
    const over = !f.over ? `No ${one} with a ${races ? "place" : "score"}.`
      : races ? `${many(f.over, one)}, ${when}, with ${many(f.sides, "entrant")}.`
      : f.ranked_by ? `${many(f.over, "completed match", "completed matches")}, ${when}, between ${many(f.sides, "side")}.`
      : `${many(f.over, "game")} with a score, ${when}, between ${many(f.sides, "side")}.`;
    if (f.late) return `${over} ${many(f.ahead, "match has", "matches have")} no score.`;
    if (races && f.ahead) return `${over} ${many(f.ahead, one)} without results, ${f.ahead === 1 ? "on" : "the last on"} ${day(f.until)}.`;
    return `${over} ${f.ahead ? `${many(f.ahead, one)} still to come, ${f.ahead === 1 ? "on" : "the last on"} ${day(f.until)}.` : `No ${one} is still to come.`}`;
  }
  function matchResult(f) {
    const { date, sides, winner } = f.preview;
    const result = winner ? winner + " won" : "Draw";
    return el("details", { class: "gap ranking" },
      el("summary", {}, "Check how a match was scored"),
      el("p", {}, el("b", {}, result), " · " + day(date)),
      el("table", { class: "gap", "aria-label": "Match results" },
        head(left("Side"), f.ranked_by === "elapsed" ? "Time" : "Score"),
        el("tbody", {}, sides.map(([name, value]) => el("tr", {},
          el("td", { class: "name" }, name), el("td", {}, value))))),
      el("p", { class: "small" }, "One DNF counts as a loss. If a tiebreak decided the winner, use 1 and 0 in home_score and away_score for every match."));
  }
  function ranking(f) {
    const { event, date, finishers, leaders } = f.preview;
    const shown = finishers > leaders.length ? `First ${leaders.length} of ${finishers} finishers` : many(finishers, "finisher");
    return el("details", { class: "gap ranking" },
      el("summary", {}, "Check how results were ranked"),
      el("p", {}, el("b", {}, event), ` · ${day(date)} · ${shown}`),
      el("table", { class: "gap", "aria-label": "Results converted to places" },
        head("Place", left("Name"), f.ranked_by === "elapsed" ? "Time" : "Score"),
        el("tbody", {}, leaders.map(([place, name, value]) => el("tr", {},
          el("td", {}, String(place)), el("td", { class: "name" }, name), el("td", {}, value))))),
      el("p", { class: "small" }, "Only the order and ties go into the model. If a tiebreak decided the result, use the official place column instead."));
  }
  function also(f) {
    const said = [];
    if (f.by_competition) {
      if (f.competitions.length === 1) said.push(`${f.competitions[0]}.`);
    } else if (f.competitions?.length) said.push(`${many(f.competitions.length, "competition")}: ${few(f.competitions)}.`);
    if (f.on.length) said.push(`${f.kind === "races" ? "Event types" : "Played on"}: ${few(f.on)}.`);
    if (f.extra.length) said.push(`Also read: ${few(f.extra)}.`);
    if (f.unused.length) said.push(`Not used: ${few(f.unused)}.`);
    if (f.late) said.push(`${many(f.late, "unscored match falls", "unscored matches fall")} on or before the last result date. Open Unscored matches for forecasts using earlier dates only.`);
    said.push(...f.also);
    return said.length ? el("p", { class: "small" }, said.join(" ")) : null;
  }
  const few = (some, n = 8) => (some.length > n ? `${some.slice(0, n).join(", ")} and ${some.length - n} more` : listed(some));

  async function doubts(box) {
    const mine = open;
    let issues = [];
    mine.showDoubts = () => {
      const some = [...mine.found.told, ...issues.filter((d) => !d.competition || d.competition === mine.about)];
      if (!some.length) return box.replaceChildren();
      const line = (d) => el("li", {}, d.said, d.lines.length ? el("span", {}, ` ${d.lines.length === 1 && !d.more ? "Line" : "Lines"} ${d.more ? d.lines.join(", ") + ` and ${d.more} more` : listed(d.lines)}.`) : null);
      const rest = some.slice(4);
      box.replaceChildren(el("section", { class: "look" }, el("h2", {}, "What looks wrong in the file"), el("ul", {}, some.slice(0, 4).map(line)),
        rest.length ? el("details", {}, el("summary", {}, `${rest.length} more`), el("ul", {}, rest.map(line))) : null,
        el("p", { class: "small gap" }, "Nothing of this was put right. Mend the file and open it again where it is a slip.")));
    };
    mine.showDoubts();
    for (;;) {
      let told;
      try { told = await program.work(mine.file); } catch { return; }
      if (open !== mine) return;
      if (told.doubts) {
        issues = told.doubts;
        return mine.showDoubts();
      }
      if (told.jobs.look.state !== "running") return;
      await pause(300);
    }
  }

  /* One question at a time: what is asked last is what is shown. Work that it needs is begun, watched and
     may be stopped. */
  async function answer(box, what, asked, put) {
    const mine = open, now = ++turn, about = asked.about || "";
    const direct = what === "history" || what === "fixture_history" || what.startsWith("adaptive");
    const work = direct ? what : { season: "rest", races: "race", cup: "cup" }[what] || "who";
    const still = () => open === mine && now === turn;
    box.classList.add("asked");
    mine.notes.replaceChildren();
    try {
      for (;;) {
        const told = await program.ask(mine.file, what, asked);
        if (!still()) return;
        if (!told.needs) {
          mine.warning = warning(told, work, about);
          put(told);
          if (!still()) return;  // The first pair of sides can start a new question.
          if (mine.warning) box.prepend(el("p", { class: "rough" }, mine.warning));
          if (direct || (what === "coming" && mine.found.late)) return;
          return notes(work, about, still, told.notes);
        }
        const job = told.job;
        if (job && (job.state === "stopped" || job.state === "refused") && mine.tried !== told.needs) {
          const again = el("button", { type: "button", onclick: () => { mine.tried = told.needs; render(); } }, "Start again");
          announce(job.state === "stopped" ? "Stopped." : job.said);
          return box.replaceChildren(job.state === "stopped" ? el("div", { class: "busy" }, el("b", {}, `Stopped after ${job.seconds} s`), again) : refusal(new Refused({ refused: job.said })));
        }
        mine.tried = null;
        if (!job || job.state !== "running") await program.learn(mine.file, work, asked);
        if (!(await watch(box, told.needs, still))) return;
      }
    } catch (why) { if (still()) { box.replaceChildren(refusal(why)); } }
  }

  async function watch(box, key, still) {
    const stage = el("b", {}), time = el("output", {});
    const stop = el("button", { type: "button", onclick: () => program.stop(open.file, key) }, "Stop");
    box.replaceChildren(el("div", { class: "busy" }, stage, el("p", {}, time), stop));
    let said = "";
    for (;;) {
      const job = (await program.work(open.file)).jobs[key];
      if (!still()) return false;
      if (!job || job.state !== "running") return true;
      if (job.stage !== said) { said = stage.textContent = job.stage; announce(said); }
      time.textContent = `${Math.floor(job.seconds)} s gone. A few hundred games take seconds, many thousands can take minutes. The rest of the page can be used meanwhile.`;
      await pause(250);
    }
  }

  async function notes(work, about, still, specific) {
    const mine = open, all = specific || (await program.work(mine.file)).notes[about ? `${work}|${about}` : work];
    if (!still()) return;
    mine.notes.replaceChildren(all?.length ? el("details", { class: "alone" }, el("summary", {}, "How the settings were found"), el("ul", { class: "notes" }, all.map((n) => el("li", {}, n)),
      el("li", {}, "Log loss is how far the chances were from what came, and lower is better. The settings were chosen on these games, so new ones will gain less."))) : "");
  }

  function render() {
    turn++;  // An idle check must also invalidate requests from the previous tab.
    const tab = open.tab;
    open.view.replaceChildren();
    open.notes.replaceChildren();
    const f = open.found;
    if (f.kind === "races" && f.over < begin.minimum_fields + (tab === "history" ? 1 : 0)) {
      const missing = begin.minimum_fields - f.over;
      const more = missing > 0 ? `Add ${many(missing, "more completed " + unitOf(f))}${open.about ? " in " + open.about : ""} to train the model. ` : "";
      const check = tab === "history" ? "To check forecasts, include another result on a later date. " : "";
      open.view.append(el("p", { class: "rough" }, more, check, "Each event needs at least two starters and one finisher."));
      return;
    }
    ({ game: viewGame, coming: viewComing, sides: viewSides, season: viewSeason, cup: viewCup, adaptive: viewAdaptive, rounds: viewRounds, history: viewHistory, races: viewRaces })[tab]();
  }

  /* Two sides ----------------------------------------------------------------------------------- */

  let ids = 0;
  /* A field that finds a name while it is typed. */
  function finder(label, value, names, taken, right) {
    const id = `find-${++ids}`;
    const input = el("input", { type: "text", id, role: "combobox", autocomplete: "off", spellcheck: "false", "aria-expanded": "false", "aria-controls": `${id}-list`, "aria-autocomplete": "list" });
    input.value = value;
    const list = el("ul", { id: `${id}-list`, role: "listbox", "aria-label": label, hidden: true });
    let some = [], at = -1, before = value;
    const close = () => { list.hidden = true; input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant"); at = -1; };
    const mark = (k) => {
      at = k;
      [...list.children].forEach((x, i) => x.setAttribute("aria-selected", String(i === k)));
      if (k >= 0 && list.children[k]) { input.setAttribute("aria-activedescendant", list.children[k].id); list.children[k].scrollIntoView({ block: "nearest" }); }
    };
    const fill = (all) => {
      const text = all ? "" : plain(input.value.trim());
      some = names.filter((n) => plain(n).includes(text)).map((n) => [n, (n === input.value) * 2 + plain(n).startsWith(text)]).sort((p, q) => q[1] - p[1]).map(([n]) => n).slice(0, 60);
      list.replaceChildren(...(some.length ? some.map((n, i) => el("li", { id: `${id}-${i}`, role: "option", "aria-selected": "false", onpointerdown: (e) => { e.preventDefault(); take(n); } }, shown(n)))
        : [el("li", { class: "none", role: "option", "aria-disabled": "true" }, "No such name in the file")]));
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
      mark(all ? some.indexOf(input.value) : some.length && text ? 0 : -1);
    };
    /* Two names may differ in a space alone. */
    const shown = (n) => (names.some((x) => x !== n && x.trim() === n.trim()) ? `\u2018${n}\u2019` : n);
    const take = (n) => { input.value = n; close(); if (n !== before) { before = n; taken(n); } };
    /* What was typed is a name as it stands, or else the only one that is the same but for spaces,
       capitals or accents. Nothing is ever put in the place of a name that the file has. */
    const typed = () => {
      const text = input.value;
      if (text === before || names.includes(text)) return text;
      for (const same of [(n) => n.trim() === text.trim(), (n) => n.trim().toLowerCase() === text.trim().toLowerCase(), (n) => plain(n.trim()) === plain(text.trim())]) {
        const some = names.filter(same);
        if (some.length === 1) return some[0];
      }
      return text.trim();
    };
    input.addEventListener("focus", () => input.select());
    input.addEventListener("click", () => list.hidden && fill(true));
    input.addEventListener("input", () => fill(false));
    input.addEventListener("blur", () => take(typed()));
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        if (list.hidden) return fill(true);
        if (some.length) mark((at + (e.key === "ArrowDown" ? 1 : -1) + some.length) % some.length);
      } else if (e.key === "Enter") {
        e.preventDefault();
        take(!list.hidden && at >= 0 ? some[at] : typed());
      } else if (e.key === "Escape" && !list.hidden) { e.stopPropagation(); close(); }
    });
    const field = el("div", { class: `field${right ? " right" : ""}` }, el("label", { for: id }, label), el("div", { class: "find" }, input, list));
    field.put = (n) => { input.value = before = n; };
    return field;
  }

  function chooser(label, some, value, taken) {
    const id = `pick-${++ids}`;
    return el("div", { class: "field" }, el("label", { for: id }, label),
      el("select", { id, onchange: (e) => taken(e.target.value) }, some.map(([v, said]) => el("option", { value: v, selected: v === value }, said))));
  }
  function ticked(label, value, taken) {
    return el("label", { class: "check" }, el("input", { type: "checkbox", checked: value, onchange: (e) => taken(e.target.checked) }), label);
  }
  const together = "All competitions combined";
  function competition(ask) {
    const some = open.found.competitions;
    return some.length > 1 ? chooser("Competition", [["", together], ...some.map((c) => [c, c])], open.about, (v) => { open.about = v; ask(); }) : null;
  }

  function viewGame() {
    const view = open.view, mine = open, f = open.found, box = el("div", { class: "answer" });
    if (open.chosen) {
      const back = () => { mine.chosen = null; render(); visit(mine.view.querySelector(".ask input")); };
      view.append(el("p", {}, "This match uses results from earlier days only. ",
        el("button", { type: "button", class: "plain", onclick: back }, "Ask of any two sides")), box);
      return answer(box, "one", open.chosen, (t) => putGame(box, t));
    }
    const form = el("div", {}), fields = {}, hands = {};
    let previous = null;
    const clearChange = () => box.querySelector(".venue-change")?.remove();
    form.addEventListener("input", clearChange);
    const neutral = ticked("Neutral ground", open.neutral, (v) => {
      open.neutral = v;
      build();
      visit(neutral.querySelector("input"));
      ask(true);
    });
    /* Who plays, where the file tells it of past games. Another side has other players. */
    const plays = (which, label) => {
      const id = `plays-${++ids}`;
      hands[which] = el("input", { type: "text", id, value: open[`${which}_players`], placeholder: "Ann Lee; Bo Diaz", autocomplete: "off", autocapitalize: "off", spellcheck: "false", onchange: (e) => { open[`${which}_players`] = e.target.value.trim(); ask(); } });
      return el("div", { class: "field" }, el("label", { for: id }, label), hands[which]);
    };
    const others = (which) => { if (hands[which]) hands[which].value = open[`${which}_players`] = ""; };
    /* A side cannot meet itself: who is named twice takes the place of the other. */
    const name = (which, other, label, right) => (fields[which] = finder(label, open[which], open.names, (n) => {
      if (n && n === open[other] && open[which]) { fields[other].put((open[other] = open[which])); others(other); }
      open[which] = n;
      others(which);
      ask();
    }, right));
    const build = () => form.replaceChildren(
      el("div", { class: "ask" },
        name("home", "away", open.neutral ? "One side" : "At home"),
        el("button", { type: "button", class: "swap", "aria-label": "Swap the two sides", title: "Swap the two sides", onclick: () => { [open.home, open.away] = [open.away, open.home]; [open.home_players, open.away_players] = [open.away_players, open.home_players]; build(); ask(); form.querySelector(".swap").focus(); } }, "\u21c4"),
        name("away", "home", open.neutral ? "The other side" : "Away", true)),
      el("div", { class: "also" }, competition(ask),
        f.on.length ? chooser("Played on", [["", "Not told"], ...f.on.map((o) => [o, o])], open.on, (v) => { open.on = v; ask(); }) : null,
        neutral,
        f.long ? ticked("A longer contest", open.long, (v) => { open.long = v; ask(); }) : null),
      f.players ? el("div", { class: "plays" }, plays("home", `Who starts for ${open.neutral ? "the one side" : "the home side"}, if known`), plays("away", `Who starts for ${open.neutral ? "the other side" : "the away side"}, too`)) : "");
    async function ask(venueOnly = false) {
      if (open !== mine) return;
      // Compare only consecutive forecasts for the same sides, line-ups and settings.
      if (!venueOnly) previous = null;
      clearChange();
      if (!open.home || !open.away) {
        /* Nobody was named yet, so begin with the two strongest once they are known. */
        return answer(box, "sides", { about: open.about }, (t) => {
          if (!open.home && !open.away) [open.home, open.away] = t.pair;
          if (!open.home || !open.away) return box.replaceChildren(el("p", {}, "Name the other side too."));
          build(); ask();
        });
      }
      const both = open.home_players && open.away_players; // One alone is not enough, and the other may be on its way.
      box.style.opacity = box.querySelector(".plot") ? ".6" : "";
      await answer(box, "game", { about: open.about, home: open.home, away: open.away, on: open.on, neutral: open.neutral ? "1" : "", long: open.long ? "1" : "", home_players: both ? open.home_players : "", away_players: both ? open.away_players : "" }, (t) => {
        putGame(box, t, previous && previous.neutral !== t.neutral ? venueChange(previous, t) : "");
        previous = t;
      });
      box.style.opacity = "";
    }
    build();
    view.append(form, box);
    ask();
  }

  function venueChange(before, now) {
    const chance = `${now.home}’s chance to win`;
    const where = (t) => t.neutral ? "on neutral ground" : "at home";
    const delta = now.win - before.win;
    if (!delta) return `${chance} is the same at home and on neutral ground (${pct(now.win)}).`;
    if (Math.abs(delta) + Number.EPSILON < 0.01 || pct(before.win) === pct(now.win))
      return `${chance} is less than 1 percentage point ${delta > 0 ? "higher" : "lower"} ${where(now)} than ${where(before)}.`;
    return `${chance} ${delta > 0 ? "rises" : "falls"} from ${pct(before.win)} ${where(before)} to ${pct(now.win)} ${where(now)}.`;
  }

  function newSides(game) {
    const names = [game.home, game.away].filter((_, i) => !game.appearances[i]);
    return names.length ? "No earlier games in these results for " + listed(names) + "." : "";
  }

  function putGame(box, t, change = "") {
    const by = (x) => (t.level !== null && Math.abs(x) <= t.edge ? "level" : `${x > 0 ? t.home : t.away} by ${ended(x, t)}`);
    const big = (p) => { const s = pct(p), m = s.match(/^(under|over) (.*)$/); return el("b", {}, m ? [el("span", { class: "more" }, m[1] + " "), m[2]] : s); };
    /* The same drawing goes on, so that every dot moves from where it was to where it is. */
    const plot = (box.querySelector(".plot") || el("div", { class: "plot" }, el("div", {}))), read = el("p", { class: "read" });
    const resting = t.margin
      ? [`Each dot is one of 100 ways it may end, all as likely. The filled ones are the middle 80: from ${by(t.low)} to ${by(t.high)}.`]
      : ["Each dot is one of 100 ways it may end, all as likely. This forecast uses match outcomes only."];
    read.append(...resting);
    const where = [t.about || null, t.on ? `on ${t.on}` : null, t.neutral ? "on neutral ground" : `${t.home} at home`, t.long ? "a longer contest" : null].filter(Boolean).join(", ");
    const facts = [];
    if (t.margin) facts.push(["Margin to expect", +size(t.mean, t) === 0 ? "About level" : `${t.mean > 0 ? t.home : t.away} by ${size(t.mean, t)}`, "On average over all the ways"]);
    if (t.total) {
      facts.push(["Score to expect", `${num(t.total.home, t.digits)} to ${num(t.total.away, t.digits)}`, `${t.home} and ${t.away}, on average`]);
      facts.push(["Scored together", num(t.total.mean, t.digits), `Middle 80%: ${[t.total.low, t.total.high].map((x) => num(x, t.digits > 1 ? t.digits : 0)).join(" to ")}`]);
    }
    box.style.opacity = "";
    box.replaceChildren(
      el("p", { class: "small" }, `${t.n === undefined ? "As if played on" : "On"} ${day(t.date)}, ${where}.`,
        t.through ? ` Results through ${day(t.through)}. ${many(t.prior, "prior result")}${open.chosen?.about ? " in " + open.chosen.about : ""}.` : "",
        t.on && !t.ground ? " What it is played on makes no difference here, as that did not help to tell past games." : "",
        t.players === "left" ? " Who plays makes no difference here, as it could not be shown to help to tell past games."
          : t.players === "none" ? " No line-ups that can be used are told, so this goes by the sides alone."
          : t.players ? ` It goes by who starts: ${t.players[0].length} for ${t.home} and ${t.players[1].length} for ${t.away}.` : "",
        (t.new || []).map((x) => ` ${x}.`)),
      change ? el("p", { class: "venue-change ink gap" }, change) : "",
      el("div", { class: "three gap" },
        el("div", {}, big(t.win), el("span", {}, el("i", { class: "key-dot home" }), `${t.home} win`),
          el("small", {}, many(t.appearances[0], "earlier game"))),
        el("div", { class: "mid" }, t.level === null ? null : [big(t.level), el("span", {}, "level")]),
        el("div", { class: "right" }, big(t.lose), el("span", {}, `${t.away} win`, el("i", { class: "key-dot away" })),
          el("small", {}, many(t.appearances[1], "earlier game")))),
      t.appearances.includes(0) ? el("p", { class: "small gap" }, newSides(t),
        " Counts use the exact side names, including both partners in doubles.") : "",
      plot, read,
      facts.length ? el("dl", { class: "facts" }, facts.map(([a, b, c]) => el("div", {}, el("dt", {}, a), el("dd", {}, b), el("dd", {}, c)))) : "",
      !recorded && t.margin && t.n === undefined && !t.long && !t.on ? livePanel(t) : "",
      t.margin ? el("div", { class: "pair" }, partsOf(t), t.steps.length ? stepsOf(t) : null) : "",
      share(`${t.home}-${t.away}`.replace(/[^\p{L}\p{N}]+/gu, "-"), t.margin && t.digits > 1 ? `${t.text}\nMargins are small: ${by(t.mean)} is to be expected, and the middle 80% go from ${by(t.low)} to ${by(t.high)}` : t.text, gameRows(t),
        t.through ? `match on ${day(t.date)}, results through ${day(t.through)}` : ""));
    window.StatsEye.spread(plot.firstChild, t, { read: (said) => { if (said) { const [a, b] = said.split(/: (?=\d+ of 100$)/); read.replaceChildren(el("b", {}, b), ` ${a}`); } else read.replaceChildren(...resting); } });
    announce(`${change ? change + " " : ""}${t.home} win ${pct(t.win)}${t.level === null ? "" : `, level ${pct(t.level)}`}, ${t.away} win ${pct(t.lose)}.`);
  }
  /* As many digits as tell margins of this file apart. The program says how many. */
  const size = (x, t) => num(Math.abs(x), t.digits);
  const ended = (x, t) => (t.whole ? String(Math.max(1, Math.round(Math.abs(x)))) : size(x, t));

  function partsOf(t) {
    const far = Math.max(...t.parts.map((p) => Math.abs(p.points)), 1e-9);
    return el("section", {}, el("h2", {}, "What it adds up from"),
      el("p", { class: "small gap" }, "Points for one side or the other. Together they are the margin to expect. They come out somewhat too small, as routs are counted for less than they were."),
      el("ul", { class: "parts" }, t.parts.map((p) => {
        const to = p.points >= 0 ? "home" : "away", bar = el("i", { class: to });
        bar.style.width = `${(Math.abs(p.points) / far) * 49}%`;
        return el("li", {}, el("span", {}, p.said), el("span", { class: "to" }, +size(p.points, t) === 0 ? "next to nothing" : `${size(p.points, t)} for ${p.points >= 0 ? t.home : t.away}`), el("span", { class: "rail" }, bar));
      })));
  }
  function stepsOf(t) {
    return el("section", {}, el("h2", {}, t.whole ? "To win by so many or more" : "To win by more than"),
      el("div", { class: "scroll gap", tabindex: "0", role: "region", "aria-label": "Chances to win by so many" }, el("table", {}, head(left("By"), t.home, t.away),
        el("tbody", {}, t.steps.map((s) => el("tr", {}, el("th", { scope: "row", class: "name" }, String(s.by)), el("td", {}, pct(s.home)), el("td", {}, pct(s.away))))))));
  }
  const four = (x) => (x === null ? "" : +x.toFixed(4));
  function gameRows(t) {
    const rows = [["what", "side", "value"], ["date", "", t.date], ["chance to win", t.home, four(t.win)]];
    if (t.through) rows.push(["results through", "", t.through], ["prior results", "", t.prior]);
    if (t.level !== null) rows.push(["chance to end level", "", four(t.level)]);
    rows.push(["chance to win", t.away, four(t.lose)]);
    rows.push(["earlier games", t.home, t.appearances[0]], ["earlier games", t.away, t.appearances[1]]);
    if (t.margin) {
      const fine = (x) => +x.toFixed(t.digits + 3);
      rows.push([`margin to expect, ${t.home} less ${t.away}`, "", fine(t.mean)], ["middle 80% of margins, from", "", fine(t.low)], ["middle 80% of margins, to", "", fine(t.high)]);
      for (const s of t.steps) rows.push([`chance to win by ${t.whole ? `${s.by} or more` : `more than ${s.by}`}`, t.home, four(s.home)], [`chance to win by ${t.whole ? `${s.by} or more` : `more than ${s.by}`}`, t.away, four(s.away)]);
    }
    if (t.total) rows.push(["score to expect", t.home, four(t.total.home)], ["score to expect", t.away, four(t.total.away)], ["scored together, to expect", "", four(t.total.mean)], ["scored together, middle 80% from", "", four(t.total.low)], ["scored together, middle 80% to", "", four(t.total.high)]);
    return rows;
  }

  /* Games to come --------------------------------------------------------------------------------- */

  function searched(label, draw) {
    const id = `seek-${++ids}`;
    return el("div", { class: "field" }, el("label", { for: id }, label), el("input", { type: "text", id, autocomplete: "off", oninput: (e) => draw(plain(e.target.value.trim())) }));
  }
  // Construct only the visible rows. Keep the original order and indices for exports and drill-down.
  function fixtureList(games, title, headers, row) {
    const body = el("tbody", { class: "rows" });
    const table = scroll(title, el("table", { class: "meet" }, headers, body));
    if (games.length <= 12) {
      body.append(...games.map(row));
      return table;
    }
    const indexed = games.map(g => ({
      game: g, home: plain(g.home), away: plain(g.away),
      debut: g.appearances ? g.appearances.includes(0) : !g.home_games || !g.away_games,
      gap: Math.abs(g.win - g.lose), favourite: Math.max(g.win, g.level ?? 0, g.lose),
      disagreement: g.probabilities && modelGap(g.probabilities).size,
    }));
    const size = 60;
    let text = "", order = "date", newcomers = false, found, start;
    const status = el("p", { class: "small", role: "status" });
    const previous = el("button", { type: "button", onclick: () => turnTo(start - size) }, "Previous");
    const next = el("button", { type: "button", onclick: () => turnTo(start + size) }, "Next");
    const pager = el("div", { class: "fixture-pages" }, previous, next);
    /* The buttons stand below the list, so a new page begins at its top. */
    function turnTo(offset) {
      page(offset);
      status.scrollIntoView({ block: "start" });
    }
    function page(offset) {
      start = offset;
      const end = Math.min(start + size, found.length);
      const active = document.activeElement;
      if (table.scrollLeft) table.scrollLeft = 0;
      body.replaceChildren(...found.slice(start, end).map(item => row(item.game)));
      table.hidden = !found.length;
      pager.hidden = found.length <= size;
      previous.disabled = !start;
      next.disabled = end === found.length;
      if (active === next && next.disabled) visit(previous);
      if (active === previous && previous.disabled) visit(next);
      const range = found.length > size ? `Showing ${start + 1}–${end} of ` : "";
      const count = found.length ? range + many(found.length, "fixture") + "." : "No fixtures match. Try another name or filter.";
      status.textContent = count + (found.length < games.length || !pager.hidden ? " Downloads include all fixtures." : "");
    }
    function draw() {
      found = indexed.filter(item => (!newcomers || item.debut) &&
        (!text || item.home.includes(text) || item.away.includes(text)));
      if (order === "close") found.sort((a, b) => a.gap - b.gap);
      if (order === "favourite") found.sort((a, b) => b.favourite - a.favourite);
      if (order === "disagreement") found.sort((a, b) => b.disagreement - a.disagreement);
      page(0);
    }
    const choices = [["date", "Fixture date"], ["close", "Closest win chances"], ["favourite", "Highest outcome chance"]];
    if (games[0].probabilities) choices.push(["disagreement", "Largest model disagreement"]);
    draw();
    return el("div", { class: "fixtures gap" },
      el("div", { class: "tools" },
        searched("Find a side", value => { text = value; draw(); }),
        chooser("Order by", choices, order, value => { order = value; draw(); }),
        indexed.some(item => item.debut) && indexed.some(item => !item.debut)
          ? ticked("Only fixtures with a newcomer", false, value => { newcomers = value; draw(); }) : null),
      el("div", { class: "fixture-count" }, status), table, pager);
  }

  function previewList(body, items, more, render, first = 60) {
    body.replaceChildren(...items.slice(0, first).map(render));
    more.replaceChildren(items.length > first ? el("button", { type: "button", onclick: () => {
      items.slice(first).forEach((item, i) => body.append(render(item, first + i)));
      more.replaceChildren();
    } }, `Show all ${items.length}`) : "");
  }

  function unavailable(items) {
    if (!items.length) return null;
    const list = el("ul", { class: "notes" }), more = el("div", { class: "gap" });
    previewList(list, items, more, g => {
      const name = g.event ? g.event.replace(/^\d{4}-\S+ /, "") : `${g.home} – ${g.away}`;
      return el("li", {}, `${day(g.date)} · ${name}${g.about ? " · " + g.about : ""}. ${g.reason}`);
    }, 6);
    return el("section", { class: "unavailable" }, el("h2", {}, "Too few earlier results"), list, more);
  }

  function chanceBar(first, middle, last) {
    const parts = ["home", "even", "away"].map((key, i) => {
      const p = [first, middle, last][i];
      if (!p) return null;
      const part = el("i", { class: key });
      part.style.flex = `${p} 0 0`;
      return part;
    });
    return el("div", { class: "bar3", "aria-hidden": "true" }, parts);
  }

  function fixtureChances(game, { showDraw = true, sideLabels = true, format = pct, inspect }) {
    const chance = (label, value, position) => el("td", {
      class: `chance ${position}${showDraw ? "" : " two-way"}`,
    }, el("span", { "aria-hidden": "true" }, label), format(value));
    return [
      chance(sideLabels ? "First wins" : "Home wins", game.win, "first"),
      showDraw ? chance("Draw", game.level ?? 0, "soft") : null,
      chance(sideLabels ? "Second wins" : "Away wins", game.lose, "last"),
      el("td", { class: "visual" }, chanceBar(game.win, game.level, game.lose),
        inspect && el("button", { class: "plain", type: "button", "aria-haspopup": "dialog",
          "aria-label": "View matchup " + game.home + " vs " + game.away + " on " + brief(game.day),
          onclick: () => inspect(game) }, "View matchup")),
    ];
  }

  function saveFixtures(games, method = "", blend = null) {
    if (games.some(g => g.home === g.away)) return el("p", { class: "small gap" },
      "Check the fixtures before saving. Each match needs two different sides.");
    const keys = new Set(games.map(g => JSON.stringify([g.date, g.about, g.home, g.away])));
    if (keys.size !== games.length) return el("p", { class: "small gap" },
      "Saving for later scoring needs one match per date, competition and ordered pair. Separate repeated fixtures first.");
    const save = () => {
      const forecasts = games.map(({ date, home, away, about, through, win, level, lose }) =>
        ({ date, home, away, about: about || "", through, win, level: level ?? null, lose }));
      const data = { format: "statseye-fixtures-v1", version: begin.version, saved_at: new Date().toISOString(),
        result_rule: open.found.ranked_by || "score", games: forecasts };
      if (method) data.method = method;
      if (blend) Object.assign(data, blend);
      saved(method ? method + ".json" : "forecasts.json", JSON.stringify(data, null, 2) + "\n", "application/json");
    };
    return el("details", { class: "gap" }, el("summary", {}, "Save forecasts for later scoring"),
      el("p", { class: "gap" }, `Keep the full probabilities for ${many(games.length, "match", "matches")} on this computer. Once results arrive, run `,
        el("code", {}, `statseye score-saved ${method || "forecasts"}.json results.csv`), ". This scores the saved chances without refitting."),
      blend ? el("p", { class: "small gap" }, "This saves Blend alone. To check all four models here, use Save round JSON under Track forecasts.") : null,
      el("button", { type: "button", class: "gap", onclick: save }, "Save forecasts JSON"));
  }

  function weekPicture(games, rough) {
    const picked = window.StatsEye.week(games);
    if (!picked.games.length) return null;
    const canvas = el("canvas", { role: "img" }), done = el("span", { role: "status" });
    const title = el("input", { type: "text", maxlength: "60", value: (picked.games[0].about || "Next games").slice(0, 60) });
    const note = [`From ${many(picked.games[0].prior, "earlier result")}. These are chances, not promises.`];
    if (rough) note.unshift("Only a few results so far, so treat this as a rough guide.");
    if (picked.left) note.unshift(`${many(picked.left, "more game")} in these seven days not shown.`);
    const put = () => {
      const name = title.value.trim() || "Next games";
      window.StatsEye.picture(canvas, { title: name, games: picked.games, note, font: getComputedStyle(document.body).fontFamily });
      canvas.setAttribute("aria-label", `${name}. ` + picked.games.map((g) => {
        const level = g.level !== null, p = window.StatsEye.told(level ? [g.win, g.level, g.lose] : [g.win, g.lose]);
        return `${brief(g.date)}, ${g.home} ${p[0]}, ${level ? `draw ${p[1]}, ` : ""}${g.away} ${p[p.length - 1]}`;
      }).join(". ") + `. ${note.join(" ")}`);
      done.textContent = "";
    };
    const png = () => new Promise((go, no) => canvas.toBlob((b) => (b ? go(b) : no(new Error("empty"))), "image/png"));
    title.addEventListener("input", put);
    const copies = window.ClipboardItem && navigator.clipboard?.write;
    const box = el("details", { class: "picture gap", ontoggle: () => { if (box.open) put(); } },
      el("summary", {}, "Make a picture to share"),
      el("p", { class: "small gap" }, `The next ${many(picked.games.length, "game")}, to post in a chat. It is made on this computer. Change the title if you like.`),
      el("label", { class: "field gap" }, "Title", title), canvas,
      el("div", { class: "share" },
        el("button", { type: "button", class: "main", onclick: async () => {
          try { saved(`games-${picked.games[0].date}.png`, await png(), "image/png"); done.textContent = "Saved."; }
          catch { done.textContent = "The browser could not make the picture."; }
        } }, "Save picture"),
        copies ? el("button", { type: "button", onclick: async () => {
          try { await navigator.clipboard.write([new ClipboardItem({ "image/png": png() })]); done.textContent = "Copied."; }
          catch { done.textContent = "The browser does not allow copying. Save the picture instead."; }
        } }, "Copy picture") : null, done));
    return box;
  }

  function viewComing() {
    const box = el("div", {}), tools = el("div", { class: "tools" }, competition(() => ask()));
    const ask = () => answer(box, "coming", { about: open.about }, (t) => {
      const wanted = open.wanted;
      open.wanted = null;
      const asked = wanted && t.games.find((g) => g.home === wanted.home && g.away === wanted.away && Math.abs(Date.parse(g.date.slice(0, 10)) - Date.parse(wanted.date)) <= 864e5);   /* A late game is on the next day elsewhere. */
      if (asked) { open.chosen = { about: open.about, n: String(asked.n) }; address(wanted.link); open.pick("game"); return; }
      const level = t.games.some((g) => g.level !== null), two = new Set(t.games.map((g) => g.about)).size > 1;
      const neutral = t.games.some((g) => g.neutral);
      const mixed = neutral && t.games.some((g) => !g.neutral);
      const historical = t.games.some((g) => g.late);
      const name = open.found.late ? "Unscored matches" : "Games to come";
      const skipped = unavailable(t.skipped);
      if (!t.games.length && !skipped) {
        box.replaceChildren(el("p", {}, "Every match in this competition has a score."));
        return;
      }
      const download = share(open.found.late ? "unscored-matches" : "games-to-come", t.text,
        [["date", "competition", "home", "away", "home wins", "level", "away wins", "margin to expect", "neutral", "results through", "prior results", "skipped", "home earlier games", "away earlier games", ...(open.single ? ["home goes through"] : [])],
          ...t.games.map((g) => [g.date, g.about, g.home, g.away, four(g.win), four(g.level), four(g.lose), g.margin ? four(g.mean) : "", g.neutral ? 1 : 0, g.through, g.prior, "", ...g.appearances, ...(open.single ? [four(g.through_home ?? null)] : [])]),
          ...t.skipped.map((g) => [g.date, g.about, g.home, g.away, "", "", "", "", "", "", "", g.reason, "", "", ...(open.single ? [""] : [])])],
        historical || skipped ? "each forecast uses only earlier dates" : "");
      if (!t.games.length) return box.replaceChildren(skipped, download);
      const [one, other] = neutral ? ["First side wins", "Second side wins"] : ["Home wins", "Away wins"];
      const row = g => {
        return el("tr", {}, el("td", { class: "soft left" }, brief(g.date)),
          el("td", { class: "name matchup" }, el("button", { type: "button", class: "plain", onclick: () => { open.chosen = { about: open.about, n: String(g.n) }; open.pick("game", true); } }, `${g.home} \u2013 ${g.away}`),
            historical ? el("p", { class: "small" }, `Results through ${brief(g.through)}${g.rough ? " · Rough estimate" : ""}`) : null,
            mixed ? el("p", { class: "small" }, g.neutral ? "Neutral ground" : g.home + " at home") : null,
            g.appearances.includes(0) ? el("p", { class: "small" }, newSides(g)) : null,
            open.single && g.through_home !== null && !g.late ? el("p", { class: "small onward" }, "Goes through: ", el("b", {}, `${g.through_home >= 0.5 ? g.home : g.away} ${pct(Math.max(g.through_home, 1 - g.through_home))}`)) : null,
            g.warning ? el("p", { class: "small" }, g.warning + ".") : null),
          two ? el("td", { class: "soft left competition" }, g.about) : null,
          fixtureChances(g, { showDraw: level, sideLabels: neutral }));
      };
      box.replaceChildren(
        historical ? el("p", { class: "ink gap" }, "Each match uses only results from earlier days. Results on the match date are excluded, even when the file gives start times.") : "",
        fixtureList(t.games, name, head(left("Date"), left(neutral ? "Match" : "At home and away"),
          two ? left("Competition") : null, one, level ? "Draw" : null, other,
          el("th", { scope: "col" }, el("span", { class: "hidden" }, "The same as a bar"))), row),
        el("p", { class: "small gap" }, neutral && !mixed ? "All matches are on neutral ground. " : "",
          "Choose a match for details.", historical ? "" : ` Results through ${day(t.games[0].through)}.`),
        weekPicture(t.games.filter((g) => !g.late), t.rough) || "",
        download,
        recorded ? "" : saveFixtures(t.games),
        skipped || "");
    });
    open.view.append(tools.children.length ? tools : "", box);
    ask();
  }

  /* Adaptive league ------------------------------------------------------------------------------- */

  function leagueFields(mine, update, tracking = false) {
    const f = mine.found, choices = f.competitions;
    const first = f.to_come.find(name => f.scored_competitions.includes(name));
    mine.league ??= mine.about || first || f.scored_competitions[0] || choices[0] || "";
    mine.leagueOptions ??= new Map();
    const options = () => {
      if (!mine.leagueOptions.has(mine.league))
        mine.leagueOptions.set(mine.league, { model: "adaptive", sport: "other", draws: "auto", promotion: false });
      return mine.leagueOptions.get(mine.league);
    };
    const change = key => value => {
      options()[key] = value;
      refresh();
    };
    const title = s => s[0].toUpperCase() + s.slice(1).replaceAll("-", " ");
    const drawLabels = { auto: "Automatic", allowed: "Draws allowed", never: "No draws" };
    const model = tracking ? null : chooser("Forecast model", [["adaptive", "Adaptive"], ["blend", "Blend"]], options().model, change("model"));
    const sport = chooser("Sport", begin.blend.sports.map(s => [s, title(s)]), options().sport, change("sport"));
    const draws = chooser("Draw rule", begin.blend.draws.map(d => [d, drawLabels[d]]), options().draws, change("draws"));
    const option = ticked("Promotion and relegation", options().promotion, change("promotion"));
    const competition = choices.length > 1 ? chooser("Competition", choices.map(c => [c, c]), mine.league,
      value => { mine.league = value; refresh(); }) : null;
    function refresh() {
      const settings = options(), blend = tracking || settings.model === "blend";
      if (model) model.querySelector("select").value = settings.model;
      sport.querySelector("select").value = settings.sport;
      draws.querySelector("select").value = settings.draws;
      sport.hidden = draws.hidden = !blend;
      option.control.checked = settings.promotion;
      update(settings, blend);
    }
    const fields = el("div", { class: "tools gap" }, competition, model, sport, draws, option);
    return { fields, refresh, restore: ({ about, sport, draws, promotion }) => {
      mine.league = about;
      if (competition) competition.querySelector("select").value = about;
      Object.assign(options(), { sport, draws, promotion });
      refresh();
    } };
  }

  function viewAdaptive() {
    const mine = open, f = mine.found;
    const panel = el("div", {}), hint = el("p", { class: "small gap" });
    const { fields, refresh } = leagueFields(mine, (settings, blend) => {
      hint.textContent = blend ?
        "Blend uses the sport to estimate chances when there are few results. Automatic draws use the sport and earlier scores. Choose Other for an unlisted sport." :
        "Adaptive starts new teams at league average until earlier entrants give evidence otherwise. Open Track rounds to save and check forecasts across four models.";
      showAdaptive(panel, mine.league, settings);
    });
    mine.view.append(
      el("h2", {}, "Adaptive league · Experimental"),
      el("p", { class: "gap" }, "For scheduled matches in one league. StatsEye tracks changes in strength from names and scores. Odds, line-ups and extra statistics are left out."),
      mine.league && (f.unlabelled_results || f.unnamed) ? el("p", { class: "small gap" }, "Games with no competition name are left out.") : "",
      fields, hint,
      el("p", { class: "small" }, "With promotion enabled and enough history, new teams joining near the start of a season start below average. ",
        "Use a ", el("code", {}, "season"), " column for seasons spanning two years. Otherwise each calendar year counts as a season."),
      panel);
    refresh();
  }

  async function showAdaptive(panel, about, settings) {
    const { model, sport, draws, promotion } = settings;
    const mine = open, method = promotion ? "adaptive_promotion" : "adaptive";
    const blend = model === "blend" ? { sport, draws, promotion } : null;
    const asked = blend ? { about, sport, draws } : { about };
    const key = JSON.stringify([method, asked]);
    const fixtures = el("div", { class: "gap" }), check = el("div", { class: "replay" });
    const tracker = blend && roundTracker(mine, about, blend);
    panel.replaceChildren(fixtures, ...(tracker ? [tracker.box] : []), check);
    let prior, canCompare;
    await answer(fixtures, method, asked, data => {
      prior = data.prior;
      canCompare = data.can_compare;
      putAdaptive(fixtures, data, about, promotion, blend);
      tracker?.prepare(data);
    });
    if (!check.isConnected || prior === undefined) return;
    const result = el("div", { class: "gap" });
    const run = () => {
      mine.checked.add(key);
      answer(result, method + "_bands", asked, groups => putComparison(result, groups, blend, settings, about));
    };
    check.append(el("h3", {}, "Compare with Quick replay"),
      el("p", { class: "gap" }, "Both models use results from earlier dates in this league. ",
        prior > 20 ? "Counts continue across seasons." :
          "Early comparisons need two results including a win."),
      result);
    if (mine.checked.has(key)) return run();
    if (canCompare) result.append(el("button", { type: "button", class: "main", onclick: run }, "Compare forecasts"));
    else result.append(el("p", { class: "small" }, "Add a scored game on a later date to run the comparison."));
  }

  function earlierBlanks(n) {
    return n ? el("p", { class: "small round-notice gap" },
      "Excluded " + many(n, "unscored match", "unscored matches") + " on or before the last result date. Saved rounds can still be checked.") : "";
  }

  // Compare the three models on the same fixture. Keep the top pick separate from
  // the outcome with the greatest disagreement, which can also be a draw.
  function modelGap({ quick, adaptive, blend }) {
    const gaps = blend.map((p, i) => Math.max(p, quick[i], adaptive[i]) - Math.min(p, quick[i], adaptive[i]));
    const size = Math.max(...gaps);
    return { size, index: gaps.indexOf(size) };
  }

  function matchupDialog(bands) {
    const dialog = el("dialog", { class: "match-detail", "aria-label": "Matchup forecasts" });
    const close = el("button", { type: "button", onclick: () => dialog.close() }, "Close");
    function history(best) {
      const band = bands?.find(b => best >= b.low && (best < b.high || b.high === 1));
      if (!band) return "No earlier Blend picks in this probability range.";
      const count = many(band.n, "earlier game");
      if (band.n < 10) return "Only " + count + " in the " + rangeLabel(band) +
        " range. Too few to judge how reliable these chances are.";
      return ["In " + count + " in the " + rangeLabel(band) + " range, Blend averaged ",
        el("b", {}, rate(band.forecast)), " confidence and earned ",
        el("b", {}, rate(band.observed / band.n)), " of the available credit."];
    }
    function inspect(g) {
      const ps = g.probabilities, gap = modelGap(ps);
      const labels = [g.home + " win", "Draw", g.away + " win"];
      const best = Math.max(...ps.blend);
      const picks = labels.filter((_, i) => best - ps.blend[i] <= 1e-12);
      const rows = [["blend", "Blend"], ["quick", "Quick"], ["adaptive", "Adaptive"]].map(([key, label]) =>
        el("tr", { class: key === "blend" && "focus" }, el("th", { scope: "row" }, label),
          ps[key].map(p => el("td", {}, roundPct(p)))));
      dialog.replaceChildren(
        el("div", { class: "date-heading" }, el("span", { class: "small" }, brief(g.day), g.neutral && " · Neutral ground"), close),
        el("h2", {}, g.home + " vs " + g.away),
        el("p", { class: "gap" }, picks.length > 1 ? "Joint top picks" : "Blend’s top pick"),
        el("strong", {}, listed(picks) + " · " + roundPct(best)),
        chanceBar(...ps.blend),
        el("table", { class: "round-table", "aria-label": "Match probabilities" },
          head(left("Model"), ...labels), el("tbody", {}, rows)),
        el("p", { class: "small gap" }, gap.size < 0.001 ? "All chances agree within 0.1 percentage points." :
          "Largest difference · " + labels[gap.index] + " · " + num(gap.size * 100) + " percentage points."),
        el("div", { class: "match-history" }, el("b", {}, "Similar Blend picks"),
          el("p", {}, history(best)),
          el("p", { class: "small" }, "All eligible games in this league through " + brief(g.through) +
            ". Tied picks split credit. Small groups can be misleading.")));
      dialog.showModal();
    }
    return { dialog, inspect };
  }

  function putAdaptive(fixtures, { games, prior, earlier_blanks, round_games, pick_bands }, about, promotion, blend) {
    if (!games.length) return fixtures.replaceChildren(el("p", { class: "ink" },
      "To forecast a match, add it with both scores blank on a date after the last result."), earlierBlanks(earlier_blanks));
    const before = n => n ? many(n, "earlier game") : "new to these results";
    const side = (g, key) => el("td", { class: "name" }, g[key],
      el("span", { class: "small" }, before(g[key + "_games"])),
      g.back_to_back === key && el("span", { class: "short-rest" }, "Back-to-back"));
    const detail = blend && matchupDialog(pick_bands);
    const listedGames = blend ? games.map((g, i) => ({ ...g, probabilities: round_games[i].probabilities })) : games;
    const row = g =>
      el("tr", {}, el("td", { class: "soft left" }, brief(g.date.slice(0, 10))),
        side(g, "home"), side(g, "away"),
        fixtureChances(g, { format: roundPct, inspect: detail?.inspect }));
    const source = `${many(prior, "earlier result")}${about ? " in " + about : ""} through ${day(games[0].through)}`;
    const method = blend ? "adaptive-blend" : promotion ? "adaptive-promotion" : "adaptive-league";
    const showRest = ["basketball", "ice-hockey"].includes(blend?.sport);
    const label = blend ? `Blend · ${blend.sport} · draws ${blend.draws}` : "Adaptive league";
    fixtures.replaceChildren(
      el("p", { class: prior < 20 ? "rough" : "ink" }, `Based on ${source}.`,
        prior < 20 ? " With so few results, treat these chances as rough estimates." : ""),
      earlierBlanks(earlier_blanks),
      games.some(g => g.back_to_back) && el("p", { class: "small gap" },
        "Back-to-back teams played the previous day. Blend lowers their win chance when the opponent last played 2–9 days earlier. Only completed games in this season count."),
      games.some(g => !g.home_games || !g.away_games) ?
        el("p", { class: "small gap" }, "For a debut, check the spelling of both names. The model has little evidence about a new team, and first-game forecasts can be less accurate.") : "",
      fixtureList(listedGames, blend ? "Blend forecasts" : "Adaptive forecasts",
        head(left("Date"), left("First side"), left("Second side"), "First wins", "Draw", "Second wins",
          el("th", { scope: "col" }, el("span", { class: "hidden" }, "The same as a bar"))), row),
      share(method, [label + " · Experimental" + (promotion ? " · Promotion and relegation" : ""), ...games.map(g =>
        `${g.date} ${g.home} ${roundPct(g.win)} · Draw ${roundPct(g.level)} · ${g.away} ${roundPct(g.lose)}`)].join("\n"),
        [["date", "competition", "home", "away", "home wins", "level", "away wins", "prior results", "home earlier games", "away earlier games", "promotion", "results through", "neutral",
          ...(blend ? ["method", "sport", "draws"] : []), ...(showRest ? ["back-to-back side"] : [])],
          ...games.map(g => [g.date, about, g.home, g.away, four(g.win), four(g.level), four(g.lose), g.prior, g.home_games, g.away_games, Number(promotion), g.through, Number(g.neutral),
            ...(blend ? [method, blend.sport, blend.draws] : []), ...(showRest ? [g.back_to_back || ""] : [])])], source),
      saveFixtures(games.map(g => ({ ...g, date: g.day })), method, blend),
      ...(detail ? [detail.dialog] : []));
    announce(`${blend ? "Blend" : "Adaptive"} forecasts for ${many(games.length, "game")}.`);
  }

  /* Save one date before play and score saved chances later. Round files never enter the URL.
     Keep the response text intact, including the server's exact number representation. */
  const roundMethods = { quick: "Quick", adaptive: "Adaptive", blend: "Blend", challenger: "Debut model" };
  const roundRules = { score: "Highest score wins", low_score: "Lowest score wins", elapsed: "Fastest time wins" };
  const roundGroups = { all: "All scored games", debut: "Debut · 0 vs 5+ games",
    first_scheduled: "First saved date · 0 vs 5+", limited: "1–4 vs 5+ games",
    both_new: "Both under 5 games", established: "Both with 5+ games", early: "Under 100 league results",
    changed: "Debut model differs from Blend" };
  const roundMode = mode => mode === "practice" ? "Practice" : "Prospective";
  const roundDate = r => r.saved_at.replace("T", " ").slice(0, 19) + " UTC";
  const roundSize = n => many(n, "fixture");
  const roundPct = p => p > 0 && p < 0.0005 ? "<0.1%" : p < 1 && p >= 0.9995 ? ">99.9%" : num(100 * p, 1) + "%";
  const differs = g => g.probabilities.challenger.some((p, i) => Math.abs(p - g.probabilities.blend[i]) > 1e-12);

  function viewRounds() {
    const mine = open, f = mine.found;
    const box = el("section", { class: "rounds workspace", "aria-label": "Track rounds" });
    const actions = el("div", { class: "round-actions" }), report = el("div", {});
    mine.view.append(box);
    box.append(el("h2", {}, "Track rounds"),
      el("p", {}, mine.practice
        ? "Three fictional matches. Inspect the forecasts before revealing the scores."
        : "Check the original forecasts against this CSV, or save a new round with Quick, Adaptive, Blend and Debut."),
      actions, report);
    if (mine.practice) return practiceRound(mine, actions, report);

    // Grading never needs a forecast job, even if this CSV has only one final score.
    const setup = el("div", {}, el("h3", {}, "Prepare a new round"));
    const preview = el("div", {}), prepare = el("button", { type: "button", class: "main" }, "Calculate forecasts");
    const controls = leagueFields(mine, ({ sport, draws, promotion }) => {
      ++turn;  // A new request or edited settings invalidate any unfinished preview.
      preview.replaceChildren();
      prepare.hidden = false;
      const about = mine.league;
      prepare.onclick = async () => {
        prepare.hidden = true;
        await answer(preview, promotion ? "adaptive_promotion" : "adaptive", { about, sport, draws }, data => {
          const games = data.round_games;
          const skipped = earlierBlanks(data.earlier_blanks);
          if (!games.length) {
            preview.replaceChildren(el("p", {}, "No eligible fixtures for this competition. Add a match with both scores blank after the last result."), skipped);
            return;
          }
          const through = data.games[0].through;
          preview.replaceChildren(el("p", { class: data.prior < 20 ? "round-notice" : "ink" },
            many(data.prior, "result") + " through " + day(through) + ".",
            data.prior < 20 ? " Treat these chances as rough estimates." : ""),
            skipped,
            ...prepareRound(mine.file, about, { sport, draws, promotion }, games, through));
          visit(preview);
          reveal(preview);
        });
        if (preview.querySelector(".refused")) prepare.hidden = false;
      };
    }, true);
    const later = roundFiles(mine, report, checked);
    actions.append(later, setup);
    const mixed = f.competitions.length > 1 || (f.competitions.length && f.unlabelled_results);
    const upcoming = mixed ? f.ahead : f.ahead > f.late;
    if (upcoming) {
      setup.append(controls.fields, prepare, preview);
      controls.refresh();
    } else {
      setup.append(earlierBlanks(f.late), el("p", {}, "Add the next fixtures to your full results CSV. Leave both scores blank, then reopen it and choose Track rounds."),
        el("button", { type: "button", onclick: () => showStart() }, "Open updated CSV"));
    }
    function checked(data) {
      const available = upcoming && (data.about ? f.to_come.includes(data.about) : !f.competitions.length);
      const next = available ? el("button", { type: "button", onclick: () => {
        controls.restore(data);
        visit(prepare);
        reveal(setup);
        announce("Saved sport, draw rule and promotion setting restored. Check the CSV and calculate new forecasts.");
      } }, "Use these settings for the next round") : null;
      putRoundScores(report, data, next);
    }
    if (mine.roundReport) checked(mine.roundReport);
  }

  function practiceRound(mine, actions, report) {
    const settings = { sport: "soccer", draws: "auto" };
    const before = el("div", {}), after = el("div", {}, el("h3", {}, "After play"),
      el("p", {}, "Use the same four forecasts to score every game. You can also download the JSON and results CSV to repeat the check yourself."));
    actions.append(before, after);
    // The practice JSON stays byte-for-byte identical for preview, scoring and download.
    answer(before, "adaptive_promotion", settings, data => {
      const { through, day: date } = data.games[0], games = data.round_games;
      const preview = roundPreview(games, games.find(differs) || games[0]);
      preview.open = true;
      before.replaceChildren(el("h3", {}, "Before play · " + brief(date)),
        el("p", {}, many(data.prior, "league result") + " through " + brief(through) + ". Soccer, automatic draws, promotion on."),
        preview);
      const message = el("div", { role: "status" });
      const save = el("button", { type: "button", onclick: () => use(false) }, "Save practice JSON");
      const score = el("button", { type: "button", class: "main", onclick: () => use(true) }, "Reveal practice results");
      const resultsFile = el("button", { type: "button", onclick: () =>
        saved("adaptive-results.csv", mine.practice, "text/csv") }, "Download results CSV");
      after.append(score, el("div", { class: "round-export" }, save, resultsFile), message);
      async function use(check) {
        score.disabled = save.disabled = true;
        try {
          mine.sampleRound ??= await issueRound({ ...settings, file: mine.file, promotion: 1, date, practice: 1 });
          if (!score.isConnected) return;
          if (!check) {
            downloadRound(mine.sampleRound, date);
            message.textContent = "Practice round ready. Keep this JSON with the results CSV.";
            return;
          }
          if (!mine.practiceReport) {
            const file = new File([mine.practice], "adaptive-results.csv", { type: "text/csv" });
            const results = await program.open(file);
            if (!score.isConnected) return;
            mine.practiceReport = await program.scoreRounds(results.file, JSON.stringify([mine.sampleRound]));
          }
          if (score.isConnected) showResults();
        } catch (why) {
          if (score.isConnected) message.replaceChildren(refusal(why));
        } finally { score.disabled = save.disabled = false; }
      }
      function showResults() {
        score.hidden = true;
        message.replaceChildren();
        putRoundScores(report, mine.practiceReport, el("button", { type: "button", onclick: () => showStart() }, "Try your own CSV"));
        visit(report.querySelector("h3, h4"));
        reveal(report);
      }
      if (mine.practiceReport) showResults();
    });
  }

  function roundTracker(mine, about, blend) {
    const setup = el("div", { hidden: true }), report = el("div", {});
    const later = roundFiles(mine, report, data => putRoundScores(report, data));
    const box = el("section", { class: "rounds", "aria-label": "Track forecasts" },
      el("h3", {}, "Track forecasts"),
      el("p", {}, "Compare Quick, Adaptive, Blend and the experimental Debut model on the same fixtures. Debut means zero games in the results used for that forecast. The model can adjust Blend only against a side with at least five games."),
      el("div", { class: "round-actions" }, setup, later), report);
    return { box, prepare: data => {
      const games = data.round_games;
      if (!games.length) return;
      setup.hidden = false;
      setup.replaceChildren(el("h4", {}, "Before play"),
        ...prepareRound(mine.file, about, blend, games, data.games[0].through));
    } };
  }

  function roundFiles(mine, report, checked) {
    const message = el("p", { class: "small", role: "status" });
    const input = el("input", { type: "file", accept: ".json,application/json", multiple: true, onchange: grade });
    const folder = el("input", { type: "file", webkitdirectory: true, onchange: grade });
    const folders = "webkitdirectory" in input;
    const box = el("div", {},
      el(mine.tab === "rounds" ? "h3" : "h4", {}, "Check saved rounds"),
      el("p", {}, "Results file ", el("b", {}, mine.found.name), ". Choose round JSON files for the same competition and settings. Keep practice separate."),
      el("div", { class: "round-export" },
        el("label", { class: "file" }, "Choose saved rounds", input),
        folders ? el("label", { class: "file folder" }, "Choose folder", folder) : null),
      message,
      el("p", {}, folders ? "A folder checks only its top-level JSON files. " : "",
        "Original files stay on this computer. No models are refitted."));
    async function grade(event) {
      const source = event.currentTarget;
      if (!source.files.length) return;
      const files = Array.from(source.files).filter(file => source !== folder ||
        (file.webkitRelativePath.split("/").length === 2 && /\.json$/i.test(file.name)));
      source.value = "";
      input.disabled = folder.disabled = true;
      mine.roundReport = null;
      report.replaceChildren();
      message.textContent = "Checking saved rounds…";
      try {
        if (!files.length) throw new Refused({ refused: "No round JSON files here. Choose the folder containing the files, or select them individually." });
        const tooLarge = new Refused({ refused: "Select fewer rounds at a time. The combined request must fit in " + (begin.largest >> 20) + " MB." });
        if (files.reduce((n, file) => n + file.size, 0) > begin.largest) throw tooLarge;
        const texts = [];
        for (const file of files) {
          if (!box.isConnected) return;
          try { texts.push(new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer())); }
          catch { throw new Refused({ refused: "Could not read " + file.name + ". Choose the original round JSON file." }); }
        }
        const body = JSON.stringify(texts);
        if (new Blob([body]).size > begin.largest) throw tooLarge;
        if (!box.isConnected) return;
        const data = await program.scoreRounds(mine.file, body);
        if (!box.isConnected) return;
        mine.roundReport = data;
        checked(data);
        message.textContent = many(data.rounds, "round") + " checked.";
        visit(report.querySelector("h3, h4"));
        reveal(report);
      } catch (why) {
        if (box.isConnected) {
          const index = /^Round (\d+) could not be read/.exec(why.message);
          const issue = index && files[Number(index[1]) - 1];
          message.textContent = issue ? "Check " + issue.name : "";
          const problem = refusal(why);
          report.replaceChildren(problem);
          visit(problem);
          reveal(problem);
        }
      } finally { input.disabled = folder.disabled = false; }
    }
    return box;
  }

  async function issueRound(chosen) {
    const text = await program.round(chosen);
    const r = JSON.parse(text);
    if (!r?.id || !r.games?.length)
      throw new Refused({ refused: "No round was saved. Wait for the Blend forecasts to finish and try again." });
    return text;
  }

  function downloadRound(text, date) {
    const r = JSON.parse(text);
    const filename = `statseye-${r.mode}-${date}-${r.id.slice(0, 12)}.json`;
    saved(filename, text, "application/json");
    return [el("b", {}, roundMode(r.mode) + " round · " + roundSize(r.games.length)),
      el("p", {}, roundDate(r)), el("p", {}, filename)];
  }

  function prepareRound(file, about, blend, games, through) {
    const dates = new Map();
    for (const g of games) {
      if (!dates.has(g.date)) dates.set(g.date, []);
      dates.get(g.date).push(g);
    }
    const all = Array.from(dates.keys()).sort();
    let date = all.find(d => d > begin.today) || all[0];
    const receipt = el("div", { class: "round-receipt", role: "status" }), preview = el("div", {});
    const note = el("p", { id: "round-date-" + ++ids });
    const practice = ticked("Practice with historical dates", false, checkDate);
    practice.control.setAttribute("aria-describedby", note.id);
    const button = el("button", { type: "button", class: "main", "aria-describedby": note.id, onclick: download }, "Save round JSON");
    const choice = chooser("Fixture date", all.map(d => [d, brief(d) + " · " + roundSize(dates.get(d).length)]),
      date, selectDate);
    function checkDate() {
      const needsPractice = date <= begin.today || through > begin.today;
      button.disabled = needsPractice && !practice.control.checked;
      note.textContent = practice.control.checked ?
        "Practice only. Keep these files separate from prospective rounds." :
        through > begin.today ? "Your results include a future date. Check the scores or use practice." :
        needsPractice ? "Use practice for this date. Prospective rounds must be after " + day(begin.today) + " (today in UTC)." :
        "Save before the fixture date in UTC. Keep the original file. The recorded time alone cannot prove when you predicted.";
      receipt.replaceChildren();
    }
    function selectDate(value) {
      date = value;
      checkDate();
      const fixtures = dates.get(date);
      const changed = fixtures.filter(differs), first = changed[0] || fixtures[0];
      const side = first.home_games ? 2 : 0;
      preview.replaceChildren(changed.length ?
        el("p", {}, "The Debut model differs on ", many(changed.length, "game"), ". ",
          el("b", {}, side ? first.away : first.home), " to win · Blend ", roundPct(first.probabilities.blend[side]),
          " · Debut model ", roundPct(first.probabilities.challenger[side])) :
        el("p", {}, "The Debut model matches Blend on this date."), roundPreview(fixtures, first));
    }
    async function download() {
      const chosen = { file, about, sport: blend.sport, draws: blend.draws, promotion: Number(blend.promotion), date,
        practice: practice.control.checked ? 1 : undefined };
      const controls = [button, practice.control, choice.querySelector("select")];
      for (const c of controls) c.disabled = true;
      receipt.textContent = "Preparing round…";
      try {
        const text = await issueRound(chosen);
        if (button.isConnected) receipt.replaceChildren(...downloadRound(text, date));
      } catch (why) {
        if (button.isConnected) receipt.replaceChildren(refusal(why));
      } finally {
        for (const c of controls) c.disabled = false;
      }
    }
    selectDate(date);
    return [choice,
      all.length > 1 ? el("p", {}, "All dates use results through ", day(through),
        ". Add earlier scores and reopen the CSV before saving each new date. Otherwise the same side can count as a debut more than once.") : "",
      preview, practice, note, button, receipt];
  }

  function roundPreview(games, first) {
    let selected = first;
    const table = el("div", {});
    function draw() {
      table.replaceChildren(el("p", {}, "First side ", el("b", {}, selected.home), " · Second side ", el("b", {}, selected.away)),
        roundChances(selected));
    }
    draw();
    return el("details", {}, el("summary", {}, "Preview all four models"),
      games.length > 1 ? chooser("Fixture to preview", games.map((g, i) => [String(i), g.home + " vs " + g.away]),
        String(games.indexOf(first)), v => { selected = games[Number(v)]; draw(); }) : null, table);
  }

  function roundChances(game) {
    return el("table", { class: "round-table", "aria-label": "Forecast probabilities for " + game.home + " vs " + game.away },
      head(left("Model"), "First wins", "Draw", "Second wins"),
      el("tbody", {}, Object.entries(roundMethods).map(([key, label]) =>
        el("tr", {}, el("th", { scope: "row" }, label),
          game.probabilities[key].map(p => el("td", {}, roundPct(p)))))));
  }

  function putRoundScores(report, t, next = null) {
    const ids = new Map(t.games.map(g => [g.round_id, roundDate(g)]));
    const outcome = g => ({ home: "First won", away: "Second won", draw: "Draw" }[g.outcome] ||
      (g.status === "unmatched" ? "Unmatched" : "Unplayed"));
    const group = el("div", {});
    const choices = Object.entries(roundGroups).filter(([k]) => t.groups[k]?.n)
      .map(([k, name]) => [k, name + " · " + many(t.groups[k].n, "game")]);
    function choose(key) {
      const g = t.groups[key];
      group.replaceChildren(el("table", { class: "round-table", "aria-label": "Model scores" },
        head(left("Model"), "Half Brier", "Log loss", "Correct picks"),
        el("tbody", {}, Object.entries(roundMethods).map(([m, name]) =>
          el("tr", {}, el("th", { scope: "row" }, name), el("td", {}, num(g[m].brier, 6)),
            el("td", {}, num(g[m].log, 4)), el("td", {}, num(g[m].accuracy * 100, 1) + "%"))))),
        key === "first_scheduled" ? el("p", { class: "small" },
          "An earlier fixture against another newcomer still sets the first date, even without a result.") : "",
        el("p", { class: "small" }, "Lower half Brier and log loss mean better probabilities. Higher correct picks are better. Tied picks share credit."),
        el("p", { class: "small" }, roundGroups[key], " · ", el("b", {}, many(g.n, "completed game")),
          ". Small samples can be misleading. Compare several rounds before drawing conclusions."));
      announce("Showing " + roundGroups[key] + " for " + many(g.n, "game") + ".");
    }
    const methods = Object.keys(roundMethods);
    function scoresCsv() {
      const rows = [["group", "games", "model", "half Brier", "log loss", "accuracy", "mode", "competition", "sport", "draws", "promotion",
        "result rule", "model set", "experience basis"],
        ...choices.flatMap(([key]) => methods.map(m => {
          const g = t.groups[key];
          return [roundGroups[key], g.n, roundMethods[m], g[m].brier, g[m].log, g[m].accuracy, t.mode, t.about, t.sport, t.draws, Number(t.promotion),
            t.result_rule, t.model_set, "League results at forecast time"];
        }))];
      saved("statseye-" + t.mode + "-scores.csv", "\ufeff" + csv(rows), "text/csv");
    }
    function gamesCsv() {
      const rows = [["date", "competition", "home", "away", "status", "outcome", "experience at forecast time", "home earlier games", "away earlier games",
        ...methods.flatMap(m => ["home", "draw", "away"].map(side => roundMethods[m] + " " + side)),
        "round ID", "saved at", "results through", "mode", "neutral", "season", "prior results",
        "sport", "draws", "promotion", "result rule", "model set", "Debut model differs from Blend", roundGroups.first_scheduled],
        ...t.games.map(g => [g.date, t.about, g.home, g.away, g.status, g.outcome, roundGroups[g.group], g.home_games, g.away_games,
          ...methods.flatMap(m => g.probabilities[m]), g.round_id, g.saved_at, g.through, t.mode, Number(g.neutral), g.season, g.prior,
          t.sport, t.draws, Number(t.promotion), t.result_rule, t.model_set, Number(differs(g)), Number(g.first_scheduled)])];
      saved("statseye-" + t.mode + "-games.csv", "\ufeff" + csv(rows), "text/csv");
    }
    const cutoffs = Array.from(new Set(t.games.map(g => g.through))).sort();
    const through = cutoffs.length === 1 ? "Results through " + day(cutoffs[0]) :
      "Result cutoffs from " + brief(cutoffs[0]) + " to " + brief(cutoffs.at(-1));
    const counts = [["Scored", t.scored], ["Unplayed", t.unplayed], ["Unmatched", t.unmatched]];
    report.replaceChildren(el("div", { class: "round-report" },
      el(open.tab === "rounds" ? "h3" : "h4", {}, roundMode(t.mode) + " results" + (t.about ? " · " + t.about : "")),
      el("p", {}, [many(t.rounds, "round"), t.sport, roundRules[t.result_rule], "draws " + t.draws,
        "promotion " + (t.promotion ? "on" : "off")].join(" · ")),
      el("p", { class: "small" }, through, ". ", t.unmatched || t.unplayed ? "Only scored fixtures count." : "Every fixture has a result."),
      el("dl", { class: "facts results" }, counts.map(([name, n]) => el("div", {}, el("dt", {}, name), el("dd", {}, n.toLocaleString("en"))))),
      t.repeated ? el("p", { class: "small" }, many(t.repeated, "repeat") + " ignored.") : null,
      t.warnings.map(s => el("p", { class: "round-notice" }, s)),
      next,
      t.scored ? [
        el("p", {}, "The Debut model differed from Blend on " + many(t.changed, "scored game") + "."),
        chooser("Scored games to compare", choices, "all", choose), group,
      ] : el("p", {}, "No completed games matched. Open an updated results CSV and choose these rounds again."),
      roundGames(t.games, outcome, open.tab === "rounds"),
      el("details", {}, el("summary", {}, "Round IDs and recorded times"),
        el("p", { class: "small" }, "These rounds supplied the forecasts for the games above. File checks can detect edits. The recorded time alone cannot prove when forecasts were made."),
        Array.from(ids, ([id, when]) => el("p", { class: "small" }, when, " · ", el("code", {}, id)))),
      el("div", { class: "round-export" },
        t.scored ? el("button", { type: "button", onclick: scoresCsv }, "Download all scores CSV") : null,
        el("button", { type: "button", onclick: gamesCsv }, "Download all games CSV"))));
    if (t.scored) choose("all");
  }

  function roundGames(games, outcome, expanded) {
    const list = el("div", {}), more = el("div", {});
    let status = "all";
    function show() {
      const selected = games.filter(g => status === "all" || g.status === status);
      list.replaceChildren();
      let next = 0;
      const add = () => {
        for (const g of selected.slice(next, next + 20)) {
          list.append(el("details", { class: "round-game" },
            el("summary", {}, el("b", {}, g.home + " vs " + g.away), " · " + brief(g.date) + " · " + outcome(g)),
            el("p", { class: "small" }, g.home + " · " + many(g.home_games, "earlier game") + " / " + g.away + " · " + many(g.away_games, "earlier game"),
              g.first_scheduled ? " · First saved date for the newcomer" : ""),
            roundChances(g),
            el("p", { class: "small" }, many(g.prior, "league result") + " through " + day(g.through) + " · Round " + g.round_id.slice(0, 12))));
        }
        next += 20;
        more.replaceChildren(next < selected.length ? el("button", { type: "button", onclick: add }, "Show more games") : "");
      };
      add();
    }
    const choices = [["all", "All games"], ["scored", "Scored"], ["unplayed", "Unplayed"], ["unmatched", "Unmatched"]]
      .filter(([key]) => key === "all" || games.some(g => g.status === key));
    const details = el("details", { open: expanded }, el("summary", {}, "Review all saved games"),
      chooser("Match status", choices, status, key => { status = key; show(); }), list, more);
    if (expanded) show();
    else details.addEventListener("toggle", () => { if (details.open && !list.childElementCount) show(); });
    return details;
  }

  function inspectLeagueDates(dates, model, initial) {
    const info = el("p", { class: "small" }), view = el("div", {});
    const label = el("b", { class: "ink", "aria-live": "polite" });
    const index = dates.findIndex(d => d.date === initial);
    const slider = el("input", { type: "range", min: 0, max: dates.length - 1, step: 1,
      "aria-label": "Date to inspect", oninput: () => show(slider.valueAsNumber) });
    const move = (step, name) => el("button", { type: "button", "aria-label": name,
      onclick: () => show(slider.valueAsNumber + step) }, step < 0 ? "←" : "→");
    const previous = move(-1, "Previous date"), next = move(1, "Next date");
    const controls = el("div", { class: "date-slider" }, previous, slider, next);
    const reset = el("button", { type: "button", class: "plain", onclick: () => show(index),
      "aria-label": "Reset date to " + brief(initial) }, "Reset date");
    const bar = (name, value) => {
      const fill = el("i", {});
      fill.style.width = value * 100 + "%";
      return el("div", { class: "date-error" }, name,
        el("span", { "aria-hidden": "true" }, fill), el("b", {}, num(value, 6)));
    };
    function show(i) {
      const d = dates[i], g = d.example;
      label.textContent = day(d.date);
      slider.value = i;
      slider.setAttribute("aria-valuetext", label.textContent);
      const active = document.activeElement;
      previous.disabled = !i;
      next.disabled = i === dates.length - 1;
      if ((previous.disabled && active === previous) || (next.disabled && active === next) ||
          (i === index && active === reset)) visit(slider);
      reset.hidden = i === index;
      info.textContent = many(d.n, "game") + " · " + many(d.prior, "earlier result") + " · Mean half Brier";
      const identity = [g.game_id && "Game " + g.game_id, g.when !== d.date && g.when,
        g.neutral && "Neutral ground"].filter(Boolean).join(" · ");
      const outcome = g.outcome === 1 ? "Draw" : (g.outcome === 0 ? g.home : g.away) + " won";
      const row = (name, j) => el("tr", { class: j === g.outcome && "focus" },
        el("th", { class: "name", scope: "row" }, name, j === g.outcome && el("small", {}, "Actual result")),
        el("td", {}, roundPct(g.selected[j])), el("td", {}, roundPct(g.quick[j])));
      view.replaceChildren(bar(model, d.adaptive), bar("Quick", d.quick),
        el("p", { class: "small gap" }, d.n === 1 ? "Only game on this date" :
          "Game with the largest difference in half Brier scores"),
        el("h4", {}, g.home + " vs " + g.away + " · " + outcome),
        identity && el("p", { class: "small" }, identity),
        el("table", { "aria-label": "Forecasts for " + g.home + " vs " + g.away },
          head(left("Outcome"), model, "Quick"),
          el("tbody", {}, row(g.home + " win", 0), row("Draw", 1), row(g.away + " win", 2)),
          el("tfoot", {}, el("tr", {}, el("th", { class: "name", scope: "row" }, "Half Brier"),
            el("td", {}, num(g.selected_error, 6)), el("td", {}, num(g.quick_error, 6))))));
    }
    show(index);
    return el("div", { class: "date-inspector outcomes" },
      el("div", { class: "date-heading" }, label, dates.length > 1 && reset),
      dates.length > 1 && controls, info, view);
  }

  function leagueDates(group, daily, model, about, blend, promotion) {
    const gap = group.adaptive - group.quick, range = group.omission;
    const lead = num(gap, 6) === "0.000000" ? "The average errors are within 0.000001." :
      `${gap < 0 ? model : "Quick"} had lower error by ${num(Math.abs(gap), 6)} per game.`;
    let sensitivity = "Only one date was checked. Add later results to check whether the lead holds.";
    if (range) {
      const opposite = gap < 0 ? "high" : "low";
      const without = brief(range[opposite + "_date"]);
      if (num(gap, 6) === "0.000000") sensitivity = "The difference is too small to call a lead.";
      else if (num(range[opposite], 6) === "0.000000")
        sensitivity = `Leaving out ${without} brings the average errors within 0.000001.`;
      else if (gap * range[opposite] < 0)
        sensitivity = `Leaving out ${without} puts ${gap < 0 ? "Quick" : model} ahead.`;
      else sensitivity = "The same model leads after leaving out any one date.";
    }
    // Open on the date cited in the lead, then browse only this history range.
    const initial = range ? (gap < 0 ? range.high_date : range.low_date) : group.first;
    const inspector = el("div", {});
    const selected = () => daily.filter(d => d.date >= group.first && d.date <= group.last);
    const download = () => {
      const rows = [["competition", "date", "earlier results", "games", model + " half Brier", "Quick half Brier",
        "sport", "draw rule", "promotion", "largest gap home", "largest gap away", "when", "game ID",
        "neutral", "actual outcome", ...[model, "Quick"].flatMap(m =>
          ["home", "draw", "away", "half Brier"].map(k => "game " + m + " " + k))],
        ...selected().map(d => {
          const g = d.example;
          return [about, d.date, d.prior, d.n, d.adaptive, d.quick, blend?.sport, blend?.draws,
            Number(promotion), g.home, g.away, g.when, g.game_id, Number(g.neutral),
            ["home", "draw", "away"][g.outcome], ...g.selected, g.selected_error, ...g.quick, g.quick_error];
        })];
      saved(model.toLowerCase() + "-dates.csv", "\ufeff" + csv(rows), "text/csv");
    };
    const scores = (label, g) => el("tr", {}, el("th", { class: "name", scope: "row" }, label),
      el("td", {}, num(g.adaptive, 6)), el("td", {}, num(g.quick, 6)));
    const details = el("details", { class: "periods" }, el("summary", {}, "Compare by date"),
      range ? [
        el("p", { class: "small" }, "Each game counts equally in the main table. Giving each date equal weight reduces the influence of busy days."),
        el("table", { "aria-label": "Half Brier by game and by date" },
          head(left("Equal weight"), model, "Quick"), el("tbody", {},
            scores("Per game", group), scores("Per date", group.by_date))),
        el("p", { class: "small gap" }, "Leaving out one date at a time keeps the original forecasts fixed. ",
          `The difference (${model} minus Quick) ranges from ${num(range.low, 6)} without ${brief(range.low_date)} to ${num(range.high, 6)} without ${brief(range.high_date)}. Negative values favour ${model}.`),
      ] : null,
      inspector,
      el("button", { type: "button", class: "plain", onclick: download }, "Download daily scores CSV"));
    details.addEventListener("toggle", () => {
      if (details.open && !inspector.childElementCount)
        inspector.append(inspectLeagueDates(selected(), model, initial));
    });
    return { lead, sensitivity, details };
  }

  function leaguePicks(model, about, blend, promotion) {
    const models = [["selected", model], ["quick", "Quick"]];
    const cards = el("div", { class: "pick-rates" }), table = el("div", {});
    let group, chosen = "selected";
    function card(key, name) {
      const p = group.picks[key], actual = pickActual(p);
      const bar = el("i", {}), marker = el("i", {});
      bar.style.width = actual * 100 + "%";
      marker.style.left = p.forecast * 100 + "%";
      return el("div", {}, el("b", {}, name), el("strong", {}, rate(actual)),
        el("div", { class: "pick-meter", "aria-hidden": "true" }, bar, marker),
        el("span", { class: "small" }, credit(p.observed) + " / " + p.n.toLocaleString("en")),
        el("span", { class: "small" }, "Forecast " + rate(p.forecast)));
    }
    function show(key) {
      chosen = key;
      const name = key === "quick" ? "Quick" : model;
      table.replaceChildren(calibrationTable(name + " top picks", group.picks[key].bands, "Credit / games"));
    }
    function download() {
      const rows = [["competition", "first date", "last date", "model", "chance from", "chance to",
        "games", "mean forecast", "correct credit", "actual rate", "sport", "draw rule", "promotion"],
        ...models.flatMap(([key, name]) => group.picks[key].bands.map(b =>
          [about, group.first, group.last, name, b.low, b.high, b.n, b.forecast, b.observed, b.observed / b.n,
            blend?.sport, blend?.draws, Number(promotion)]))];
      saved(model.toLowerCase() + "-picks.csv", "\ufeff" + csv(rows), "text/csv");
    }
    const details = el("details", { class: "pick-bands" }, el("summary", {}, "Check confidence by range"),
      chooser("Show top picks for", models, chosen, show), table,
      el("p", { class: "small gap" }, rangeNote),
      el("button", { type: "button", class: "plain", onclick: download }, "Download both models’ picks CSV"));
    details.addEventListener("toggle", () => { if (details.open) show(chosen); });
    const box = el("section", { class: "league-picks", "aria-label": "Correct top picks" },
      el("h4", {}, "Correct top picks"), cards,
      el("p", { class: "small" }, "The bar shows how often the most likely outcome happened. The line marks its average forecast chance. Tied picks split credit."),
      details);
    return { box, update(value) {
      group = value;
      cards.replaceChildren(...models.map(([key, name]) => card(key, name)));
      if (details.open) show(chosen);
    } };
  }

  function putComparison(result, groups, blend, settings, about) {
    const choices = [
      ["standard", "20+ · Standard replay"], ["2-19", "2–19 · Opening games"],
      ["20-99", "20–99"], ["100+", "100+"], ["all", "2+ · All eligible games"],
    ].filter(([key]) => groups[key] && (key !== "all" || (groups.standard && groups["2-19"])));
    const sample = el("p", { class: "small" }), note = el("p", { class: "small gap" });
    const model = blend ? "Blend" : "Adaptive";
    const picks = leaguePicks(model, about, blend, settings.promotion);
    const rest = el("p", { class: "small gap" });
    const body = el("tbody", {}), readout = el("div", { class: "league-lead" });
    const dates = el("div", {}), caution = el("p", { class: "small gap" });
    const labels = { "2-19": "2–19 earlier league games", "20-99": "20–99 earlier league games",
      "100+": "100+ earlier league games" };
    const sides = { both_new: "Both under 5 games", debut: "Debut vs 5+ games", limited: "1–4 vs 5+ games", established: "Both with 5+ games" };
    function show(key) {
      // Keep the same range when comparing another model in this league.
      settings.range = key;
      const group = groups[key], extra = groups.all.n - group.n;
      const count = `${many(group.n, "game")} on ${many(group.dates, "date")}`;
      sample.replaceChildren(el("b", { class: "ink" }, count), ` · ${many(groups.warmup, "game")} used only for training`,
        extra ? ` · ${extra.toLocaleString("en")} outside this range` : "");
      const rows = [["All games", group]], shared = [];
      // When all games fall in one band, label the sample instead of repeating the scores.
      const add = (label, g) => {
        if (!g) return;
        if (g.n === group.n) shared.push(label);
        else rows.push([label, g]);
      };
      if (key === "standard" || key === "all") {
        for (const [band, label] of Object.entries(labels))
          if (key === "all" || band !== "2-19") add(label, groups[band]);
      }
      for (const [kind, label] of Object.entries(sides)) add(label, group.experience[kind]);
      add("After a change in form", group.swing);
      const effect = group.back_to_back;
      rest.hidden = !effect;
      if (effect) rest.replaceChildren(el("b", { class: "ink" }, "Back-to-back adjustment. "),
        `Across ${many(effect.n, "affected game")}, Blend’s half Brier score was ${num(effect.after, 6)} with the adjustment and ${num(effect.before, 6)} without it.`);
      picks.update(group);
      body.replaceChildren(...rows.map(([label, g]) =>
        el("tr", {}, el("th", { scope: "row", class: "name" }, label),
          el("td", {}, g.n.toLocaleString("en")), el("td", {}, num(g.adaptive, 6)), el("td", {}, num(g.quick, 6)))));
      note.hidden = !shared.length;
      note.textContent = shared.join(" · ");
      const { lead, sensitivity, details } = leagueDates(group, groups.daily, model, about, blend, settings.promotion);
      readout.replaceChildren(el("b", {}, lead), el("span", { class: "small" }, sensitivity));
      details.open = !!dates.querySelector("details[open]");
      dates.replaceChildren(details);
      caution.replaceChildren("A few games can be misleading.",
        rows.length > 1 ? " Groups can overlap." : "",
        group.swing ? " The form comparison requires 15 earlier games this season for both teams. At least one team’s win rate shifted by 40 percentage points or more over the last five games compared with the previous ten. Draws count as half a win. A swing can happen by chance." : "");
      announce(`Compared forecasts for ${count}. ${lead} ${sensitivity}`);
    }
    const start = choices.some(([key]) => key === settings.range) ? settings.range : choices[0][0];
    result.replaceChildren(el("div", { class: "fields" },
      chooser("Earlier league results", choices, start, show), sample), readout,
      el("p", { class: "small gap" }, "Lower half Brier scores mean more accurate probabilities."),
      scroll("Half Brier scores", el("table", { class: "league-scores" },
        head(left("Games checked"), "Count", model, "Quick replay"), body)),
      note, rest, caution, picks.box, dates);
    show(start);
  }

  /* Strengths -------------------------------------------------------------------------------------- */

  function viewSides() {
    const box = el("div", {}), tools = el("div", { class: "tools" }, competition(() => ask()));
    const ask = () => answer(box, "sides", { about: open.about }, (t) => {
      const HELD = 1.2816, ends = t.sides.flatMap((s) => [s.strength - HELD * s.doubt, s.strength + HELD * s.doubt]);
      const low = Math.min(0, ...ends), high = Math.max(0, ...ends), at = (x) => `${((x - low) / (high - low || 1)) * 100}%`;
      const level = t.sides.some((s) => s.level), body = el("tbody", {}), more = el("div", { class: "gap" });
      const places = Math.max(t.digits, Math.max(...t.sides.map((s) => Math.abs(s.strength))) < 3 ? 2 : 1), sign = (x) => { const s = num(x, places); return x > 0 && +s ? "+" + s : s; };
      /* Somebody who went down, or stopped, is still told of. */
      const gone = (s) => s.last && Date.parse(t.date) - Date.parse(s.last) > 150 * 864e5;
      /* A real league is learned from many seasons. Who left it is there for whoever looks for them. */
      const former = open.real ? t.sides.filter(gone) : [], all = former.length && former.length < t.sides.length ? [...t.sides.filter((s) => !gone(s)), ...former] : t.sides;
      const ranked = all.map((s, k) => ({ s, k, name: plain(s.name) })), here = all === t.sides ? ranked : ranked.slice(0, -former.length);
      const draw = text => previewList(body, text ? ranked.filter(item => item.name.includes(text)) : here, more, ({ s, k }) => {
        const reach = (more) => {
          const line = el("i", { class: "line" }), dot = el("i", { class: "dot" }), axis = el("i", { class: "axis" });
          axis.style.left = at(0); dot.style.left = at(s.strength); line.style.left = at(s.strength - HELD * s.doubt); line.style.right = `calc(100% - ${at(s.strength + HELD * s.doubt)})`;
          return el("div", { class: `reach ${more}`, "aria-hidden": "true" }, axis, line, dot);
        };
        /* On a narrow page the drawing stands below the name, where all of it is in view. */
        return el("tr", {}, el("td", { class: "soft left" }, k < here.length ? String(k + 1) : "\u2013"), el("td", { class: "name" }, s.name, gone(s) ? el("span", { class: "small" }, ` last played ${brief(s.last)}`) : null,
          el("span", { class: "small record" }, `${many(s.games, "game")}, ${level ? `${s.won}\u2013${s.level}\u2013${s.lost}` : `${s.won}\u2013${s.lost}`}`), reach("under")), el("td", {}, sign(s.strength)), el("td", { class: "soft" }, `\u00b1${num(HELD * s.doubt, places)}`),
          el("td", { class: "drawn" }, reach("own")), el("td", { class: "soft" }, String(s.games)), el("td", { class: "soft" }, level ? `${s.won}\u2013${s.level}\u2013${s.lost}` : `${s.won}\u2013${s.lost}`), el("td", { class: "soft" }, brief(s.last)));
      });
      draw("");
      const caution = "The model’s 80% strength ranges can be too narrow. In simulated leagues they often missed the true team strength.";
      box.replaceChildren(
        el("p", { class: "ink" }, `${t.people ? "Players" : "Sides"} by strength after the last game, ${day(t.date)}. Each dot is an estimate and the line shows its range.`),
        el("p", { class: "gap" }, caution),
        t.sides.length > 12 || here.length < ranked.length ? el("div", { class: "tools gap" }, searched("Find a name", draw)) : "",
        here.length < ranked.length ? el("p", { class: "small gap" }, `${many(former.length, "side")} that left the league ${former.length === 1 ? "is" : "are"} not listed. Find ${former.length === 1 ? "it" : "them"} by name.`) : "",
        scroll("Strengths", el("table", { class: "gap sides" }, head(left("#"), left(t.people ? "Player" : "Side"), "Strength", "Doubt", el("th", { scope: "col", class: "drawn" }, el("span", { class: "hidden" }, "The same as a drawing")), "Games", level ? "Won\u2013level\u2013lost" : "Won\u2013lost", "Last game"), body)), more,
        el("ul", { class: "notes gap" },
          el("li", {}, t.margin ? "Strength is in points of margin. Only the gap between two means something: it is about the margin to expect on neutral ground." + (t.ground ? " What a game is played on comes on top of that." : "") : "Ratings use match outcomes, so strength is on a scale of its own. Only the order and the gaps mean something."),
          el("li", {}, "Where the lines of two reach far into each other, the file does not settle which is the stronger."),
          t.margin ? el("li", {}, "Gaps come out somewhat too small, as routs are counted for less than they were.") : null),
        share("strengths", [caution, ...t.sides.map((s, k) => `${k + 1}. ${s.name} ${sign(s.strength)} (\u00b1${num(HELD * s.doubt, places)})`)].join("\n"),
          [["rank", "name", "strength", "model 80% range from", "model 80% range to", "games", "won", "level", "lost", "last game"], ...t.sides.map((s, k) => [k + 1, s.name, ...[s.strength, s.strength - HELD * s.doubt, s.strength + HELD * s.doubt].map((x) => +x.toFixed(places + 3)), s.games, s.won, s.level, s.lost, s.last])]));
    });
    open.view.append(tools.children.length ? tools : "", box);
    ask();
  }

  /* Check past results ---------------------------------------------------------------------- */

  function viewHistory() {
    const mine = open, some = mine.found.scored_competitions || [], box = el("div", { class: "replay" });
    if (mine.checkAbout === undefined) mine.checkAbout = some.includes(mine.about) ? mine.about : some[0] || "";
    const races = mine.found.kind === "races";
    const note = el("p", { class: "small gap" });
    const key = () => JSON.stringify([!!mine.refit, mine.checkAbout]);
    const run = () => {
      const about = mine.checkAbout;
      mine.checked.add(key());
      // A lone competition has no picker in Games to come and uses its default fit.
      const selection = mine.refit && mine.found.competitions.length < 2 ? "" : about;
      answer(box, mine.refit ? "fixture_history" : "history", { about: selection }, (t) => putHistory(box, t, about));
    };
    const show = () => {
      turn++;
      note.textContent = races ? "This replay uses finishing places. Extra columns used for upcoming events are left out."
        : mine.refit ? "Refits the Games to come model for each date. This can take much longer. Only include starting line-ups and known values that were available before play."
          : "Quick replay uses scores and periodic refits. Its probabilities can differ from Games to come.";
      if (recorded || mine.checked.has(key())) return run();
      box.replaceChildren(el("button", { type: "button", class: "main", onclick: run }, "Run check"));
    };
    const tools = el("div", { class: "tools gap" },
      some.length > 1 ? chooser("Competition", some.map((c) => [c, c]), mine.checkAbout,
        (value) => { mine.checkAbout = value; show(); }) : null,
      !recorded && !races ? chooser("Replay method", [["quick", "Quick replay"], ["refit", "Refit each date"]],
        mine.refit ? "refit" : "quick", value => { mine.refit = value === "refit"; show(); }) : null);
    mine.view.append(el("div", {},
      el("h2", {}, "How well did the forecasts hold up?"),
      el("p", { class: "gap" }, races
        ? `After at least ${begin.minimum_fields} completed events, StatsEye estimates each starter’s chance of winning from places on earlier dates.`
        : "After at least 20 results, StatsEye predicts each day’s games from earlier dates. This checks individual games, leaving out title chances."),
      some.length && mine.found.unlabelled_results ? el("p", { class: "small gap" },
        `Results with no competition name are excluded from scoring (${mine.found.unlabelled_results}).`) : null,
      tools.children.length ? tools : null, note, box));
    show();
  }

  const pickActual = (top) => top.observed / top.n;
  const pickGap = (top) => pickActual(top) - top.forecast;
  const periodCount = (p, unit) => `${many(p.scored, unit)} on ${many(p.dates, "date")}`;

  // Highlight ties at the precision shown, keeping the full scores in the CSV.
  const lowestScore = (p, methods) => Math.min(...methods.map(([key]) => four(p[key])));
  function scoreTable(title, methods, headers, columns, highlight) {
    const lowest = columns.map((p) => lowestScore(p, methods));
    return el("table", { class: "gap", "aria-label": title },
      head(left("Method"), headers),
      el("tbody", {}, methods.map(([key, label]) => el("tr", {},
        el("th", { scope: "row", class: "name" }, label),
        columns.map((p, i) => {
          const score = num(p[key], 4);
          return el("td", {}, highlight && four(p[key]) === lowest[i] ? el("strong", {}, score) : score);
        })))));
  }

  function dailyRows(t, about, methods) {
    const dates = new Map();
    for (const e of t.events) {
      if (!dates.has(e.date)) dates.set(e.date, []);
      dates.get(e.date).push(e);
    }
    return [
      ["competition", "date", "events", "share of events", "share of dates",
        ...methods.map(([, label]) => label + " half Brier")],
      ...Array.from(dates, ([date, events]) => [about, date, events.length, events.length / t.scored,
        1 / t.dates, ...methods.map(([, , error]) =>
          events.reduce((sum, e) => sum + e[error], 0) / events.length)]),
    ];
  }

  function dateComparison(t, unit, methods, text, showDate) {
    const { busiest: n, busiest_date: date, lightest } = t.by_date;
    if (n === lightest) {
      const same = `Every checked date had ${many(n, unit)}, so weighting by ${unit} or by date gives the same scores.`;
      text.push(same);
      return el("p", { class: "small gap" }, same);
    }
    const volume = `${day(date)} accounted for ${many(n, unit)} out of ${t.scored.toLocaleString("en")} (${rate(n / t.scored)}). When each date counts equally, its weight is ${rate(1 / t.dates)}.`;
    const note = "We average each date’s scores first, then give each date equal weight. Lower is better.";
    text.push(volume, note, "Half Brier by date · " + methods.map(([key, label]) =>
      `${label} ${num(t.by_date[key], 4)}`).join(", "));
    return el("div", { class: "schedule" },
      el("p", { class: "gap" }, volume),
      el("p", { class: "small gap" }, note),
      scoreTable("Half Brier by result and by date", methods, ["Per " + unit, "Per date"],
        [t, t.by_date], !t.winner_order),
      el("button", { type: "button", class: "plain", onclick: () => showDate(date) },
        `Review ${many(n, unit)} from ${brief(date)}`));
  }

  function errorRanges(t, unit, about, methods, text, showDate) {
    const schedule = dateComparison(t, unit, methods, text, showDate);
    const signed = (x) => (four(x) > 0 ? "+" : "") + num(x, 4);
    const note = `Counting each ${unit} equally, we left out one date at a time and kept the forecasts fixed. `
      + "Negative differences favour StatsEye. Positive differences favour the other method. Select a date to review the forecasts left out.";
    text.push(note);
    const cols = methods.slice(1).map(([key, label]) => {
      const { difference, omission: o } = t.comparisons[key];
      text.push(`Against ${label} · all dates ${signed(difference)}, lowest ${signed(o.low)} without ${o.low_date}, highest ${signed(o.high)} without ${o.high_date}`);
      return [el("th", { scope: "col" }, label), el("td", {}, signed(difference)),
        ...["low", "high"].map((k) => {
          const date = o[k + "_date"];
          return el("td", {}, signed(o[k]), el("small", {}, el("button", { type: "button", class: "plain",
            "aria-label": "Review " + day(date), onclick: () => showDate(date) }, brief(date))));
        })];
    });
    return el("details", { class: "gap periods" }, el("summary", {}, "Does the lead depend on one date?"),
      schedule,
      el("button", { type: "button", class: "plain", onclick: () =>
        saved(t.refit ? "refit-dates.csv" : "forecast-dates.csv", "\ufeff" + csv(dailyRows(t, about, methods)), "text/csv") }, "Download daily CSV"),
      el("p", { class: "small gap" }, note),
      el("table", { class: "gap", "aria-label": "Half Brier differences with one date omitted" },
        el("thead", {}, el("tr", {}, el("th", { scope: "col", class: "name" }, "StatsEye minus"), cols.map((c) => c[0]))),
        el("tbody", {}, ["All dates", "Lowest", "Highest"].map((label, i) => el("tr", {},
          el("th", { scope: "row", class: "name" }, label), cols.map((c) => c[i + 1]))))));
  }

  function comparisonRows(t, about, unit, methods) {
    const references = methods.slice(1);
    const groupRates = (g) => g ? [g.forecast, pickActual(g)] : [null, null];
    const newNames = (period) => {
      const { n, dates, actual, forecast, elo, baseline } = newNameRates(t.events, period);
      return [n, dates, actual, forecast, elo, baseline];
    };
    const parts = ["Overall", "Earlier", "Later"];
    return [
      ["competition", "period", "first date", "last date", "dates", unit + "s checked",
        ...methods.map(([, label]) => label + " half Brier"),
        "top pick forecast", "top pick actual", "top pick actual minus forecast", "events with tied top picks",
        "events with shared wins", "events with one top pick", "one top pick forecast", "one top pick actual",
        "tied top picks forecast", "tied top picks actual",
        ...references.flatMap(([, label]) => ["difference", "low", "low omitted date", "high", "high omitted date"]
          .map((k) => `StatsEye minus ${label} ${k}`)),
        "mixed events", "mixed dates", "new names actual", "new names StatsEye forecast",
        "new names Elo forecast", "new names baseline forecast",
        "fewest events on a date", "most events on a date", "busiest date",
        ...methods.map(([, label]) => label + " half Brier per date")],
      ...[t, ...t.periods].map((p, i) => [about, parts[i], p.first, p.last, p.dates, p.scored,
        ...methods.map(([key]) => p[key]), p.top.forecast, pickActual(p.top), pickGap(p.top), p.top.tied,
        p.shared_wins, p.pick_groups.single?.n || 0,
        ...groupRates(p.pick_groups.single), ...groupRates(p.pick_groups.tied),
        ...references.flatMap(([k]) => {
          const { difference, omission: o } = p.comparisons[k];
          return [difference, o?.low, o?.low_date, o?.high, o?.high_date];
        }), ...newNames(p), p.by_date.lightest, p.by_date.busiest, p.by_date.busiest_date,
        ...methods.map(([key]) => p.by_date[key])]),
    ];
  }

  function scoreFacts(scores) {
    return el("dl", { class: "facts results" }, scores.map(([label, value]) =>
      el("div", {}, el("dt", {}, label), el("dd", {}, num(value, 4)))));
  }

  function scorecard(t, unit, about, showDate) {
    const races = t.kind === "race_history";
    const reference = races ? "Equal chances" : "Earlier result rates";
    const methods = [["brier", "StatsEye", "brier"], ["rating", "Elo ratings", "rating_error"],
      ["baseline", reference, "baseline_error"]];
    const range = (p) => p.first === p.last ? brief(p.first) : `${brief(p.first)} to ${brief(p.last)}`;
    const scores = (p) => methods.map(([key, label]) => `${label} ${num(p[key], 4)}`).join(", ");
    const sample = `${about ? about + " · " : ""}${many(t.scored, unit)} checked · ${range(t)}`;
    const training = `${many(t.warmup, unit)} for initial training · ${many(t.dates, "date")} checked`;
    const leaders = (p) => {
      const lowest = lowestScore(p, methods);
      return methods.filter(([key]) => four(p[key]) === lowest).map(([, label]) => label);
    };
    const describe = (best, per) => best.length === 1 ? `${best[0]} had the lowest error per ${per}.`
      : `${listed(best)} tied for lowest error per ${per} to four decimal places.`;
    const overall = leaders(t), daily = leaders(t.by_date);
    let comparison;
    if (t.winner_order) comparison = "Check how the sides were ordered before interpreting these scores.";
    else if (!t.periods.length) comparison = "Only one date was checked. There’s too little history to compare performance over time.";
    else if (listed(overall) !== listed(daily)) comparison = describe(overall, unit) + " " + describe(daily, "date");
    else {
      comparison = describe(overall, unit);
      const [early, late] = t.periods.map((p) => Math.sign(four(p.brier) - four(p.rating)));
      if (early * late < 0) comparison += late < 0
        ? " Elo did better on earlier dates and StatsEye did better on later dates."
        : " StatsEye did better on earlier dates and Elo did better on later dates.";
      const reversals = methods.slice(1).filter(([k]) => {
        const { low, high } = t.comparisons[k].omission;
        return four(low) < 0 && four(high) > 0;
      });
      if (reversals.length) comparison += ` Leaving out one date can reverse StatsEye’s comparison with ${listed(reversals.map(([, name]) => name))}.`;
    }
    const text = [t.refit ? "Refit each date" : "Quick replay", sample, training, "Half Brier score (lower is better)", scores(t), comparison];
    const card = el("div", {},
      el("p", { class: "ink" }, sample),
      el("p", { class: "small" }, training),
      scoreFacts(methods.map(([key, label]) => [label, t[key]])),
      el("p", { class: "gap" }, el("b", {}, comparison)),
      el("p", { class: "small gap" }, `Lower half Brier scores mean more accurate probabilities. Each ${unit} counts equally. Elo ratings track who beats whom. `,
        races ? "The equal-chance comparison gives each of ten starters a 10% chance, for example."
          : "Earlier result rates use how often each outcome happened before that day, regardless of who played."));
    if (t.shared_wins) {
      const shared = `Winners split credit in ${many(t.shared_wins, unit)}. Shared wins can lower every method’s error, so compare methods on the same events.`;
      card.append(el("p", { class: "small gap" }, shared));
      text.push(shared);
    }
    const download = el("button", { type: "button", class: "plain", onclick: () =>
      saved(t.refit ? "refit-comparison.csv" : "forecast-comparison.csv", "\ufeff" + csv(comparisonRows(t, about, unit, methods)), "text/csv") }, "Download comparison CSV");
    if (t.periods.length) {
      const parts = ["Overall", "Earlier", "Later"];
      const detail = (p, i) => el("th", { scope: "col" }, parts[i + 1],
        el("small", {}, range(p)), el("small", {}, periodCount(p, unit)),
        t.shared_wins ? el("small", {}, many(p.shared_wins, "shared win")) : null);
      const uneven = t.periods.some((p) => p.by_date.busiest !== p.by_date.lightest);
      const table = (daily) => scoreTable(daily ? "Half Brier per date by period" : "Half Brier scores by period",
        methods, t.periods.map(detail), daily ? t.periods.map((p) => p.by_date) : t.periods, !t.winner_order);
      t.periods.forEach((p, i) => {
        text.push(`${parts[i + 1]} · ${range(p)} · ${periodCount(p, unit)}`, scores(p));
        if (uneven) text.push("Per date · " + scores(p.by_date));
      });
      card.append(el("details", { class: "gap periods" }, el("summary", {}, "Compare earlier and later dates"),
        uneven && el("p", { class: "gap ink" }, `Each ${unit} counts equally`), table(false),
        uneven && el("p", { class: "gap ink" }, "Each date counts equally"), uneven && table(true),
        el("p", { class: "small gap" }, "The split keeps each date together. Ratings keep updating across the split. A few results can change the order, especially in short periods."),
        download), errorRanges(t, unit, about, methods, text, showDate));
    } else card.append(download);
    return { card, text, message: `${sample}. ${comparison} ${scores(t)}. Lower is better.` };
  }

  /* A replay number always follows the original date order, even after sorting or filtering.
     Save every outcome of a matching event so its full score can be reconstructed. */
  function saveEvents(matches, about, field, refit) {
    const header = ["replay", "date", "competition", "event", "prior", "home", "away", "neutral",
      "outcome", "name", "forecast", "elo", "baseline", "credit", "top_pick",
      "brier", "elo_error", "baseline_error", "when", "pick_weight", "pick_credit", "earlier_appearances"];
    const parts = matches.map(({ event: e, replay }) => {
      const picks = new Set(e.picks);
      const sides = field ? ["", "", ""] : [e.names[0], e.names[2], Number(e.neutral)];
      return csv(e.names.map((name, i) => {
        const weight = picks.has(i) ? 1 / picks.size : 0;
        return [
          replay, e.date, about, e.event, e.prior, ...sides, field ? "winner" : ["home", "draw", "away"][i],
          name, e.prediction[i], e.rating[i], e.baseline[i], e.credit[i], Number(picks.has(i)),
          e.brier, e.rating_error, e.baseline_error, e.when, weight, e.credit[i] * weight, e.appearances[i],
        ];
      }));
    });
    saved(refit ? "refit-events.csv" : "forecast-events.csv", "\ufeff" + csv([header]) + parts.join(""), "text/csv");
  }

  function eventView({ event: e, replay }, field, query) {
    const picks = new Set(e.picks);
    const indices = e.names.map((_, i) => i);
    const winners = indices.filter((i) => e.credit[i] > 0);
    const draw = !field && winners[0] === 1;
    const earned = e.picks.reduce((sum, i) => sum + e.credit[i], 0) / picks.size;
    const result = winners.length > 1 ? few(winners.map((i) => e.names[i]), 4) + " shared first place."
      : (draw ? "The match ended in a draw." : e.names[winners[0]] + " won.")
        + " StatsEye put the chance of that result at " + rate(e.prediction[winners[0]]) + ".";
    const separateDate = field && e.event.startsWith(e.date + " ");
    const title = field ? (separateDate ? e.event.slice(e.date.length + 1) : e.event) : e.names[0] + " vs " + e.names[2];
    const info = ["Replay #" + replay, separateDate ? e.date : e.when,
      field ? many(e.names.length, "starter") : e.neutral && "Neutral ground",
      many(e.prior, "result") + " from earlier dates"].filter(Boolean);
    if (field) {
      // Put a searched entrant in view even in fields of hundreds, followed by winners and favourites.
      const match = e.names.map((name) => Number(query && plain(name).includes(query)));
      indices.sort((a, b) => match[b] - match[a] || e.credit[b] - e.credit[a] || e.prediction[b] - e.prediction[a]);
    }
    const row = (i) => {
      const name = field ? e.names[i] : i === 1 ? "Draw" : e.names[i] + " win";
      const won = e.credit[i] > 0;
      const labels = [picks.has(i) && "Top pick", won && (winners.length > 1 ? "1/" + winners.length + " win" : "Actual result")];
      return el("tr", { class: won && "focus" },
        el("th", { scope: "row" }, name, el("small", {}, labels.filter(Boolean).join(" · ")),
          e.appearances[i] !== null && el("small", { class: "appearances" }, many(e.appearances[i], "earlier appearance"))),
        el("td", {}, rate(e.prediction[i])), el("td", {}, rate(e.rating[i])), el("td", {}, rate(e.baseline[i])));
    };
    const table = el("table", { "aria-label": "Probabilities and half Brier scores" },
      head(left(field ? "Entrant" : "Outcome"), "StatsEye", "Elo", field ? "Equal" : "Rates"),
      el("tbody", {}, indices.map(row)),
      el("tfoot", {}, el("tr", {}, el("th", { scope: "row" }, "Half Brier"),
        [e.brier, e.rating_error, e.baseline_error].map((x) => el("td", {}, num(x, 4))))));
    const longField = indices.length > 8;
    const box = longField ? el("div", { class: "scroll", tabindex: "0", role: "region", "aria-label": "All starters" }, table) : table;
    return el("div", { class: "gap" },
      el("p", { class: "small" }, info.join(" · ")),
      el("h3", {}, title), el("p", { class: "ink" }, result),
      el("p", { class: "small" }, el("b", {}, `Top pick credit was ${rate(earned)}.`),
        draw && " The draw gets all the result credit.",
        winners.length > 1 && ` Each joint winner earned 1/${winners.length} of a win.`,
        picks.size > 1 && ` Credit is averaged across the ${picks.size} tied picks.`),
      el("p", { class: "small gap" },
        `Appearances count exact ${field ? "entrant" : "side"} names on earlier dates in this competition.`,
        e.appearances.includes(0) && " Zero can reflect a short history or a name change."),
      longField && el("p", { class: "small" }, "Scroll the table to see all starters or search for a name to bring it to the top."),
      el("div", { class: "outcomes gap" }, box));
  }

  function namesSeen({ appearances }) {
    if (!appearances.includes(0)) return "all";
    return appearances.some((n) => n > 0) ? "some" : "none";
  }

  function newNameRates(events, period) {
    // Combine probabilities within each event before averaging. A draw has no
    // appearance count, and a shared win contributes fractional credit.
    const dates = new Set();
    let n = 0, expected = 0, elo = 0, baseline = 0, earned = 0;
    for (const event of events) {
      if (period && (event.date < period.first || event.date > period.last)) continue;
      if (namesSeen(event) !== "some") continue;
      n++;
      dates.add(event.date);
      event.appearances.forEach((count, i) => {
        if (count !== 0) return;
        expected += event.prediction[i];
        elo += event.rating[i];
        baseline += event.baseline[i];
        earned += event.credit[i];
      });
    }
    if (!n) return { n: 0, dates: 0 };
    return { n, dates: dates.size, forecast: expected / n, elo: elo / n, baseline: baseline / n, actual: earned / n, earned };
  }

  function newNameComparison(events, field, unit, showMixed) {
    const { n, dates, forecast, elo, baseline, actual, earned } = newNameRates(events);
    if (!n) return null;
    const methods = [["StatsEye", forecast], ["Elo ratings", elo],
      [field ? "Equal chances" : "Earlier result rates", baseline]];
    return el("details", { class: "gap periods first-appearances" },
      el("summary", {}, "New and returning names"),
      el("p", { class: "gap ink" },
        `${many(n, unit)} on ${many(dates, "date")} had both new and returning names. `,
        el("strong", {}, field ? `New names earned ${rate(actual)} of the win credit` : `New names won ${rate(actual)} of the games`,
          ` (${credit(earned)} of ${n.toLocaleString("en")}).`)),
      el("table", { class: "gap", "aria-label": "Win chances for new names" },
        head(left("Method"), "Forecast", "Gap"),
        el("tbody", {}, methods.map(([label, chance]) => el("tr", {},
          el("th", { scope: "row", class: "name" }, label),
          el("td", {}, rate(chance)), el("td", {}, points((actual - chance) * 100)))))),
      el("p", { class: "small gap" },
        `Each forecast averages the combined win chance of all new names per ${unit}. `,
        field ? "Joint winners split one win equally. " : "A draw gives neither side a win. ",
        "The gap is actual minus forecast in percentage points."),
      el("p", { class: "small gap" },
        `Only exact ${field ? "entrant" : "side"} names from earlier dates in this competition count as returning. `,
        "Same-day results don’t count. With little history, a few results can shift these rates sharply."),
      el("button", { type: "button", class: "plain", onclick: showMixed }, "Review mixed forecasts"));
  }

  function firstAppearances(matches, field) {
    const { forecast, actual } = newNameRates(matches.map((x) => x.event));
    return el("p", { class: "small gap" },
      el("b", { class: "ink" }, "Names with no earlier appearances"),
      `Forecast ${rate(forecast)} · Actual ${rate(actual)}`,
      field ? " of wins. Each event counts once and joint winners share credit."
        : " of matches won. A draw gives neither side a win.");
  }

  function review(events, about, field, refit) {
    const panel = el("details", { class: "review gap" }, el("summary", {}, "Review individual forecasts"));
    let controls;
    function prepare() {
      if (controls) return controls;
      const index = events.map((event, i) => ({
        event, replay: i + 1, text: plain([event.date, event.when, event.event, ...event.names].join("\n")),
        pick: event.picks.length > 1 ? "tied" : "one",
        sharedOrDrawn: field ? event.credit.some((x) => x > 0 && x < 1) : event.credit[1] === 1,
        seen: namesSeen(event),
      }));
      let matches, position, conflict, order = "error";
      const tied = index.filter((x) => x.pick === "tied").length;
      const results = index.filter((x) => x.sharedOrDrawn).length;
      const seen = { all: 0, some: 0, none: 0 };
      for (const entry of index) seen[entry.seen]++;
      const counted = (items) => items.filter(([, , n]) => n)
        .map(([key, name, n]) => [key, `${name} (${n.toLocaleString("en")})`]);
      const groups = counted([["all", "All forecasts", index.length], ["one", "One top pick", index.length - tied],
        ["tied", "Tied top picks", tied], ["result", field ? "Shared first place" : "Drawn matches", results]]);
      const names = counted([["any", "No filter", index.length], ["all", "All names", seen.all],
        ["some", "Some names", seen.some], ["none", "No names", seen.none]]);
      const byResult = (tied || results) ? chooser("Show forecasts", groups, "all", filter) : null;
      const byNames = names.length > 2 ? chooser("Names seen on earlier dates", names, "any", filter) : null;
      const group = byResult?.querySelector("select"), prior = byNames?.querySelector("select");
      const options = [["error", "Biggest errors first"], ["stats", "Largest StatsEye lead"],
        ["elo", "Largest Elo lead"], ["new", "Newest first"], ["old", "Oldest first"]];
      const count = el("span", { role: "status" }), view = el("div", {}), subset = el("div", { class: "subset" });
      const mixed = el("div", { class: "mixed" });
      const previous = el("button", { type: "button", onclick: () => show(position - 1) }, "Previous");
      const next = el("button", { type: "button", onclick: () => show(position + 1) }, "Next");
      const download = el("button", { type: "button", onclick: () => saveEvents(matches, about, field, refit) }, "Download event CSV");
      const id = "seek-" + ++ids;
      const search = el("input", { type: "search", id, autocomplete: "off", oninput: filter,
        placeholder: field ? "Name, event or date" : "Name or date" });
      const query = () => plain(search.value.trim());
      function show(i) {
        position = i;
        const focused = document.activeElement;
        previous.disabled = i === 0;
        next.disabled = i + 1 >= matches.length;
        if (previous.disabled && focused === previous) next.focus();
        if (next.disabled && focused === next) previous.focus();
        download.disabled = !matches.length;
        count.textContent = matches.length ? (i + 1) + " of " + matches.length : "0 of 0";
        view.replaceChildren(matches.length ? eventView(matches[i], field, query())
          : el("p", { class: "gap" }, "No forecasts match. ",
            el("button", { type: "button", class: "plain", onclick: () => {
              if (conflict) {
                group.value = "all";
                prior.value = "any";
              }
              search.value = ""; filter(); search.focus();
            } }, conflict ? "Reset filters" : "Clear search")));
      }
      function filter() {
        const text = query();
        const pick = group?.value || "all", names = prior?.value || "any";
        const eligible = index.filter((entry) => (names === "any" || names === entry.seen)
          && (pick === "all" || pick === entry.pick || (pick === "result" && entry.sharedOrDrawn)));
        conflict = !eligible.length;
        const date = /^\d{4}-\d{2}-\d{2}$/.test(text);
        matches = text ? eligible.filter((entry) =>
          date ? entry.event.date === text : entry.text.includes(text)) : eligible;
        mixed.replaceChildren();
        if (matches.length && matches.every((x) => x.seen === "some")) {
          mixed.append(firstAppearances(matches, field));
        }
        subset.hidden = !matches.length || matches.length === index.length;
        if (!subset.hidden) {
          const mean = (key) => matches.reduce((sum, entry) => sum + entry.event[key], 0) / matches.length;
          subset.replaceChildren(
            el("p", { class: "ink" }, `Mean half Brier score for ${many(matches.length, "matching forecast")}`),
            scoreFacts([["StatsEye", mean("brier")], ["Elo ratings", mean("rating_error")],
              [field ? "Equal chances" : "Earlier result rates", mean("baseline_error")]]),
            el("p", { class: "small gap" }, "Lower is better. Each forecast counts once. Choosing by result can skew this comparison."));
        }
        sort(order);
      }
      function sort(value) {
        order = value;
        // Only reorder the matching set. Filtering and averaging always use replay order.
        const key = {
          error: (x) => -x.event.brier,
          stats: (x) => x.event.brier - x.event.rating_error,
          elo: (x) => x.event.rating_error - x.event.brier,
          new: (x) => -x.replay,
          old: (x) => x.replay,
        }[order];
        matches.sort((a, b) => key(a) - key(b) || a.replay - b.replay);
        show(0);
      }
      panel.append(
        el("div", { class: "tools gap" }, el("div", { class: "field" }, el("label", { for: id }, "Search forecasts"), search),
          byResult, byNames, chooser("Review order", options, "error", sort)),
        subset, mixed, el("div", { class: "pager" }, previous, count, next), view,
        el("p", { class: "small gap" }, field ? "Equal gives each starter the same chance of winning. "
          : "The Rates column shows how often each outcome occurred on earlier dates. ", "The biggest errors have the highest StatsEye half Brier scores. A lead is how much lower one method’s error was than the other’s."),
        el("div", { class: "export gap" }, download,
          el("p", { class: "small" }, "All matching forecasts, one row per outcome. Count each replay’s errors once.")));
      controls = { search, group, prior, filter };
      return controls;
    }
    function select(date, names) {
      panel.open = true;
      const { search, group, prior, filter } = prepare();
      search.value = date;
      if (group) group.value = "all";
      if (prior) prior.value = names;
      filter();
      visit(date ? search : prior || search);
      reveal(panel);
    }
    panel.addEventListener("toggle", () => {
      if (panel.open && !controls) prepare().filter();
    });
    return { panel, showMixed: () => select("", "some"), showDate: (date) => select(date, "any") };
  }

  function putHistory(box, t, about) {
    const races = t.kind === "race_history", unit = unitOf(open.found);
    const { panel, showMixed, showDate } = review(t.events, about, races, t.refit);
    const { card, text, message } = scorecard(t, unit, about, showDate);
    const names = newNameComparison(t.events, races, unit, showMixed);
    if (names) card.append(names);
    const options = races ? [["winner", "All starters"]] : [
      ["home", t.any_neutral ? "First side wins" : "Home wins"],
      ["draw", "Draw"],
      ["away", t.any_neutral ? "Second side wins" : "Away wins"],
    ].filter(([key]) => key !== "draw" || t.calibration.draw.some((b) => b.observed || b.forecast));
    options.unshift(["top", "Most likely outcome"]);
    const table = el("div", {});
    const choose = (key) => {
      const title = options.find(([id]) => id === key)[1];
      table.replaceChildren(...calibration(t, key, title, about, [...text]));
    };
    box.replaceChildren(
      card,
      panel,
      el("h3", {}, "How closely did the chances match the results?"),
      el("div", { class: "tools gap" }, chooser("Outcome", options, "top", choose)),
      table,
      el("details", { class: "gap" }, el("summary", {}, "How the replay works"),
        t.refit ? el("p", { class: "gap" },
          "For each date the fixture model learns again using only earlier results, including other competitions where the model uses them. It can use pre-match inputs. Elo and result rates use the selected competition alone.") :
        el("p", { class: "gap" }, "Both models start with the same results and update after each day. StatsEye refits its settings when the history grows by at least 25%. ",
          races ? "The first non-finish also triggers a fit before the next day’s forecasts. The replay skips events with no recorded finish. Elo compares each starter with every other starter, counting non-finishers as tied behind finishers."
            : "StatsEye gives draws zero probability until the first draw triggers a fit before the next day’s forecasts. Elo uses the earlier draw rate and adjusts for home advantage except on neutral ground. It rates a pair as one side."),
        t.refit ? el("p", { class: "gap" },
          "This reconstructs forecasts using your current file and model. To check the exact chances you saw before play, save them in Games to come and use score-saved.") :
        el("p", { class: "gap" }, races ? "The replay leaves out starting positions, team names and other extra columns."
          : "The replay leaves out odds, line-ups and extra statistics. For a blank match, StatsEye can use those details and fits its settings on earlier dates only.")));
    choose("top");
    announce(message);
  }

  function rate(p) {
    if (p > 0 && p < 0.0001) return "<0.01%";
    if (p < 1 && p > 0.999) return ">99.9%";
    return `${num(p * 100, p > 0 && p < 0.1 ? 2 : 1)}%`;
  }

  function credit(value) {
    return value > 0 && value < 0.01 ? "<0.01" : value.toLocaleString("en", { maximumFractionDigits: 2 });
  }

  function pickGroups(t, unit, text) {
    const { single, tied } = t.pick_groups;
    if (!tied) return null;
    const note = single
      ? "One top pick means one outcome had the highest chance. Tied top picks split one pick equally. The gap is actual minus forecast in percentage points."
      : `Every ${unit} had tied top picks. There were no forecasts with just one favourite.`;
    text.push(note);
    if (!single) return el("p", { class: "small gap" }, note);
    const groups = [["One top pick", single], ["Tied top picks", tied]];
    for (const [label, g] of groups) text.push(`${label} · ${many(g.n, unit)} · forecast ${rate(g.forecast)}, actual ${rate(pickActual(g))}`);
    return el("div", { class: "periods pick-periods" },
      el("table", { class: "gap", "aria-label": "One top pick compared with tied top picks" },
        head(left("Top picks"), groups.map(([label, g]) => el("th", { scope: "col" }, label, el("small", {}, many(g.n, unit))))),
        el("tbody", {}, pickMeasures(groups.map(([, g]) => g)))),
      el("p", { class: "small gap" }, note));
  }

  const measures = [
    ["Average chance", (p) => rate(p.forecast)],
    ["Actual credit", (p) => rate(pickActual(p))],
    ["Gap", (p) => points(pickGap(p) * 100)],
  ];
  function pickMeasures(groups) {
    return measures.map(([label, show]) => el("tr", {},
      el("th", { scope: "row", class: "name" }, label),
      groups.map((g) => el("td", {}, show(g)))));
  }

  function pickSummary(t, unit, text) {
    const top = t.top, actual = pickActual(top), gap = pickGap(top) * 100;
    const earned = credit(top.observed);
    const summary = `The most likely outcome averaged a ${rate(top.forecast)} chance. `
      + (t.ties || top.tied ? `Top picks earned ${rate(actual)} of the available credit (${earned} of ${top.n.toLocaleString("en")}).`
        : `It happened in ${earned} of ${many(top.n, unit)} (${rate(actual)}).`);
    const size = num(Math.abs(gap));
    const difference = +size === 0 ? "The gap was under 0.1 percentage points."
      : `The actual rate was ${size} percentage ${+size === 1 ? "point" : "points"} ${gap > 0 ? "higher" : "lower"}.`;
    const headline = el("p", { class: "pick-rate" }, el("strong", {}, summary), " ", difference);
    text.push(headline.textContent);
    const overall = el("div", {}, headline, pickGroups(t, unit, text));
    if (!t.periods.length) return overall;

    const parts = ["Earlier", "Later"];
    const low = points(top.leave_one_date.low * 100), high = points(top.leave_one_date.high * 100);
    const spread = low === high ? `stayed near ${low}` : `ranged from ${low} to ${high}`;
    const note = "The gap is actual minus forecast in percentage points. "
      + `The overall gap ${spread} when we left out one date at a time and kept the forecasts fixed.`;
    t.periods.forEach((p, i) => text.push(`${parts[i]} · ${periodCount(p, unit)}`,
      measures.map(([label, show]) => `${label} ${show(p.top)}`).join(", ")));
    text.push(note);
    return el("div", { class: "periods pick-periods" }, overall,
      el("table", { class: "gap", "aria-label": "Top picks by period" },
        head(left("Top picks"), t.periods.map((p, i) =>
          el("th", { scope: "col" }, parts[i], el("small", {}, periodCount(p, unit))))),
        el("tbody", {}, pickMeasures(t.periods.map((p) => p.top)))),
      el("p", { class: "small gap" }, note));
  }

  const edgePercent = (p) => +(p * 100).toFixed(1);
  const rangeLabel = (b) => `${edgePercent(b.low)}–${edgePercent(b.high)}%`;
  const rangeNote = "Each range includes its lower end. A range ending at 100% includes that too. A few results can shift a small group’s rate sharply.";
  function calibrationTable(title, bands, last) {
    const mark = (p, type) => {
      const dot = el("i", { class: type });
      dot.style.left = `${p * 100}%`;
      return dot;
    };
    const rows = bands.map((b) => el("tr", {},
      el("th", { scope: "row" }, rangeLabel(b)),
      el("td", { class: "scale", "aria-hidden": "true" },
        el("div", {}, mark(b.forecast, "expected"), mark(b.observed / b.n, "actual"))),
      el("td", {}, rate(b.forecast)), el("td", {}, rate(b.observed / b.n)),
      el("td", {}, `${credit(b.observed)} / ${b.n}`)));
    return scroll(`${title} by forecast range`, el("table", { class: "calibration gap" },
        head("Range", el("th", { class: "scale", "aria-hidden": "true" }, "0–100%"),
          el("th", { scope: "col" }, el("i", { class: "key-dot home" }), "Forecast"),
          el("th", { scope: "col" }, el("i", { class: "key-dot away" }), "Actual"),
          last),
        el("tbody", {}, rows)));
  }

  function calibration(t, key, title, about, text) {
    const top = key === "top", starters = key === "winner";
    const bands = top ? t.top.bands : t.calibration[key];
    const unit = unitOf(open.found), units = unit + "s", count = starters ? "starts" : units;
    const outcome = top ? "top pick credit" : key === "draw" ? "draws" : starters ? "wins" : title.toLowerCase();
    const chance = { top: "top pick", home: t.any_neutral ? "first side" : "home", away: t.any_neutral ? "second side" : "away", draw: "draw", winner: "win" }[key];
    const notes = [];
    if (top) {
      notes.push(t.kind === "race_history"
        ? `One pick per ${unit}, the starter with the highest win chance.`
        : "One pick per game, whichever result had the highest probability. A draw can be the pick.");
      if (t.top.tied) notes.push(`In ${many(t.top.tied, unit)} with equally likely picks, each pick gets an equal share.`);
    } else if (!starters && t.any_neutral) notes.push("First and second follow the order in the file.");
    if (t.entries) {
      notes.push(`${many(t.entries, "start")} across ${many(t.scored, unit)}.`);
      if (t.ties) notes.push(`Joint winners split one win equally in ${many(t.ties, unit)}.`);
    }
    const summary = top ? pickSummary(t, unit, text) : null;
    text.push(title + " by forecast range", ...notes, ...bands.map((b) =>
      `${rangeLabel(b)} — forecast ${rate(b.forecast)}, actual ${rate(b.observed / b.n)} (${credit(b.observed)} of ${b.n} ${count})`), rangeNote);
    return [
      summary,
      notes.length ? el("p", { class: "small gap" }, notes.join(" ")) : null,
      calibrationTable(title, bands, `${top ? "Credit" : key === "draw" ? "Draws" : "Wins"} / ${count}`),
      el("p", { class: "small gap" }, rangeNote),
      share(t.refit ? "refit-check" : "forecast-check", text.join("\n"),
        [["competition", "first date", "last date", units + " checked", "model half Brier", "baseline half Brier", chance + " chance from", chance + " chance to", "mean forecast", outcome, count + " in range", "Elo half Brier", "dates checked", "training events", "actual rate", "actual minus forecast", "events with tied top picks"],
          ...bands.map((b) => [about, t.first, t.last, t.scored, t.brier, t.baseline, b.low, b.high, b.forecast, b.observed, b.n, t.rating, t.dates, t.warmup, b.observed / b.n, b.observed / b.n - b.forecast, t.top.tied])]),
    ].filter(Boolean);
  }

  /* The rest of the season --------------------------------------------------------------------------- */

  /* A season that is named by the year it began in and goes on over New Year. */
  const seasonNamed = (name, last) => (/^\d{4}$/.test(name) && last && +last.slice(0, 4) === +name + 1 ? `${name}/${last.slice(2, 4)}` : name);

  function viewSeason() {
    const f = open.found, box = el("div", {}), some = f.to_come;
    if (!open.points) open.points = f.level ? "3-1-0" : "1-0-0";
    /* A table is of one competition. Games that name none are no part of any. */
    const apart = some.length > 1 || (some.length > 0 && f.unnamed > 0);
    if (apart && !some.includes(open.league)) open.league = some[0];
    const own = el("div", { class: "field" });
    const typed = () => {
      const id = `own-${++ids}`;
      own.replaceChildren(el("label", { for: id }, "Win, level, loss"), el("input", { type: "text", id, value: open.points, placeholder: "3-1-0", inputmode: "text", onfocus: (e) => e.target.select(), onchange: (e) => { open.points = e.target.value.trim(); ask(); } }));
      own.querySelector("input").value = open.points;
    };
    const rules = open.points === "3-2-1-0" ? [...RULES, ["3-2-1-0", "3 for a win, 2 after extra time"]] : RULES;
    const known = rules.some(([v]) => v === open.points);
    const tools = open.real && some.length < 2 && known ? "" : el("div", { class: "tools" },   /* The rule of a real league is known. */
      chooser("Points", recorded ? rules : [...rules, ["own", "Another rule"]], known ? open.points : "own", (v) => { if (v === "own") { typed(); own.hidden = false; own.querySelector("input").focus(); } else { own.hidden = true; open.points = v; ask(); } }),
      own, some.length > 1 ? chooser("Competition", some.map((c) => [c, c]), open.league, (v) => { open.league = v; ask(); }) : null);
    own.hidden = known;
    if (!known) typed();
    const key = `${open.league || ""}`;
    if (open.picked?.key !== key) open.picked = { key, by: new Map(), before: null };
    const picked = open.picked, panel = recorded ? null : el("div", {});
    const fill = (t) => { if (panel && !panel.firstChild && t.games.length) panel.append(whatIf(t.games, picked.by, ask)); };
    const ask = () => answer(box, "season", { about: open.league || "", points: open.points, ...(picked.by.size ? { chosen: [...picked.by].sort((a, b) => a[0] - b[0]).map((x) => x.join(":")).join(",") } : {}) }, (t) => {
      fill(t);
      if (!t.chosen) picked.before = t;
      const shift = t.chosen && picked.before?.points === t.points ? movers(picked.before, t) : "";
      const best = t.teams.slice().sort((p, q) => q.places[0] - p.places[0]).filter((s) => s.places[0] >= 0.005);
      const lead = best.length === 1 || best[0].places[0] === 1 ? `${best[0].name} finish first in ${best[0].places[0] === 1 ? "all" : "nearly all"} of the seasons played out.`
        : `${best[0].name} finish first in ${pct(best[0].places[0])} of the seasons played out, ${best[1].name} in ${pct(best[1].places[0])}${best.length > 2 ? `, somebody else in ${pct(1 - best[0].places[0] - best[1].places[0] > 0 ? 1 - best[0].places[0] - best[1].places[0] : 0)}` : ""}.`;
      const n = t.teams.length, heat = n <= 40;
      const shade = (p) => (p >= 0.5 ? "h6" : p >= 0.35 ? "h5" : p >= 0.2 ? "h4" : p >= 0.1 ? "h3" : p >= 0.05 ? "h2" : p >= 0.005 ? "h1" : "none");
      const places = [...Array(n).keys()].map((k) => k + 1), shown = heat ? places : [1, n];
      const cells = (k, s) => { const p = s.places[k - 1]; return el("td", { class: `cell ${shade(p)}`, title: `${s.name} ${ordinal(k)}: ${(p * 100).toFixed(1)}%` }, p === 0 ? "\u00b7" : p < 0.005 ? "<1" : p > 0.995 && p < 1 ? ">99" : String(Math.round(p * 100))); };
      const cols = [["Now", (s) => el("td", { class: "soft" }, short(s.now))], ["Left", (s) => el("td", { class: "soft" }, String(s.left))],
        ["At the end", (s) => el("td", {}, num(s.mean))], ["Middle 80%", (s) => el("td", { class: "soft" }, `${short(s.low)} to ${short(s.high)}`)]];
      const chances = shown.map((k) => [el("th", { scope: "col", class: "cell" }, heat ? ordinal(k) : k === 1 ? "First" : "Last"), (s) => cells(k, s)]);
      /* On a narrow page the chances come before what fits beside them no more. */
      const order = matchMedia("(max-width:860px)").matches ? [cols[2], ...chances, cols[0], cols[1], cols[3]] : [...cols, ...chances];
      /* A phone has no room for ten places and more, so it starts with what most ask for. */
      const inShort = n >= 10 && matchMedia("(max-width:600px)").matches;
      const sum = (title, from, to) => [el("th", { scope: "col", class: "cell" }, title), (s) => { const p = s.places.slice(from, to).reduce((x, y) => x + y, 0); return el("td", { class: `cell ${shade(p)}` }, p < 1e-9 ? "\u00b7" : p < 0.005 ? "<1" : p > 0.995 && p < 1 - 1e-9 ? ">99" : String(Math.round(p * 100))); }];
      const few = [["Points", cols[2][1]], sum("1st", 0, 1), sum("Top 4", 0, 4), sum("Last 3", n - 3, n)];
      const table = el("div", {});
      const putTable = (whole) => table.replaceChildren(
        inShort ? el("div", { class: "ways gap", role: "group", "aria-label": "Which places" }, [[false, "In short"], [true, "Every place"]].map(([on, name]) =>
          el("button", { type: "button", "aria-pressed": String(on === whole), onclick: () => { open.whole = on; putTable(on); table.querySelector("[aria-pressed=true]").focus(); } }, name))) : "",
        scroll("The table at the end, with the chance of each place in percent", el("table", { class: whole ? n > 14 ? "heat many" : "heat" : "heat brief" },
          head(left("Side"), (whole ? order : few).map(([title]) => title)),
          el("tbody", {}, t.teams.map((s) => el("tr", {}, el("th", { scope: "row", class: "name" }, s.name), (whole ? order : few).map(([, put]) => put(s))))))));
      putTable(!inShort || !!open.whole);
      box.replaceChildren(
        t.chosen ? el("p", { class: "eyebrow" }, `If ${many(t.chosen, "result")} ${t.chosen === 1 ? "goes" : "go"} your way`) : "",
        el("h2", {}, lead), shift,
        t.worth * t.played < 400 ? el("p", { class: "rough gap" }, "These results together are very unlikely, so the chances below are rough.") : "",
        t.postponed ? el("p", { class: "rough gap" }, t.postponed) : "",
        open.real ? "" : el("p", { class: "small gap" }, "Season forecast using results through " + day(t.through) + "."),
        el("p", { class: "gap" }, `${seasonNamed(t.season, f.until)}${t.about ? `, ${t.about}` : ""}: ${many(t.coming, "game")} to come, played out ${t.played.toLocaleString("en")} times.`,
          apart && f.unnamed ? ` ${many(f.unnamed, "game")} to come ${f.unnamed === 1 ? "names" : "name"} no competition and ${f.unnamed === 1 ? "is" : "are"} left out.` : ""),
        el("div", { class: "gap" }),
        table,
        el("p", { class: "small gap" }, `The coloured cells are the chance of each place in percent. A dot means that it came in none of the ${t.played.toLocaleString("en")}, not that it cannot.`),
        el("section", { class: "alone" }, el("h2", {}, "Where this may not hold"), el("ul", { class: "notes" },
          t.apart ? el("li", { class: "ink" }, `${t.apart}.`) : null,
          el("li", {}, open.found.ranked_by
            ? "This table ranks by points, then by model margins, then by lot. Played matches count as 1 for a win and 0 otherwise. Times and raw scores do not decide ties."
            : "It is one table, by points, then by the sum of the margins, then by lot. Rules of the competition itself, such as games between those who are level, groups or play-offs, are not in it."),
          el("li", {}, "Only the games to come that are in the file are played."),
          el("li", {}, t.wider > 1.05 ? `Strengths are taken to be ${num(t.wider)} times as unsure as the filter tells, as its past forecasts were too sure.` : "Strengths are taken to be as unsure as the filter tells. Past games of the file gave no reason to widen that."),
          el("li", {}, "Injuries, transfers and whatever else the file does not tell are not known."))),
        share("season", [t.postponed, t.text].filter(Boolean).join("\n"),
          [["side", "points now", "games left", "points at the end", "80% range from", "80% range to", ...places.map((k) => `chance of place ${k}`), "results through"],
            ...t.teams.map((s) => [s.name, s.now, s.left, four(s.mean), s.low, s.high, ...s.places.map(four), t.through])],
          "season results through " + day(t.through)));
      announce(lead);
    });
    open.view.append(tools, panel || "", box);
    ask();
  }

  /* Results to come, chosen by hand. The program counts the seasons in which they come so. */
  function whatIf(games, by, ask) {
    const list = el("ul", { class: "picks-of" }), count = el("span", { role: "status" }), more = el("button", { type: "button", onclick: () => put(list.children.length + 20) }, "Show more games");
    const clear = el("button", { type: "button", class: "plain", onclick: () => { by.clear(); const n = list.children.length; list.replaceChildren(); put(n); ask(); } }, "Clear all");
    const said = () => { count.textContent = by.size ? `${many(by.size, "result")} chosen` : "Nothing chosen yet"; clear.hidden = !by.size; };
    const level = open.found.level || open.points !== "1-0-0";
    const row = (g, n) => {
      const choice = (value, text, label) => el("button", { type: "button", "aria-pressed": String(by.get(n) === value), "aria-label": label, onclick: (e) => {
        if (by.get(n) === value) by.delete(n); else by.set(n, value);
        for (const b of e.currentTarget.parentNode.children) b.setAttribute("aria-pressed", String(b === e.currentTarget && by.has(n)));
        said(); ask();
      } }, text);
      const vs = `${g.home} against ${g.away} on ${brief(g.date)}`;
      return el("li", {}, el("small", {}, brief(g.date)), el("div", { class: "choice", role: "group", "aria-label": vs },
        choice(1, g.home, `${g.home} win, ${vs}`), level ? choice(0, "Draw", `Draw, ${vs}`) : null, choice(-1, g.away, `${g.away} win, ${vs}`)));
    };
    function put(n) {
      for (let i = list.children.length; i < Math.min(n, games.length); i++) list.append(row(games[i], i));
      more.hidden = list.children.length >= games.length;
      said();
    }
    put(6);
    return el("details", { class: "panel whatif", open: by.size > 0 }, el("summary", {}, el("b", {}, "What if?"), " Choose results and see the season change"),
      list, el("div", { class: "share" }, more, clear, count));
  }

  /* Whose chance to finish first, or else whose points, moved most. */
  function movers(was, now) {
    const old = new Map(was.teams.map((s) => [s.name, s]));
    const some = now.teams.map((s) => ({ name: s.name, from: old.get(s.name).places[0], to: s.places[0], points: s.mean - old.get(s.name).mean }))
      .sort((a, b) => Math.abs(b.to - b.from) - Math.abs(a.to - a.from) || Math.abs(b.points) - Math.abs(a.points));
    /* Whoever gains or loses most points is told too, however far from the top. */
    const most = some.reduce((a, b) => (Math.abs(b.points) > Math.abs(a.points) ? b : a)), top = some.slice(0, 4);
    if (!top.includes(most)) top[top.length - 1] = most;
    return el("ul", { class: "movers", "aria-label": "What changed" }, top.map((x) => {
      const up = x.to - x.from, flat = pct(x.from) === pct(x.to), points = num(Math.abs(x.points));
      return el("li", { class: (flat ? x.points : up) > 0 ? "up" : "down" }, el("span", {}, x.name), el("b", {}, flat ? pct(x.to) : `${pct(x.from)} \u2192 ${pct(x.to)}`),
        el("small", {}, `to finish first, ${+points ? `${x.points > 0 ? "+" : "\u2212"}${points} points` : "same points"}`));
    }));
  }

  /* While a game is played. The program tells the whole line for a score, so the clock moves at once. */
  function livePanel(t) {
    const file = open.file, about = open.about, score = [0, 0];
    let played = 30, told = null, request = 0;
    const big = el("div", { class: "three live-three" }), chart = el("div", { class: "live-chart" }), next = el("p", { class: "small gap" }), clock = el("output", {});
    const counter = (i, name) => {
      const input = el("input", { type: "text", inputmode: "numeric", maxlength: "3", value: "0", "aria-label": `${name}, score now`, oninput: () => { input.value = input.value.replace(/\D/g, ""); score[i] = +input.value; ask(); } });
      const by = (d) => el("button", { type: "button", "aria-label": `${name}, one ${d > 0 ? "more" : "less"}`, onclick: () => { score[i] = Math.min(999, Math.max(0, score[i] + d)); input.value = String(score[i]); ask(); } }, d > 0 ? "+" : "\u2212");
      return el("div", { class: "counter" }, el("span", {}, name), el("div", {}, by(-1), input, by(1)));
    };
    const slide = el("input", { type: "range", min: "0", max: "100", value: String(played), "aria-label": "How much of the game is over", oninput: () => { played = +slide.value; draw(); } });
    const at = (line) => line[Math.round(played / 100 * told.steps)];
    function draw() {
      clock.textContent = `${played}% played`;
      slide.setAttribute("aria-valuetext", clock.textContent);
      if (!told) return;
      const now = at(told.lines[1]), cell = (p, name, side) => el("div", { class: side }, el("b", {}, pct(p)), el("span", {}, side === "mid" ? name : side === "right" ? [`${name} win`, el("i", { class: "key-dot away" })] : [el("i", { class: "key-dot home" }), `${name} win`]));
      big.replaceChildren(cell(now[0], t.home, ""), told.level ? cell(now[1], "draw", "mid") : el("div", { class: "mid" }), cell(now[2], t.away, "right"));
      chart.querySelector(".now").setAttribute("transform", `translate(${played * 6} 0)`);
      const less = at(told.lines[0]), more = at(told.lines[2]);
      next.textContent = Math.max(Math.abs(t.low), Math.abs(t.high)) > 9 ? "" : `One more for ${t.home} would make it ${pct(more[0])}. One more for ${t.away} would make it ${pct(less[0])}.`;
    }
    function picture() {
      const NS = "http://www.w3.org/2000/svg", put = (name, attrs) => { const n = document.createElementNS(NS, name); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); return n; };
      const svg = put("svg", { viewBox: "0 0 600 120", preserveAspectRatio: "none", "aria-hidden": "true" }), line = told.lines[1], x = (i) => i / told.steps * 600;
      const area = (from, to, key) => put("path", { class: key, d: `M${line.map((p, i) => `${x(i)} ${120 * from(p)}`).join("L")}L${line.map((p, i) => `${x(i)} ${120 * to(p)}`).reverse().join("L")}Z` });
      const mark = put("g", { class: "now" });
      mark.append(put("line", { y1: 0, y2: 120 }));
      svg.append(area(() => 0, (p) => p[0], "home"), area((p) => p[0], (p) => p[0] + p[1], "even"), area((p) => p[0] + p[1], () => 1, "away"), mark);
      chart.replaceChildren(svg);
    }
    async function ask() {
      const now = ++request;
      try {
        const back = await program.ask(file, "live", { about, home: t.home, away: t.away, neutral: t.neutral ? "1" : "", lead: String(score[0] - score[1]) });
        if (now !== request || !chart.isConnected && told) return;
        if (back.needs) return;
        told = back; picture(); draw();
      } catch (why) { if (now === request) next.textContent = why.message; }
    }
    draw(); ask();
    return el("section", { class: "panel live" }, el("h2", {}, el("i", { class: "pulse", "aria-hidden": "true" }), "Live"),
      el("p", { class: "small" }, "Is it being played? Set the score and how far the game is."),
      el("div", { class: "scoreline" }, counter(0, t.home), counter(1, t.away)),
      el("div", { class: "clock" }, slide, clock), big, chart,
      el("p", { class: "small" }, "From start to finish, if the score stays as it is."), next,
      el("p", { class: "small" }, `${{ Soccer: "Checked on 602 soccer games at five points from minute 15 to 75, and on 1,780 at half-time.", "American football": "Checked after each of three quarters of 1,109 NFL games.",
        "Ice hockey": "On 342 ice hockey games it was ahead of a simple rule, but not by enough to be sure." }[open.real?.sport] || "Checked on soccer, the NFL and handball. In other sports it is untested."} It knows nothing of players sent off, injuries or who has the ball.`));
  }

  /* A cup between any sides of the file. */
  function viewCup() {
    const box = el("div", {}), tools = el("div", { class: "tools" });
    open.cup ??= { about: null, sides: null };
    if (open.cup.about !== open.about) open.cup = { about: open.about, sides: null, real: open.cupped };
    const mine = open.cup;
    const ask = () => answer(box, "cup", { about: open.about, sides: !mine.real && mine.sides ? mine.sides.join("\n") : "", real: mine.real ? 1 : "", extra: open.soccer ? 1 : "" }, (t) => {
      const level = open.soccer ? "After a level game comes half an hour more, and then a lot, as by penalties." : "A level game is decided by lot, as by penalties.";
      const real = t.real, missing = mine.real && !real;
      if (missing) mine.real = false;
      if (!real) mine.sides ||= t.draw.filter((n) => n !== null).sort((a, b) => t.best.indexOf(a) - t.best.indexOf(b));
      const many_ = real ? 0 : mine.sides.length, sizes = [...new Set([2, 4, 8, 16, 32].filter((n) => n <= t.best.length).concat(Math.min(t.best.length, t.most)))].sort((a, b) => a - b);
      if (!real && !sizes.includes(many_)) sizes.push(many_);
      const way = open.cupped && !missing ? el("div", { class: "field" }, el("div", { class: "ways", role: "group", "aria-label": "Which cup" },
        ...[[true, "As it stands"], [false, "Your own cup"]].map(([on, name]) => el("button", { type: "button", "aria-pressed": String(!!real === on), onclick: () => { if (!!mine.real !== on) { mine.real = on; ask(); } } }, name)))) : "";
      const size = real ? null : chooser("How many sides", sizes.map((n) => [String(n), String(n)]), String(many_), (v) => { mine.sides = t.best.slice(0, +v); ask(); });
      if (real) tools.replaceChildren(way);
      else tools.replaceChildren(way, competition(() => ask()) || "", size,
        el("button", { type: "button", onclick: () => { for (let i = mine.sides.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [mine.sides[i], mine.sides[j]] = [mine.sides[j], mine.sides[i]]; } ask(); } }, "Draw at random"),
        el("button", { type: "button", class: "plain", onclick: () => { mine.sides = t.best.slice(0, many_); ask(); } }, "Strongest, kept apart"));
      const names = t.best.slice().sort((a, b) => a.localeCompare(b));
      const slot = (name) => name === null ? el("span", { class: "bye" }, real ? "Already through" : "Bye") : real ? el("span", { class: "named" }, name) : el("select", { "aria-label": `Place of ${name}`, onchange: (e) => {
        const to = e.target.value, i = mine.sides.indexOf(name), j = mine.sides.indexOf(to);
        mine.sides[i] = to;
        if (j >= 0) mine.sides[j] = name;   /* The two change places. */
        ask();
      } }, names.map((n) => el("option", { value: n, selected: n === name }, n)));
      const line = (name) => el("div", { class: "slot" }, slot(name), name === null ? null : el("b", {}, pct(t.chances[name][0])));
      const ties = [];
      for (let i = 0; i < t.draw.length; i += 2) ties.push(el("li", {}, line(t.draw[i]), line(t.draw[i + 1])));
      const rounds = Object.values(t.chances)[0].length, title = (i) => ["Wins the cup", "Final", "Semi-final", "Quarter-final"][rounds - 1 - i] || `Last ${2 ** (rounds - 1 - i)}`;
      const shade = (p) => (p >= 0.5 ? "h6" : p >= 0.35 ? "h5" : p >= 0.2 ? "h4" : p >= 0.1 ? "h3" : p >= 0.05 ? "h2" : p >= 0.005 ? "h1" : "none");
      const all = Object.entries(t.chances).sort((a, b) => b[1][rounds - 1] - a[1][rounds - 1]);
      const lead = `${all[0][0]} ${all.length > 1 ? `win the cup in ${pct(all[0][1][rounds - 1])} of the times it was played, ${all[1][0]} in ${pct(all[1][1][rounds - 1])}` : ""}.`;
      const order = [...Array(rounds).keys()].reverse();
      box.replaceChildren(el("h2", {}, lead),
        el("p", { class: "small gap" }, t.phase
          ? `Played out 10,000 times: ${t.tied ? "the ties that are set, with the first games played, and the rest of the bracket" : "the rest of the league phase, the play-offs, ties of two games"} and a final on neutral ground. ${level} ${t.missing ? "One game without a score is taken to be still to come. " : ""}Checked on only three past cups. Results through ${day(t.through)}.`
          : real
          ? `Played out 10,000 times from the games that are set. Later rounds are drawn anew each time, with the side drawn first at home and the final on neutral ground. ${level} Results through ${day(t.through)}.`
          : `${missing ? "The next round is not drawn yet, or its source leaves open who went through. So this is a cup between the strongest sides. " : ""}Played out 10,000 times on neutral ground. ${level} Results through ${day(t.through)}.`),
        scroll("The chance of each side to get so far, in percent", el("table", { class: "heat" }, head(left("Side"), order.map((i) => el("th", { scope: "col", class: "cell" }, title(i)))),
          el("tbody", {}, all.map(([name, p]) => el("tr", {}, el("th", { scope: "row", class: "name" }, name), order.map((i) => el("td", { class: `cell ${shade(p[i])}` }, p[i] === 0 ? "\u00b7" : p[i] < 0.005 ? "<1" : p[i] > 0.995 && p[i] < 1 ? ">99" : String(Math.round(p[i] * 100))))))))),
        t.phase ? "" : el("h2", { class: "draw-title" }, real ? "This round" : "The draw"), t.phase ? "" : el("p", { class: "small gap" }, real ? "The side named first is at home. The number is its chance to go through." : "Choose another side for any place. The number is its chance to win that first game."),
        t.phase ? "" : el("ol", { class: "ties" }, ties),
        share("cup", `${lead}\n${all.map(([n, p]) => `${n}: ${pct(p[rounds - 1])}`).join("\n")}`, [["side", ...order.map(title), "results through"], ...all.map(([n, p]) => [n, ...order.map((i) => four(p[i])), t.through])], "results through " + day(t.through)));
      announce(lead);
    });
    open.view.append(tools, box);
    ask();
  }
  const short = (x) => String(+x.toFixed(2));

  /* Races ----------------------------------------------------------------------------------------------- */

  function fieldTime(date, when) {
    if (when === date) return day(date);
    // Preserve the clock and offset supplied by the organiser, even abroad.
    const time = when.match(/^\d{4}-\d\d-\d\d[T ](\d\d:\d\d(?::\d\d(?:[.,]\d+)?)?)(Z|[+-]\d\d:?\d\d)?$/);
    if (!time) return when;
    const zone = time[2] === "Z" ? " UTC" : time[2] ? " UTC" + time[2] : "";
    return day(date) + " at " + time[1].replace(/^(\d\d:\d\d):00$/, "$1") + zone;
  }

  function rivalChances(a, b, pair) {
    const item = (label, chance, key) => el("div", {},
      el("dt", {}, el("span", { class: "key-dot " + key, "aria-hidden": "true" }), label),
      el("dd", {}, rate(chance)));
    const { if_both: both, independent_if_both: apart } = pair;
    const shared = pair.shared.map((s) => s.replace(":", " “") + "”");
    return [
      el("dl", { class: "facts results" },
        item(a + " ahead", pair.ahead, "home"), item("Both DNF", pair.both_out, "even"),
        item(b + " ahead", pair.behind, "away")),
      chanceBar(pair.ahead, pair.both_out, pair.behind),
      el("p", { class: "gap ink" }, both === null ? "The model gives no chance of both finishing."
        : `If both finish, ${a}’s chance of finishing ahead is ${rate(both)}.`),
      shared.length ? el("p", { class: "small" }, `Both list ${listed(shared)}.`) : null,
      apart !== null ? el("p", { class: "small" },
        "This comparison accounts for shared uncertainty. The table treats deviations from the field average as independent, so estimates can differ.",
        both !== null && Math.abs(both - apart) >= 0.005
          ? ` The table’s approximation gives ${rate(apart)} if both finish.` : null) : null,
    ].filter(Boolean);
  }

  function compareEntrants(r, n, about, again, fileName) {
    const file = open.file, field = r.field;
    const panel = el("details", { class: "rivals gap" }, el("summary", {}, "Compare two entrants"));
    panel.addEventListener("toggle", () => {
      if (!panel.open || panel.children.length > 1) return;
      let first = 0, second = 1, request = 0, data = null;
      const choices = field.map((x, i) => [String(i), x.name]);
      const a = chooser("First entrant", choices, "0", (i) => choose(+i, +i === second ? first : second));
      const b = chooser("Second entrant", choices, "1", (i) => choose(+i === first ? second : first, +i));
      const result = el("div", { role: "status", "aria-atomic": "true" });
      const download = el("button", { type: "button", onclick: save }, "Download rival CSV");
      const exportRow = el("div", { class: "share gap" }, download, el("span", {}, "First entrant against every rival"));
      panel.append(el("div", { class: "ask gap" }, a,
        el("button", { type: "button", class: "swap", "aria-label": "Swap entrants", title: "Swap entrants",
          onclick: () => choose(second, first) }, "\u21c4"), b),
        el("p", { class: "small gap" }, "These chances assume at least one finisher in the event. A finisher ranks ahead of a non-finisher."),
        result, exportRow);

      function save() {
        const rows = [["competition", "event", "date", "when", "on", "repeat", "through", "first", "second",
          "ahead", "both_out", "behind", "if_both", "independent_if_both", "shared", "first_earlier_starts", "second_earlier_starts"]];
        data.rivals.forEach((x, i) => {
          if (i !== first) rows.push([about, r.title, r.date, r.when, r.on, Number(again), r.through,
            field[first].name, field[i].name, x.ahead, x.both_out, x.behind, x.if_both, x.independent_if_both,
            x.shared.join(", "), field[first].appearances, field[i].appearances]);
        });
        saved(`${fileName.slice(0, 64)}-rivals-${first + 1}.csv`, "\ufeff" + csv(rows), "text/csv");
      }

      // Each open event owns its requests. A late answer must never relabel a different pair.
      async function choose(i, j) {
        first = i; second = j;
        a.querySelector("select").value = String(i);
        b.querySelector("select").value = String(j);
        const now = ++request;
        if (data?.first !== i) {
          exportRow.hidden = true;
          result.textContent = "Comparing entrants…";
          try {
            const row = await program.ask(file, "rivals", { about, n: String(n), first: String(i) });
            if (now !== request || !panel.isConnected) return;
            if (row.first !== i || row.rivals?.length !== field.length || !row.rivals[j])
              throw new Error("No comparison is available for this field.");
            data = row;
          } catch (why) {
            if (now === request && panel.isConnected) result.replaceChildren(el("p", { class: "gap" }, why.message),
              el("button", { type: "button", class: "plain", onclick: () => choose(i, j) }, "Try again"));
            return;
          }
        }
        result.replaceChildren(
          el("p", { class: "small gap" }, [field[i], field[j]].map((x) =>
            `${x.name} · ${many(x.appearances, "earlier start")}`).join("  /  ")),
          ...rivalChances(field[i].name, field[j].name, data.rivals[j]));
        exportRow.hidden = false;
      }
      choose(first, second);
    });
    return panel;
  }

  function fieldTable(field, label) {
    const body = el("tbody", {});
    const table = scroll(label, el("table", { "aria-label": label },
      head(left("Entrant"), "Win", "Top three", "DNF", "Average place"), body));
    const row = (x) => el("tr", {},
      el("th", { scope: "row", class: "name" }, x.name,
        el("span", { class: "small" }, [...x.shared, many(x.appearances, "earlier start")].join(" · "))),
      el("td", {}, rate(x.win)), el("td", {}, rate(x.three)),
      el("td", { class: "soft" }, rate(x.out)), el("td", { class: "soft" }, num(x.place)));
    if (field.length <= 12) {
      body.append(...field.map(row));
      return table;
    }

    // Only change the view. Keeping the whole field in win order also keeps exports stable.
    const order = [["win", "Win chance"], ["three", "Top three chance"], ["out", "Lowest DNF chance"],
      ["place", "Best average place"], ["appearances", "Fewest earlier starts"], ["name", "Name"]];
    const id = `entrant-${++ids}`, status = el("p", { class: "small", role: "status" });
    let by = "win";
    const search = el("input", { type: "search", id, autocomplete: "off", oninput: draw });
    function draw() {
      const text = plain(search.value.trim());
      const found = field.filter((x) => !text || plain(x.name).includes(text));
      if (by === "name") found.sort((a, b) => a.name.localeCompare(b.name, "en"));
      else if (by === "three") found.sort((a, b) => b.three - a.three);
      else if (by !== "win") found.sort((a, b) => a[by] - b[by]);
      body.replaceChildren(...found.map(row));
      table.scrollTop = 0;
      table.hidden = !found.length;
      const count = found.length ? `Showing ${found.length} of ${many(field.length, "entrant")}.` : "No entrants match.";
      status.textContent = count + " Copy and CSV include the full field in order of win chance.";
    }
    draw();
    return [el("div", { class: "tools gap" },
      el("div", { class: "field" }, el("label", { for: id }, "Find an entrant"), search),
      chooser("Order by", order, by, (value) => { by = value; draw(); })), status, table];
  }

  function viewRaces() {
    const box = el("div", {});
    open.view.append(box);
    const { found: f, about } = open, unit = unitOf(f);
    answer(box, "races", { about }, (t) => {
      const more = el("div", { class: "gap" });
      const race = (r, n) => {
        const title = r.title || r.event.replace(/^\d{4}-\S+ /, ""), when = r.when || r.date;
        const stamp = fieldTime(r.date, when);
        const columns = ["name", "chance to win", "chance of the first three", "chance to be out",
          "place to expect", "results through", "event", "date", "when", "on", "repeat", "earlier starts"];
        const rows = r.field.map((x) => [x.name, x.win, x.three, x.out, x.place, r.through,
          title, r.date, when, r.on, Number(t.again), x.appearances]);
        if (about) {
          columns.unshift("competition");
          for (const row of rows) row.unshift(about);
        }
        const fileName = [when.replace("+", "-plus-"), about, title].filter(Boolean).join("-").replace(/[^\p{L}\p{N}]+/gu, "-");
        const label = [about, title, stamp].filter(Boolean).join(" · ");
        const unseen = r.field.filter((x) => !x.appearances).length;
        const copy = [about, t.again ? `Hypothetical repeat on ${stamp}` : "", r.on, r.text].filter(Boolean).join("\n");
        return el("section", { class: "race", role: "group", "aria-label": label },
          el("h2", {}, t.again ? `The last ${unit} once more` : title),
          el("p", { class: "gap" }, t.again ? "No future event is listed, so this forecast repeats the last field on " : "",
            [stamp, r.on].filter(Boolean).join(", "), ". Results through " + day(r.through) + "."),
          unseen ? el("p", { class: "small gap" }, `${unseen} of ${many(r.field.length, "entrant")} ${unseen === 1 ? "has" : "have"} no earlier start in these results.`) : null,
          compareEntrants(r, n, about, t.again, fileName),
          fieldTable(r.field, label),
          share(fileName, copy, [columns, ...rows], "results through " + day(r.through)));
      };
      const skipped = unavailable(t.skipped);
      if (!t.races.length && skipped) return box.replaceChildren(skipped);
      box.replaceChildren(el("p", {}, "Forecasts assume at least one finisher. Only finishers count for the top three. Non-finishers (DNF) share the remaining places when calculating average place."));
      const list = el("div", { class: "gap" });
      previewList(list, t.races, more, race, 6);
      box.append(list, more);
      if (skipped) box.append(skipped);
    });
  }

  /* ----------------------------------------------------------------------------------------------------- */

  document.getElementById("home").addEventListener("click", () => showStart());
  /* A link to a league that is opened where the page is open already. */
  /* The pages that are no file. */
  function elsewhere(wish) {
    if (wish === "record") showRecord();
    else if (wish === "picks") showPicks();
    else if (wish.startsWith(RIVAL)) showPicks(wish.slice(RIVAL.length));
    else return false;
    return true;
  }
  addEventListener("hashchange", () => { const wish = location.hash.slice(1); if (!begin || recorded) return; if (wish.startsWith(LINKED)) openLinked(wish.slice(LINKED.length)); else if (begin.leagues && !elsewhere(wish)) { const one = gameOf(wish); if (one) { showStart(null, true); openLeague(one.league, main.querySelector(".note"), true, one.game); } } });
  addEventListener("dragover", (e) => e.preventDefault());
  addEventListener("drop", (e) => {   /* The browser would open the file in place of the page. */
    e.preventDefault();
    if (dropped && e.dataTransfer.files[0]) dropped(e.dataTransfer.files[0]);
  });

  /* Dark unless somebody wants it light. The recorded pages follow the system, as the site around them does. */
  if (!recorded) {
    const root = document.documentElement, look = { get: () => { try { return localStorage.getItem("statseye-look"); } catch { return null; } } };
    const set = (v) => { root.dataset.theme = v; button.textContent = v === "dark" ? "Light" : "Dark"; button.setAttribute("aria-label", `Use the ${v === "dark" ? "light" : "dark"} colours`); };
    const button = el("button", { type: "button", class: "look", onclick: () => { const v = root.dataset.theme === "dark" ? "light" : "dark"; set(v); try { localStorage.setItem("statseye-look", v); } catch { /* It lasts until the page is closed. */ } } });
    document.body.classList.add("deck");
    set(look.get() === "light" ? "light" : "dark");
    document.querySelector(".mast").append(button);
  }

  (async () => {
    try { begin = await program.start(); } catch (why) { return main.replaceChildren(refusal(why)); }
    const wish = location.hash.slice(1);
    if (!recorded && wish === "practice") {
      showStart(null, true);
      return openPractice(main.querySelector(".note"));
    }
    if (!recorded && wish === "mine") return showLeague();
    if (!recorded && wish.startsWith(LINKED)) return openLinked(wish.slice(LINKED.length));
    if (begin.leagues && elsewhere(wish)) return;
    const one = gameOf(wish), league = one ? one.league : (begin.leagues || []).find((l) => l.id === wish);
    if (league) { showStart(null, true); return openLeague(league, main.querySelector(".note"), true, one?.game); }
    if (begin.samples.some((s) => s.id === wish)) return openSample(wish, main, true);
    const first = /^[0-9a-f]{16}$/.test(wish) ? wish : begin.first && begin.first.file;
    if (first && !recorded) {
      try { return show(await program.file(first), true); } catch { /* It was let go since. */ }
    }
    showStart(begin.first && begin.first.refused ? new Refused(begin.first) : null, true);
  })();
})();
