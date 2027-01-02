"""Put StatsEye in a folder as a web page that needs no installation.

    python -m tools.build_app --into FOLDER
    python -m tools.build_app --into FOLDER --leagues LEAGUES
    python -m http.server 8000 --bind 127.0.0.1 --directory FOLDER

It is the page of ``statseye gui`` with the program inside it. Python and NumPy run in the browser as
WebAssembly, so a file that somebody opens is read in their browser and there is no server that could
receive it. The page's own policy lets it reach only the place it was loaded from.

    index.html style.css ... app.js kit.css    the page, from src/statseye/gui/page
    recorded.js                                web/engine.js, with what was known when it was built
    worker.js                                  web/worker.js
    program-HASH.zip                           src/statseye without what the page never uses
    leagues/                                   the real leagues of ``--leagues``, see tools/leagues.py,
                                               and the track record, see tools/track.py
    runtime/                                   Pyodide with NumPy, each file as pinned below

The runtime is downloaded once, into ``.data/pyodide-VERSION``, and is refused unless its bytes are
those pinned here. The same version of StatsEye always writes the same bytes. ``FOLDER`` has to be new
or empty.
"""

import argparse
import hashlib
import io
import json
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

from statseye.gui.routes import start
from statseye.gui.samples import SAMPLES, csv_of
from statseye.gui.server import page_files
from tools import board, track

ROOT = Path(__file__).resolve().parents[1]
WEB, PACKAGE = ROOT / "web", ROOT / "src/statseye"
PYODIDE = "314.0.8"
NUMPY = "numpy-2.4.6-cp314-cp314-pyemscripten_2026_0_wasm32.whl"
SOURCE = f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE}/full/"
RUNTIME = {
    "pyodide.mjs": "1bb8cc14f9405aaa7cd4e00c12edd0a8539de9cc026618d6ee5a9663f367dc70",
    "pyodide.asm.mjs": "22514b8be6980e28a02c8b1d6387ce8dfe666fc4edf8d547cff5dce29ff4d972",
    "pyodide.asm.wasm": "e14d49ceca9b4a0e274ea918f3a898de2d3880b6e5573a6cfe1a2267ecc70329",
    "python_stdlib.zip": "2bd3394a145bfbbe5bbc9d9d6ab9136abbb986c6fef6c142b3a2962227aa5c28",
    "pyodide-lock.json": "5dc2fc119108bc148c7457dc86e7675b5c87e1cafd420b9c34c1eaef7b36c010",
    NUMPY: "a292c1f5d7d8a2208cd5e94fc467604c131cabcd2fc14fed6eefde121e7fabdf",
}
"""The files of the runtime and their SHA-256."""
CACHE = ROOT / f".data/pyodide-{PYODIDE}"
POLICY = (
    "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; "
    "style-src 'self'; connect-src 'self'; img-src 'self' data: blob:; "
    "base-uri 'none'; form-action 'none'"
)
"""Nothing can be loaded from, or sent to, any other place. The workers are under it too."""
PROGRAM = "program-{}.zip"
LEFT_OUT = "engine/", "_rerun.c", "nba.sha256", "nba-reissued.sha256"
"""The season application, which needs a server, and what only the command line uses."""


def runtime(cache: Path = CACHE) -> dict[str, bytes]:
    """Each file of the runtime, from the cache or else from where Pyodide publishes it."""
    out = {}
    for name, pinned in RUNTIME.items():
        kept = Path(cache) / name
        if kept.is_file():
            raw = kept.read_bytes()
        else:
            asked = Request(SOURCE + name, headers={"User-Agent": "statseye"})
            with urlopen(asked, timeout=120) as f:
                raw = f.read()
        if hashlib.sha256(raw).hexdigest() != pinned:
            raise SystemExit(f"{name} of Pyodide {PYODIDE} is not the file that was pinned")
        if not kept.is_file():
            kept.parent.mkdir(parents=True, exist_ok=True)
            kept.write_bytes(raw)
        out[name] = raw
    return out


