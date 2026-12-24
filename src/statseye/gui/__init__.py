"""StatsEye in a browser, for a file of scores and no wish to write code.

    statseye gui                  # then drop a file on the page, or try an invented one
    statseye gui games.csv        # with a file open
    statseye gui --port 9000      # on this port. Without it, 8766 or any that is free
    statseye gui --no-browser     # only print the address

The file is that of ``statseye sport``, ``season`` or ``race``, see there, and the page finds out by
itself which. It answers what these commands answer, with the same numbers. The file is read in
memory, is not written anywhere and does not leave this computer. To explore a whole season of it,
the page hands it through a pipe to a second process here, which holds it in memory too. Ctrl-C
stops the page and whatever it was working on.
"""

import argparse
import signal
import sys
import threading
import webbrowser
from pathlib import Path


def _end(*_) -> None:
    raise KeyboardInterrupt


def _deaf() -> None:
    if threading.current_thread() is threading.main_thread():
        for told in (signal.SIGINT, signal.SIGTERM):
            signal.signal(told, signal.SIG_IGN)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="statseye gui", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", nargs="?", type=Path, help="a file of scores or races, as CSV")
    parser.add_argument("--port", type=int, help="the port to listen on (8766, or any free one)")
    parser.add_argument("--no-browser", action="store_true", help="only print the address")
    args = parser.parse_args(argv)
    from .desk import Desk
    from .read import LARGEST, Refused
    from .server import PORT, Server

    if args.port is not None and not 0 <= args.port < 65536:
        raise ValueError("a port is a number from 0 to 65535")
    desk = Desk()
    if args.file:
        with args.file.open("rb") as f:
            raw = f.read(LARGEST + 1)
        try:
            desk.first = {"file": desk.open(raw, args.file.name).id}
        except Refused as why:
            desk.first = {"refused": str(why), **why.more}
    try:
        server = Server(desk, PORT if args.port is None else args.port)
    except OSError as why:
        if args.port is not None:
            desk.close()
            raise ValueError(f"port {args.port} is taken. Give another, or none") from why
        server = Server(desk, 0)
    # To be told to end is to end cleanly too, with the work that is under way.
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, _end)
    with server:
        print(f"open {server.address}   Ctrl-C stops it", flush=True)
        if not args.no_browser:
            threading.Thread(target=webbrowser.open, args=(server.address,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            _deaf()  # It is ending already. To be told so again is no reason to do it badly.
            print("stopped", file=sys.stdout, flush=True)
    return 0


__all__ = ["main"]
