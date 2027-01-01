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
