/* The spread of outcomes of a game: each dot is one of 100 ways it may end, all as likely.

   StatsEye.spread(host, answer, {read})

   host    an element that is filled with the drawing and drawn again when its width changes
   answer  a "game" as the program tells it: home, away, dots (100 margins, home less away, from
           the lowest), edge (half the width of what ends level, or 0), whole, margin
   read    called with a sentence while a place is pointed at, and with null after

   The home side is on the left, so its wins run to the left from the level line. Filled dots are the
   middle 80 of the 100. Nothing here is drawn at random. */
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const WAYS = 100, OUTER = 10;

  function make(name, attrs, parent) {
    const node = document.createElementNS(NS, name);
    for (const k in attrs) node.setAttribute(k, attrs[k]);
    if (parent) parent.append(node);
    return node;
  }

  /* 1 where the home side wins, -1 where the away side does, 0 where it ends level. */
  const side = (x, edge) => (x > edge ? 1 : x < -edge ? -1 : edge ? 0 : x >= 0 ? 1 : -1);
  /* The margin a game ends with, where margins are whole: the least a side wins by is one. */
  const ended = (x, edge) => side(x, edge) * Math.max(1, Math.round(Math.abs(x)));

  function nice(x) {
    const ten = 10 ** Math.floor(Math.log10(x));
    return [1, 2, 5, 10].map((k) => k * ten).find((v) => v >= x * 0.999);
  }

  /* Where each dot goes, in units of the width: {x, y (0 is the lowest)}, and what stands below. */
  function layout(a, width) {
    const edge = a.edge || 0, small = width < 520;
    const ways = a.dots.map((x, i) => ({ i, x, side: side(x, edge) }));
    if (!a.margin) return counted(ways, width, small);
    const ends = ways.map((w) => ended(w.x, edge));
    const low = Math.min(...ends), high = Math.max(...ends);
    if (a.whole && high - low < 15) return whole(ways, ends, low, high, edge, width, small);
    return binned(ways, edge, width, small, a.whole);
  }

  /* Few whole margins: every margin has a block of its own. */
  function whole(ways, ends, low, high, edge, width, small) {
    const many = new Map();
    ends.forEach((n) => many.set(n, (many.get(n) || 0) + 1));
    const places = [];
    for (let n = high; n >= low; n--) if (n || edge) places.push(n);
    const most = Math.max(...many.values());
    let wide = Math.max(1, Math.ceil(most / (small ? 10 : 8)));
    const gap = 0.9;
    const d = Math.min(24, width / (places.length * (wide + gap)));
    const each = d * (wide + gap), left = (width - each * places.length) / 2;
    const middle = new Map(places.map((n, k) => [n, left + each * (k + 0.5)]));
    const put = new Map(), out = [];
    /* From the level line outwards, so that the filled dots stay together. */
    const order = ways.slice().sort((p, q) => Math.abs(p.x) - Math.abs(q.x));
    for (const w of order) {
      const n = ends[w.i], k = put.get(n) || 0, across = Math.min(wide, many.get(n));
      put.set(n, k + 1);
      out[w.i] = { ...w, n, px: middle.get(n) + ((k % across) - (across - 1) / 2) * d, row: Math.floor(k / wide) };
    }
    const zero = edge ? null : (middle.get(1) + middle.get(-1)) / 2;
    const ticks = places.map((n) => ({ at: middle.get(n), said: n ? String(Math.abs(n)) : "level" }));
    return { ways: out, d, ticks, zero, step: 1, half: (d * wide) / 2,
             stops: places.map((n) => ({ at: middle.get(n), n })) };
  }

  /* Many margins: narrow bins that begin at the level line. */
  function binned(ways, edge, width, small, isWhole) {
    const low = ways[0].x, high = ways[WAYS - 1].x;
    let bin = (high - low) / (small ? 23 : 31);
    const inside = edge ? Math.max(1, Math.round((2 * edge) / bin)) : 0;
    /* A band of level ends that is narrower than a bin still has a column, and the others stay as wide
       as they are, or each dot would lie by itself. */
    const inner = edge ? (2 * edge) / inside : bin;
    if (edge && inner > bin / 2) bin = inner;
    const of = (x) => {
      if (Math.abs(x) <= edge && edge) return Math.min(inside - 1, Math.floor((edge - x) / inner));
      return x > 0 ? -1 - Math.floor((x - edge) / bin) : inside + Math.floor((-x - edge) / bin);
    };
    const first = of(high), last = of(low), cols = last - first + 1;
    const d = Math.min(30, width / cols), left = (width - d * cols) / 2;
    const across = (x) => (x > edge ? (edge - x) / bin : x < -edge ? inside + (-x - edge) / bin : (edge - x) / inner);
    const at = (x) => left + (across(x) - first) * d;
    const put = new Map(), out = [];
    for (const w of ways) {
      const c = of(w.x), k = put.get(c) || 0;
      put.set(c, k + 1);
      out[w.i] = { ...w, col: c, px: left + (c - first + 0.5) * d, row: k };
    }
    const far = Math.max(high, -low), step = nice(far / (small ? 2.6 : 4));
    const ticks = [{ at: at(0), said: "level" }];
    for (let k = 1; k * step <= far; k++)
      for (const way of [1, -1]) {
        const x = at(way * k * step);
        if (x > left + 6 && x < width - left - 6) ticks.push({ at: x, said: String(+(k * step).toPrecision(3)) });
      }
    const stops = [];
    for (let c = first; c <= last; c++) {
      const from = c < 0 ? edge + (-1 - c) * bin : c >= inside ? edge + (c - inside) * bin : 0;
      const way = c < 0 ? 1 : c >= inside ? -1 : 0;
      const n = isWhole ? Math.max(1, Math.ceil(from)) : +from.toPrecision(2);
      stops.push({ at: left + (c - first + 0.5) * d, n: way * n, least: from === edge });
    }
    return { ways: out, d, ticks, zero: at(0), edges: edge ? [at(edge), at(-edge)] : null, half: d / 2, stops };
  }

  /* Only who won is known: the dots are counted and stand beside the line. */
  function counted(ways, width, small) {
    const rows = small ? 7 : 5, d = Math.min(30, (width - 24) / Math.ceil(WAYS / rows + 1));
    const sides = [1, 0, -1].map((s) => ways.filter((w) => w.side === s));
    const cols = sides.map((s) => Math.ceil(s.length / rows));
    const all = cols[0] + cols[1] + cols[2], gap = 12;
    const line = (width - all * d - gap) / 2 + cols[0] * d + gap / 2;
    const out = [];
    sides[0].slice().reverse().forEach((w, k) => (out[w.i] = { ...w, px: line - gap / 2 - (Math.floor((sides[0].length - 1 - k) / rows) + 0.5) * d, row: (sides[0].length - 1 - k) % rows }));
    [...sides[1], ...sides[2].slice().reverse()].forEach((w, k) => (out[w.i] = { ...w, px: line + gap / 2 + (Math.floor(k / rows) + 0.5) * d, row: k % rows }));
    return { ways: out, d, ticks: [], zero: line, stops: [], half: d / 2, plain: true };
  }

  function draw(host, a, made) {
    const width = Math.max(240, Math.floor(host.clientWidth));
    const plan = layout(a, width);
    const rows = Math.max(...plan.ways.map((w) => w.row)) + 1;
    const top = 10, ground = Math.round(top + rows * plan.d + 4);
    const height = ground + (plan.plain ? 6 : 52);
    const svg = made.svg;
    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    svg.setAttribute("width", width);
    svg.setAttribute("height", height);
    made.back.replaceChildren();
    if (!plan.plain) {
      make("line", { x1: 0, x2: width, y1: ground, y2: ground, class: "ground" }, made.back);
      for (const x of plan.edges || (plan.zero === null ? [] : [plan.zero]))
        make("line", { x1: x, x2: x, y1: 0, y2: ground + 5, class: "zero" }, made.back);
      const taken = [];
      const put = (t) => {
        const text = make("text", { x: t.at, y: ground + 19, "text-anchor": "middle" }, made.back);
        text.textContent = t.said;
        if (t.said === "level") text.setAttribute("class", "strong");
        const half = text.getComputedTextLength() / 2 + 5;
        if (taken.some(([p, q]) => t.at + half > p && t.at - half < q)) return text.remove();
        taken.push([t.at - half, t.at + half]);
      };
      plan.ticks.slice().sort((p, q) => (q.said === "level") - (p.said === "level")).forEach(put);
      /* What the middle 80 span. */
      const held = plan.ways.filter((w) => w.i >= OUTER && w.i < WAYS - OUTER).map((w) => w.px);
      const from = Math.min(...held) - plan.d / 2, to = Math.max(...held) + plan.d / 2, y = ground + 38;
      make("path", { d: `M${from} ${y - 4}v8M${from} ${y}H${to}M${to} ${y - 4}v8`, class: "span" }, made.back);
      const label = make("text", { x: (from + to) / 2, y: y + 4, "text-anchor": "middle" }, made.back);
      label.textContent = "middle 80 of 100";
      const half = label.getComputedTextLength() / 2 + 6;
      make("rect", { x: (from + to) / 2 - half, y: y - 8, width: 2 * half, height: 16, fill: "var(--plane)" }, made.back);
      made.back.append(label);
    } else {
      make("line", { x1: plan.zero, x2: plan.zero, y1: 0, y2: ground, class: "zero" }, made.back);
    }
    const r = Math.max(1.5, plan.d * 0.41 - 0.8);
    plan.ways.forEach((w, i) => {
      const dot = made.dots[i], kind = w.side > 0 ? "home" : w.side < 0 ? "away" : "even";
      const outer = !plan.plain && (i < OUTER || i >= WAYS - OUTER);
      dot.setAttribute("class", `way ${kind}${outer ? " outer" : ""}`);
      dot.setAttribute("r", r);
      dot.style.transform = `translate(${w.px}px,${ground - 4 - (w.row + 0.5) * plan.d}px)`;
    });
    made.plan = plan;
    made.ground = ground;
    made.width = width;
    host.dataset.stops = plan.stops.length;
  }

  function spread(host, answer, options = {}) {
    const read = options.read || (() => {});
    let made = host.spread;
    if (!made) {
      host.classList.add("spread");
      host.replaceChildren();
      const svg = make("svg", { "aria-hidden": "true", focusable: "false" }, host);
      made = host.spread = { svg, back: make("g", {}, svg), cut: make("line", { class: "cut", visibility: "hidden" }, svg), dots: [], at: null };
      for (let i = 0; i < WAYS; i++) made.dots.push(make("circle", { cx: 0, cy: 0 }, svg));
      host.addEventListener("pointermove", (e) => {
        const box = host.getBoundingClientRect(), x = ((e.clientX - box.left) / box.width) * made.width;
        const near = made.plan.stops.reduce((best, s, k) => (Math.abs(s.at - x) < Math.abs(made.plan.stops[best].at - x) ? k : best), 0);
        point(near);
      });
      host.addEventListener("pointerleave", () => point(null));
      host.addEventListener("blur", () => point(null));
      host.addEventListener("keydown", (e) => {
        const last = made.plan.stops.length - 1;
        const from = made.at === null ? Math.round(last / 2) : made.at;
        const to = { ArrowLeft: from - 1, ArrowRight: from + 1, ArrowDown: from - 1, ArrowUp: from + 1, Home: 0, End: last }[e.key];
        if (to === undefined || last < 0) return e.key === "Escape" ? point(null) : undefined;
        e.preventDefault();
        point(made.at === null ? from : Math.max(0, Math.min(last, to)));
      });
      new ResizeObserver(() => {
        if (made.answer && Math.floor(host.clientWidth) !== made.width) draw(host, made.answer, made);
      }).observe(host);
    }
    const point = (k) => {
      const a = made.answer, stops = made.plan.stops;
      made.at = stops.length ? k : null;
      if (made.at === null) {
        made.dots.forEach((d) => d.classList.remove("dim"));
        made.cut.setAttribute("visibility", "hidden");
        if (stops.length) host.setAttribute("aria-valuetext", "nothing pointed at");
        return made.read(null);
      }
      const s = stops[k], way = Math.sign(s.n), n = Math.abs(s.n), edge = a.edge || 0;
      const least = !way || s.least || (a.whole && n === 1);
      const holds = (x) => {
        const w = side(x, edge);
        return w === way && (least || (a.whole ? Math.max(1, Math.round(Math.abs(x))) >= n : Math.abs(x) >= n));
      };
      const many = a.dots.filter((x, i) => {
        const yes = holds(x);
        made.dots[i].classList.toggle("dim", !yes);
        return yes;
      }).length;
      made.cut.setAttribute("visibility", "visible");
      for (const [name, v] of [["x1", s.at], ["x2", s.at], ["y1", 0], ["y2", made.ground]]) made.cut.setAttribute(name, v);
      const who = way > 0 ? a.home : a.away;
      const said = !way ? `Level: ${many} of 100` : least ? `${who} win: ${many} of 100` : `${who} by ${n} or more: ${many} of 100`;
      host.setAttribute("aria-valuenow", k);
      host.setAttribute("aria-valuetext", said);
      made.read(said);
    };
    made.answer = answer;
    made.read = read;
    made.at = null;
    draw(host, answer, made);
    host.setAttribute("aria-label", `100 ways ${answer.home} against ${answer.away} may end`);
    if (made.plan.stops.length) {
      host.tabIndex = 0;
      host.setAttribute("role", "slider");
      host.setAttribute("aria-valuemin", 0);
      host.setAttribute("aria-valuemax", made.plan.stops.length - 1);
      host.setAttribute("aria-valuenow", Math.round((made.plan.stops.length - 1) / 2));
      host.setAttribute("aria-valuetext", "nothing pointed at");
    } else {
      for (const name of ["tabindex", "aria-valuemin", "aria-valuemax", "aria-valuenow", "aria-valuetext"]) {
        host.removeAttribute(name);
      }
      host.setAttribute("role", "img");
    }
    made.dots.forEach((d) => d.classList.remove("dim"));
    made.cut.setAttribute("visibility", "hidden");
    /* From one answer to the next the dots move. The first ones begin where they belong. */
    requestAnimationFrame(() => requestAnimationFrame(() => host.classList.add("moves")));
    return made;
  }

  window.StatsEye = Object.assign(window.StatsEye || {}, { spread, ended, side });
})();
