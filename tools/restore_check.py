"""Read-only backup verification followed by an isolated NBA startup check."""

import argparse
import json
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

from statseye import Ledger
from statseye.live import load_predictor
from statseye.nba_feeds import Catalog
from statseye.rotation_trial import Trial

from .backup import verify


def check(root, archive, model, shadow=None, trial=None):
    manifest = verify(root)
    status = json.loads((root / "live/status.json").read_text())
    with tempfile.TemporaryDirectory() as folder:
        scratch = Path(folder)
        ledger = shutil.copyfile(root / "live/observations.sqlite", scratch / "ledger.sqlite")
        with Ledger(ledger) as db:
            rows = db.verify()
            if db.watermark != manifest["watermark"]:
                raise ValueError("restored watermark mismatch")
        path = shutil.copyfile(root / archive, scratch / "archive.sqlite")
        predictor = load_predictor(
            SimpleNamespace(
                archive=path,
                through=None,
                model=root / model,
                shadow=root / shadow if shadow else None,
            )
        )
        Catalog(root / "nba", predictor.year)
        challenger = Trial(predictor, root / trial).model if trial else None
        if predictor.model != status["model"] or challenger != status.get("trial"):
            raise ValueError("restored model identities differ from recorded status")
        print("verified", rows, "ledger rows at", manifest["watermark"], "model", predictor.model)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    for key in ("archive", "model", "shadow", "trial"):
        parser.add_argument("--" + key, required=key in ("archive", "model"))
    check(**vars(parser.parse_args()))
