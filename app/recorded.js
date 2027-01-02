window.STATSEYE_BUILT = {"start":{"version":"0.3.0rc1","columns":{"games":[{"name":"date","needed":true,"what":"The day it was played, as 2026-12-22."},{"name":"home, away","needed":true,"what":"The two sides. For pairs that change, write Ann Lee / Bo Diaz."},{"name":"home_score, away_score","needed":null,"what":"Higher score wins. Also use 1 and 0 for a known winner."},{"name":"home_low_score, away_low_score","needed":null,"what":"Fewer strokes or penalties win. Outcomes only."},{"name":"home_elapsed, away_elapsed","needed":null,"what":"Faster time wins. Use seconds, M:SS or H:MM:SS. Outcomes only."},{"name":"season","needed":false,"what":"Without it, the year of the date is used."},{"name":"neutral","needed":false,"what":"Use 1 or true on neutral ground. Use 0, false or blank otherwise."},{"name":"decided","needed":false,"what":"Use 1 or true where a game cannot end level, such as in basketball."},{"name":"game_id","needed":false,"what":"Distinct IDs for two results with the same teams, date and competition."},{"name":"competition","needed":false,"what":"Where sides play in more than one."},{"name":"on","needed":false,"what":"What it is played on, such as clay or grass."},{"name":"long","needed":false,"what":"1 for a longer contest, such as best of five among best of three."},{"name":"home_shots, away_shots","needed":false,"what":"Anything else that was counted, in pairs of such columns."},{"name":"home_known_rank, away_known_rank","needed":false,"what":"Any number known before the game, in pairs that begin like this."},{"name":"home_players, away_players","needed":false,"what":"Who started, as Ann Lee;Bo Diaz. Not who came on later. Used where that helped before."},{"name":"line","needed":false,"what":"The closing line of a past game: the margin expected for the home side."},{"name":"home_odds, draw_odds, away_odds","needed":false,"what":"Or its closing odds, as decimals."},{"name":"total_line","needed":false,"what":"The closing total of a past game."},{"name":"home_league, away_league","needed":false,"what":"Which league each side comes from. Used where one competition of several is chosen."}],"races":[{"name":"date","needed":true,"what":"The day of the race, as 2026-12-22."},{"name":"race","needed":true,"what":"Its name. All rows of one race have the same date and name."},{"name":"name","needed":true,"what":"Who took part, one to a row."},{"name":"place","needed":null,"what":"Official finishing place. Use this when a tiebreak decides the winner."},{"name":"high_score","needed":null,"what":"Highest wins, such as points or weight lifted."},{"name":"low_score","needed":null,"what":"Lowest wins, such as strokes or penalties."},{"name":"elapsed","needed":null,"what":"Fastest wins. Use seconds, M:SS or H:MM:SS with optional decimals."},{"name":"competition","needed":false,"what":"Keep competitions separate. Give a label on every row or leave all blank."},{"name":"season","needed":false,"what":"Without it, the year of the date is used."},{"name":"on","needed":false,"what":"The kind of race, such as slalom or an oval."},{"name":"team, car, nation","needed":false,"what":"Any other column of words is shared by who has the same."},{"name":"known_grid","needed":false,"what":"Any number known before the race, in columns that begin like this."}]},"samples":[{"id":"league","title":"A league","what":"Pick any two of eight teams after three seasons."},{"id":"season","title":"Half a season","what":"Ten clubs chase the title with 40 games left."},{"id":"races","title":"Races","what":"Fourteen riders, 60 races complete and two to go."},{"id":"singles","title":"Singles","what":"Eight tennis players, with only the winners recorded."},{"id":"archery","title":"Archery","what":"Rank eight archers by total score over 72 arrows."},{"id":"swimming","title":"Swimming","what":"Compare eight swimmers in backstroke and freestyle."},{"id":"climbing","title":"Speed climbing","what":"Six climbers race in pairs. A fall means a loss."},{"id":"golf","title":"Golf","what":"Four play nine holes. A tie for lowest score stands."},{"id":"running","title":"Cross-country","what":"New runners join a weekly 5 km race."},{"id":"futsal","title":"Futsal","what":"Five clubs, ten games. Wins, draws and losses only."}],"largest":16777216,"minimum_fields":10,"blend":{"sports":["other","soccer","handball","basketball","baseball","ice-hockey","american-football","college-football","australian-football","tennis"],"draws":["auto","allowed","never"]},"leagues":[{"id":"bl1","title":"Bundesliga","source":"OpenLigaDB","license":"ODbL 1.0","sport":"Soccer","points":"3-1-0","through":"2026-12-20","lost":0,"table":true,"learned":["who","rest","cup"]},{"id":"pl","title":"Premier League","source":"OpenLigaDB","license":"ODbL 1.0","sport":"Soccer","points":"3-1-0","through":"2027-01-01","lost":0,"table":true,"learned":["who","rest","cup"]},{"id":"ucl","title":"Champions League","source":"OpenLigaDB","license":"ODbL 1.0","sport":"Soccer","points":"3-1-0","table":false,"phase":true,"through":"2026-12-09","lost":0,"learned":["who","cup"],"note":"These forecasts also learn from the national leagues of 12 countries. For 9 of them no scores of the last weeks are known. Check forecasts uses the games of this competition alone."},{"id":"uel","title":"Europa League","source":"OpenLigaDB","license":"ODbL 1.0","sport":"Soccer","points":"3-1-0","table":false,"phase":true,"through":"2026-12-10","lost":1,"learned":["who","cup"],"note":"These forecasts also learn from the national leagues of 12 countries. For 9 of them no scores of the last weeks are known. Check forecasts uses the games of this competition alone."},{"id":"dfb","title":"DFB-Pokal","source":"OpenLigaDB","license":"ODbL 1.0","sport":"Soccer","points":"3-1-0","table":false,"once":true,"through":"2026-12-02","lost":0,"learned":["who","cup"],"note":"Chances are for 90 minutes. After a draw there is extra time. These forecasts also learn from the first three divisions. Check forecasts uses the games of this competition alone."},{"id":"ere","title":"Eredivisie","source":"OpenLigaDB","license":"ODbL 1.0","sport":"Soccer","points":"3-1-0","through":"2026-12-20","lost":1,"table":true,"learned":["who","rest","cup"]},{"id":"ffb1","title":"Frauen-Bundesliga","source":"OpenLigaDB","license":"ODbL 1.0","sport":"Soccer","points":"3-1-0","through":"2026-12-21","lost":0,"table":true,"learned":["who","rest","cup"]},{"id":"bl2","title":"2. Bundesliga","source":"OpenLigaDB","license":"ODbL 1.0","sport":"Soccer","points":"3-1-0","through":"2026-12-20","lost":0,"table":true,"learned":["who","rest","cup"]},{"id":"bl3","title":"3. Liga","source":"OpenLigaDB","license":"ODbL 1.0","sport":"Soccer","points":"3-1-0","through":"2026-12-20","lost":0,"table":true,"learned":["who","rest","cup"]},{"id":"rln","title":"Regionalliga Nord","source":"OpenLigaDB","license":"ODbL 1.0","sport":"Soccer","points":"3-1-0","through":"2026-12-06","lost":14,"table":true,"learned":["who","rest","cup"]},{"id":"rlno","title":"Regionalliga Nordost","source":"OpenLigaDB","license":"ODbL 1.0","sport":"Soccer","points":"3-1-0","through":"2026-12-12","lost":12,"table":true,"learned":["who","rest","cup"]},{"id":"ol1","title":"Oberliga Niederrhein","source":"OpenLigaDB","license":"ODbL 1.0","sport":"Soccer","points":"3-1-0","through":"2026-12-18","lost":8,"table":true,"learned":["who","rest","cup"]},{"id":"world","title":"National teams","source":"martj42/international_results","license":"CC0","sport":"Soccer","points":"3-1-0","table":false,"through":"2026-11-17","lost":0,"learned":["who","cup"]},{"id":"nfl","title":"NFL","source":"nflverse","license":"CC BY 4.0","sport":"American football","points":"2-1-0","regular":17,"through":"2026-12-31","lost":0,"table":true,"learned":["who","rest","cup"]},{"id":"del","title":"DEL","source":"OpenLigaDB","license":"ODbL 1.0","sport":"Ice hockey","points":"3-2-1-0","regular":52,"note":"Scores and chances are for 60 minutes. A win after that gives two points and a loss one. To come, each side is as likely to win it.","through":"2026-12-31","lost":0,"table":true,"learned":["who","rest","cup"]}]},"app":{"program":"program-71e2ea5c6fd3.zip","numpy":"numpy-2.4.6-cp314-cp314-pyemscripten_2026_0_wasm32.whl"}};
/* Runs StatsEye inside the page. It takes the place of recorded.js and answers what the page would
   otherwise ask of the program on 127.0.0.1: window.STATSEYE_INSIDE(method, path, asked, body).

   Two kinds of workers do it. The desk holds the files and answers at once. A hand does the long
   work, and is ended when that is stopped. They are begun from a blob on purpose: such a worker
   keeps the Content-Security-Policy of this page, under which nothing can be sent anywhere but to
   the place the page came from. A worker begun from an address would have no policy at all. */
