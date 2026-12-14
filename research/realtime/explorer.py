"""Pack reproducible aggregate results into an offline latency explorer."""

import json

from .acquire import HERE, ROOT


def read(key):
    return json.loads((HERE / (key + ".json")).read_text())["results"]


def season(prefix):
    panels = {}
    for key, r in read(prefix + "grade").items():
        panels[key] = {}
        for name in ("book", "tight"):
            g = r["panels"][name]
            panels[key][name] = dict(
                scheduled=r["scheduled"],
                observed=r["observed"],
                n=g["n"],
                brier=g["brier"]["means"],
                log=g["log"]["means"],
                execution=g["execution"],
            )
    data = {}
    for window, r in read(prefix + "timing").items():
        data[window] = dict(
            n=r["matched"]["n"],
            anchors=r["anchors"],
            changes=r["changes"],
            brier=r["matched"]["brier"]["means"],
            log=r["matched"]["log"]["means"],
        )
    return dict(panels=panels, timing=data)


def run():
    data = dict(current=season(""), previous=season("previous_"))
    stress = json.loads((HERE / "stress.json").read_text())
    for season_key, panel in data.items():
        panel["stress"] = stress[season_key]["results"]
    markup = (HERE / "template.html").read_text()
    payload = json.dumps(data, allow_nan=False, sort_keys=True, separators=(",", ":"))
    (ROOT / "explorer.html").write_text(markup.replace("/*DATA*/", payload))


if __name__ == "__main__":
    run()