def program() -> bytes:
    """The package as a ZIP, with the same bytes for the same source."""
    release = start()["version"]
    files = {
        "statseye/" + name: path.read_bytes()
        for path in sorted(PACKAGE.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".so"
        and not (name := path.relative_to(PACKAGE).as_posix()).startswith((*LEFT_OUT, "gui/page/"))
    }  # fmt: skip
    for name in ("adaptive.csv", "adaptive-results.csv"):
        files[f"statseye/gui/practice/{name}"] = (ROOT / "examples" / name).read_bytes()
    files[f"statseye-{release}.dist-info/METADATA"] = (
        f"Metadata-Version: 2.1\nName: statseye\nVersion: {release}\n".encode()
    )
    files["LICENSE"] = (ROOT / "LICENSE").read_bytes()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as packed:
        for name, raw in sorted(files.items()):
            packed.writestr(zipfile.ZipInfo(name), raw, zipfile.ZIP_DEFLATED, 9)
    return out.getvalue()


def write(folder: Path, cache: Path = CACHE, leagues: Path | None = None,
          record: Path = track.FOLDER) -> dict[str, int]:  # fmt: skip
    """Write the page with the program in it. Gives each file with its size. ``leagues`` is a folder
    that :mod:`tools.leagues` wrote, and ``record`` what :mod:`tools.track` keeps."""
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()):
        raise SystemExit(f"{folder} is not empty")
    packed = program()
    name = PROGRAM.format(hashlib.sha256(packed).hexdigest()[:12])
    some = json.loads((leagues / "leagues.json").read_text("utf-8")) if leagues else []
    known = start() | ({"leagues": some} if some else {})
    built = json.dumps({"start": known, "app": {"program": name, "numpy": NUMPY}},
                       separators=(",", ":"), allow_nan=False)  # fmt: skip
    page = page_files()
    policy = f'<meta http-equiv="Content-Security-Policy" content="{POLICY}">\n'
    charset = '<meta charset="utf-8">\n'
    page["index.html"] = page["index.html"].replace(charset, charset + policy, 1)
    texts = page | {f"{sample}.csv": csv_of(sample) for sample in SAMPLES} | {
        "recorded.js": f"window.STATSEYE_BUILT = {built};\n{(WEB / 'engine.js').read_text('utf-8')}",
        "worker.js": (WEB / "worker.js").read_text("utf-8"),
    }  # fmt: skip
    files = {k: v.encode() for k, v in texts.items()} | {name: packed}
    for league in some:
        names = f"{league['id']}.csv", *(f"{league['id']}-{what}.bin" for what in league["learned"])
        files |= {f"leagues/{name}": (leagues / name).read_bytes() for name in names}
    if some:
        known = track.told(record)
        now = json.dumps(known, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        files["leagues/track.json"] = now.encode()
        # The first page of the site shows all of it.
        files["leagues/forecasts.json"] = json.dumps({"made": known["last"], "leagues": board.board(leagues), "played": board.played(known)}, ensure_ascii=False,
                                                     separators=(",", ":"), allow_nan=False).encode()  # fmt: skip
    files |= {f"runtime/{k}": v for k, v in runtime(cache).items()}
    (folder / "runtime").mkdir(parents=True, exist_ok=True)
    if some:
        (folder / "leagues").mkdir()
    for name, raw in files.items():
        (folder / name).write_bytes(raw)
    return {name: len(raw) for name, raw in files.items()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--into", type=Path, required=True, metavar="FOLDER")
    parser.add_argument("--leagues", type=Path, help="a folder that tools.leagues wrote")
    asked = parser.parse_args(argv)
    sizes = write(asked.into, leagues=asked.leagues)
    for name, size in sizes.items():
        print(f"{size:>11,}  {name}")
    print(f"{sum(sizes.values()):>11,}  in all")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
