/* A picture of the coming games, to post where the league talks.

   StatsEye.week(games)                     the games of the first seven days with a game, ten at most
   StatsEye.whole(shares)                   shares as whole percentages that add up to 100
   StatsEye.told(shares)                    the same as text, with <1% and >99%
   StatsEye.picture(canvas, {title, games, note, font})

   games  as the program tells them: date, home, away, win, level (null where none can be), lose

   It is drawn on this computer, always in light colours and at one width, so that it looks the same
   to everybody who gets it. */
(function () {
  "use strict";
  const WIDE = 1080, EDGE = 64, MOST = 10, ROW = 124, DAY = 58;
  const INK = "#142037", SOFT = "#526077", LINE = "#dce3ea", HOME = "#257de0", DRAW = "#97a6b5", AWAY = "#f47230";
  const DATE = { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" };
  const noon = (iso) => Date.parse(iso + "T12:00:00Z");

  function week(games) {
    const some = [...games].sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
    const within = some.filter((g) => noon(g.date) - noon(some[0].date) < 7 * 86400000);
    return { games: within.slice(0, MOST), left: Math.max(0, within.length - MOST) };
  }

  /* Rounded on their own, three shares can add up to 99 or 101. The largest remainders get the rest. */
  function whole(shares) {
    const out = shares.map((p) => Math.floor(p * 100 + 1e-9));
    const order = shares.map((p, i) => [p * 100 - out[i], i]).sort((a, b) => b[0] - a[0] || a[1] - b[1]);
    for (let i = 0, left = 100 - out.reduce((a, b) => a + b, 0); i < left; i++) out[order[i % out.length][1]] += 1;
    return out;
  }

  /* The same as text. What may still happen is not called impossible, nor certain. */
  const told = (shares) => whole(shares).map((n, i) => (n === 0 && shares[i] > 0 ? "<1%" : n === 100 && shares[i] < 1 ? ">99%" : `${n}%`));

  function picture(canvas, { title, games, note = [], font = "sans-serif" }) {
    const days = new Set(games.map((g) => g.date)).size, top = 236;
    const high = top + days * DAY + games.length * ROW + 40 + note.length * 34 + 70;
    canvas.width = WIDE; canvas.height = high;
    const ink = canvas.getContext("2d"), right = WIDE - EDGE;
    const write = (text, x, y, { size = 28, least = size, weight = 400, color = INK, align = "left", room = WIDE } = {}) => {
      const set = (px) => { ink.font = `${weight} ${px}px ${font}`; };
      ink.fillStyle = color; ink.textAlign = align;
      /* A long name is first set smaller, and cut only where that is not enough. */
      for (set(size); size > least && ink.measureText(text).width > room;) set(size -= 1);
      let said = text;
      const letters = Array.from(text);
      while (ink.measureText(said).width > room && letters.length > 1) { letters.pop(); said = letters.join("").trimEnd() + "\u2026"; }
      ink.fillText(said, x, y);
      return ink.measureText(said).width;
    };
    const box = (x, y, w, h, color, round = 0) => { ink.fillStyle = color; ink.beginPath(); ink.roundRect(x, y, w, h, round); ink.fill(); };

    box(0, 0, WIDE, high, "#ffffff");
    write(title, EDGE, 104, { size: 56, weight: 700, room: right - EDGE });
    const draws = games.some((g) => g.level !== null);
    let x = EDGE;
    write("Chance of each result", x, 156, { color: SOFT });
    /* The sides are named by where they stand, as on neutral ground nobody is at home. */
    for (const [color, text] of [[HOME, "Left side wins"], draws ? [DRAW, "Draw"] : null, [AWAY, "Right side wins"]].filter(Boolean)) {
      box(x, 180, 22, 22, color, 5);
      x += 32 + write(text, x + 32, 200, { size: 24, color: SOFT }) + 36;
    }

    let y = top, last = "";
    for (const g of games) {
      if (g.date !== last) {
        last = g.date;
        box(EDGE, y, right - EDGE, 2, LINE);
        write(new Date(noon(g.date)).toLocaleDateString("en-GB", DATE), EDGE, y + 42, { size: 26, weight: 600, color: SOFT });
        y += DAY;
      }
      const level = g.level !== null, [home, second, third] = told(level ? [g.win, g.level, g.lose] : [g.win, g.lose]);
      const away = level ? third : second, middle = (right - EDGE) / 2 - (level ? 46 : 12);
      const one = Math.max(104, write(home, EDGE, y + 44, { size: 40, weight: 700 }) + 16);
      const other = Math.max(104, write(away, right, y + 44, { size: 40, weight: 700, align: "right" }) + 16);
      const name = { size: 32, least: 23 };
      write(g.home, EDGE + one, y + 42, { ...name, weight: g.win > g.lose ? 650 : 400, room: middle - one });
      write(g.away, right - other, y + 42, { ...name, weight: g.lose > g.win ? 650 : 400, align: "right", room: middle - other });
      if (level) write(second, WIDE / 2, y + 42, { size: 28, color: SOFT, align: "center" });
      const parts = [[g.win, HOME], [level ? g.level : 0, DRAW], [g.lose, AWAY]].filter(([p]) => p > 0);
      const width = right - EDGE - 4 * (parts.length - 1);
      let at = EDGE;
      for (const [p, color] of parts) { box(at, y + 62, p * width, 18, color, Math.min(5, p * width / 2)); at += p * width + 4; }
      y += ROW;
    }
    box(EDGE, y, right - EDGE, 2, LINE);
    y += 46;
    for (const text of note) { write(text, EDGE, y, { size: 24, color: SOFT, room: right - EDGE }); y += 34; }
    write("StatsEye", EDGE, y + 14, { size: 26, weight: 700, color: "#007968" });
  }

  window.StatsEye = Object.assign(window.StatsEye || {}, { week, whole, told, picture });
})();
