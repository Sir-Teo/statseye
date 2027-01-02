"""What the clubs of the European cups did in their own leagues, for :mod:`tools.leagues`.

A club plays few games in Europe and many at home. Telling the cups with both was better on games that
nobody had looked at, see ``research/europe``. The games at home are learned from when the site is built.
They are not in the file of the cup, so that a visitor gets a small one.
"""

import re
import unicodedata
from collections.abc import Iterable

LAND = {
    club: land
    for land, clubs in {
        "ENG": "Arsenal|Aston Villa|Bournemouth|Brentford|Brighton & Hove Albion|Chelsea|Crystal Palace|Everton|Fulham|"
               "Liverpool|Manchester City|Manchester United|Newcastle United|Nottingham Forest|Sunderland|Tottenham Hotspur",
        "ESP": "Athletic Bilbao|Atlético Madrid|Barcelona|Celta Vigo|Girona|Real Betis|Real Madrid|Real Sociedad|Villarreal",
        "ITA": "AC Milan|Atalanta|Bologna|Como|Fiorentina|Inter Milan|Juventus|Lazio|Napoli|Roma",
        "FRA": "AS Monaco|Brest|Lens|Lille|Lyon|Marseille|Nice|Paris Saint-Germain|Rennes|Strasbourg",
        "GER": "Bayer 04 Leverkusen|Borussia Dortmund|Eintracht Frankfurt|FC Bayern München|RB Leipzig|SC Freiburg|"
               "TSG Hoffenheim|VfB Stuttgart",
        "NED": "AZ Alkmaar|Ajax|Feyenoord|NEC Nijmegen|PSV Eindhoven|Twente",
        "POR": "Benfica|Braga|Porto|SC União Torreense|Sporting CP",
        "BEL": "Anderlecht|Club Brugge|Union Saint-Gilloise", "SCO": "Celtic|Rangers",
        "TUR": "Beşiktaş|Fenerbahçe|Galatasaray", "GRE": "AEK Athens|OFI Crete|Olympiacos|PAOK",
        "AUT": "LASK|RB Salzburg|Sturm Graz", "ARM": "FC Ararat-Armenia", "AZE": "Qarabag FK|Sabah",
        "BUL": "Levski Sofia|Ludogorez Rasgrad", "CRO": "Dinamo Zagreb", "CYP": "Omonia|Paphos FC",
        "CZE": "Slavia Prague|Sparta Prague|Viktoria Plzeň", "DEN": "Copenhagen|FC Midtjylland", "HUN": "Ferencváros",
        "ISR": "Hapoel Be'er Sheva|Maccabi Tel Aviv", "KAZ": "FK Kairat", "LVA": "RFS", "NOR": "Bodø/Glimt|Lillestrøm SK|Viking",
        "POL": "Jagiellonia|Lech Poznan", "ROU": "FCSB", "SRB": "Red Star Belgrade", "SUI": "Young Boys",
        "SVK": "Slovan Bratislava", "SVN": "NK Celje", "SWE": "IF Elfsborg|Malmö FF", "UKR": "Dynamo Kyiv|Shakhtar Donetsk",
    }.items()
    for club in clubs.split("|")
}  # fmt: skip
"""The country in whose league a club plays."""
HOME = {
    "bl1": "GER",
    "pl": "ENG",
    "ere": "NED",
    "es1": "ESP",
    "it1": "ITA",
    "fr1": "FRA",
    "pt1": "POR",
}
"""Leagues that :mod:`tools.leagues` has anyway."""
MORE = {"be.1": "BEL", "tr.1": "TUR", "at.1": "AUT", "sco.1": "SCO", "gr.1": "GRE"}
"""Others in openfootball."""
ALSO = {
    "Inter Milan": "FC Internazionale Milano", "Atlético Madrid": "Club Atlético de Madrid", "Athletic Bilbao": "Athletic Club",
    "Sporting CP": "Sporting Clube de Portugal", "Benfica": "Sport Lisboa e Benfica", "Olympiacos": "Olympiakos Piraeus",
    "AEK Athens": "AEK Athen", "PAOK": "PAOK Saloniki", "OFI Crete": "OFI Heraklion", "Lyon": "Olympique Lyonnais",
    "Celta Vigo": "RC Celta de Vigo", "Rennes": "Stade Rennais FC 1901", "Brest": "Stade Brestois 29",
    "Barcelona": "FC Barcelona", "Porto": "FC Porto", "TSG Hoffenheim": "TSG 1899 Hoffenheim", "Copenhagen": "FC København",
}  # fmt: skip
"""What the leagues call those that no rule finds."""


def _words(name: str) -> frozenset[str]:
    flat = unicodedata.normalize("NFKD", name.replace("ø", "o").replace("ı", "i"))
    return frozenset(
        re.findall(r"[a-z0-9]+", flat.encode("ascii", "ignore").decode().lower().replace(".", ""))
    )


def named(land: str, names: Iterable[str]) -> dict[str, str]:
    """What each club of a country is called in the cups, by what its league calls it. A club that could be
    several has none, and is then told from the cups alone."""
    names, out = set(names), {}
    for club in (c for c, x in LAND.items() if x == land):
        if club in names or ALSO.get(club) in names:
            out[club if club in names else ALSO[club]] = club
        elif len(fits := [n for n in names if _words(club) <= _words(n)]) == 1:
            out[fits[0]] = club
    return out


def rows(cups: dict[str, list], homes: dict[str, list]) -> list[dict]:
    """All that the cups are told from, with ``cups`` by title and ``homes`` by country. Games to come are
    only those of the cups."""
    out = []

    def add(g, what: str, home: str, away: str, lands: tuple[str, str]) -> None:
        out.append(dict(date=g.date, season=str(g.season), competition=what, home=home, away=away,
                        home_league=lands[0], away_league=lands[1], home_score=str(g.home_score),
                        away_score=str(g.away_score), neutral=str(g.neutral)))  # fmt: skip

    if lost := sorted(
        {n for games in cups.values() for g in games for n in (g.home, g.away)} - LAND.keys()
    ):
        raise SystemExit(f"tools/europe.py does not say where these play: {', '.join(lost)}")
    for title, games in cups.items():
        for g in games:
            add(g, title, g.home, g.away, (LAND[g.home], LAND[g.away]))
    for land, games in homes.items():
        names = named(land, {n for g in games for n in (g.home, g.away)})
        for g in games:
            if g.home_score != "":
                add(
                    g,
                    land,
                    *(names.get(n, f"{n} ({land})") for n in (g.home, g.away)),
                    (land, land),
                )
    return sorted(out, key=lambda r: (r["date"], r["competition"], r["home"]))


__all__ = ["ALSO", "HOME", "LAND", "MORE", "named", "rows"]
