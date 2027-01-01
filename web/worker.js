/* One worker of engine.js with the program in it. It is told first which part it plays. What it is
   sent while it loads waits its turn. Everything it loads comes from beside this page. */
let python, role, turn = Promise.resolve();

async function load({ role: part, here, app }) {
  role = part;
  const runtime = new URL("runtime/", here).href;
  const program = fetch(new URL(app.program, here));
  const { loadPyodide } = await import(new URL("pyodide.mjs", runtime).href);
  python = await loadPyodide({ indexURL: runtime });
  await python.loadPackage(new URL(app.numpy, runtime).href, { messageCallback: () => {} });
  const told = await program;
  if (!told.ok) throw new Error(`${told.status} for ${app.program}`);
  python.unpackArchive(await told.arrayBuffer(), "zip", { extractDir: "/program" });
  /* Python's bytes cross over as a copy of their own. */
  python.registerJsModule("page", {
    begin: (begin, work) => postMessage({ begin, work }),
    end: (end) => postMessage({ end }),
    tell: (errand, kind, value) => postMessage({ errand, kind, value }),
  });
  python.runPython(`
import sys
sys.path.insert(0, "/program")
from pyodide.ffi import to_js
import page
from statseye.gui.within import Front, labour
front = Front(lambda id, work: page.begin(id, to_js(work)), page.end)
def answer(method, path, asked, raw):
    return to_js(front.answer(method, path, asked, raw.to_bytes() if raw else b""))
def heard(id, kind, value):
    front.heard(id, kind, value.to_bytes() if kind == "done" else value)
def work(id, raw):
    labour(raw.to_bytes(), lambda kind, value: page.tell(id, kind, to_js(value)))
`);
  if (role === "desk") postMessage({ ready: true });
}

const call = (name, ...given) => {
  const made = python.globals.get(name);
  try { return made(...given); } finally { made.destroy(); }
};

function take(data) {
  if (data.role) return load(data);
  if (role === "hand") return call("work", data.errand, data.work);
  if (data.errand) return call("heard", data.errand, data.kind, data.value);
  const [status, text] = call("answer", data.method, data.path, data.asked, data.raw);
  postMessage({ n: data.n, status, text });
}

onmessage = ({ data }) => {
  turn = turn.then(() => take(data)).catch((why) => postMessage({ broke: String(why && why.stack || why) }));
};