(function () {
  "use strict";
  const { start, app } = window.STATSEYE_BUILT;
  const here = new URL(".", location.href).href;
  const source = URL.createObjectURL(new Blob([`import ${JSON.stringify(new URL("worker.js", here).href)};`], { type: "text/javascript" }));
  const LOST = "StatsEye could not load. Check your connection, then reload the page.";
  const FULL = "The work ended before it was done. There may be too little memory for this file: leave out older seasons.";
  const HANDS = 2;   /* Each holds a copy of the program. The second is only begun when the first is busy. */

  function begin(role, heard, broke) {
    const worker = new Worker(source, { type: "module", name: `statseye-${role}` });
    worker.onmessage = ({ data }) => heard(data);
    worker.onerror = (e) => { e.preventDefault(); broke(e.message || "The worker did not start"); };
    worker.postMessage({ role, here, app });
    return worker;
  }

  /* The long work -------------------------------------------------------------------------- */

  const hands = [], waiting = [];
  function hire() {
    const hand = { job: null };
    const gone = () => {
      const { job } = hand;
      dismiss(hand);
      if (job) desk.postMessage({ errand: job.id, kind: "refused", value: FULL });
      next();
    };
    hand.worker = begin("hand", (told) => {
      if (told.broke) return gone();
      if (!hand.job || told.errand !== hand.job.id) return;
      desk.postMessage(told, told.kind === "done" ? [told.value.buffer] : []);
      if (told.kind !== "stage") { hand.job = null; next(); }
    }, gone);
    hands.push(hand);
    return hand;
  }
  function dismiss(hand) {
    hand.worker.terminate();
    hands.splice(hands.indexOf(hand), 1);
  }
  function next() {
    while (waiting.length) {
      const hand = hands.find((h) => !h.job) || (hands.length < HANDS ? hire() : null);
      if (!hand) return;
      hand.job = waiting.shift();
      hand.worker.postMessage({ errand: hand.job.id, work: hand.job.work });
    }
  }
  function stop(id) {
    const at = waiting.findIndex((job) => job.id === id);
    if (at >= 0) return waiting.splice(at, 1);
    const hand = hands.find((h) => h.job && h.job.id === id);
    if (!hand) return;
    dismiss(hand);
    if (!hands.length) hire();   /* Ready for what is asked next. */
    next();
  }

  /* The desk ------------------------------------------------------------------------------- */

  const asked = new Map();
  let count = 0, lost = false;
  const fail = (why) => {
    console.error(why);
    lost = true;
    for (const { no } of asked.values()) no(new Error(LOST));
    asked.clear();
  };
  const desk = begin("desk", (told) => {
    if (told.broke) return fail(told.broke);
    if (told.ready) { if (!hands.length) hire(); return; }
    if (told.begin) { waiting.push({ id: told.begin, work: told.work }); return next(); }
    if (told.end) return stop(told.end);
    const one = asked.get(told.n);
    asked.delete(told.n);
    if (one) one.yes({ status: told.status, text: told.text });
  }, fail);

  window.STATSEYE_INSIDE = async (method, path, what, body) => {
    /* Before a file is open nothing has to be computed, so the page is there at once. */
    if (path === "start") return { status: 200, text: JSON.stringify({ ...start, first: null, today: new Date().toISOString().slice(0, 10) }) };
    const raw = body === undefined ? null : new Uint8Array(await new Blob([body]).arrayBuffer());
    if (lost) throw new Error(LOST);
    return new Promise((yes, no) => {
      const n = ++count;
      asked.set(n, { yes, no });
      desk.postMessage({ n, method, path: `api/${path}`, asked: JSON.stringify(what), raw }, raw ? [raw.buffer] : []);
    });
  };
})();
