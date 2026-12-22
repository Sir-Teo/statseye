"""Settings for sports that were tuned, and a start for the ones that were not.

The numbers were frozen before the held-out games were scored: tennis in
``research/climb/frozen2.json``, soccer with line-ups in ``frozen3.json``, baseball
in ``frozen18.json``, hockey in ``frozen13.json``, the NFL with quarterbacks' records in
``frozen14.json``, and the others in ``frozen.json``. Those for use without odds are in
``frozen19.json``. Change them there first, with a new study.

Baseball: The information used here was obtained free of charge from and is copyrighted by
Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
"""

from math import erf, sqrt

from .skill import Kind, Settings

TUNED: dict[str, Settings] = {
    "nba": Settings(
        scale=13,
        draws=False,
        band=0.0,
        noise=0.6898476367232503,
        line=0.24440709489033566,
        cap=2.3450726473872097,
        out=0.9,
        stray=1.0456543044220252,
        home=0.17,
        home_sd=0.1,
        home_drift=0.0029916030100778286,
        long=1.0,
        kinds={"team": Kind(0.2726282163291041, 0.010623602708170598, 0.0, 0.0),
               "player": Kind(0.2852579296923393, 0.0017283830782508405, 0.95, 0.0)},
        factors={"back_to_back": 0.6492075665200508,
                 "short_rest": 0.010840551868797418,
                 "r_*": 1.6420333529068643},
        measures={},
    ),
    "nfl": Settings(
        scale=14,
        draws=True,
        band=0.005,
        noise=0.4642965492801213,
        line=0.26022830248349016,
        cap=1.5066509875374,
        out=0.8497079467294658,
        stray=0.8736513339807905,
        home=0.14,
        home_sd=0.1,
        home_drift=0.004501595374320457,
        long=1.0,
        kinds={"team": Kind(0.12692223258253832, 0.02775196167745803, 0.7219286056922767, 0.0),
               "qb": Kind(0.292839120612627, 0.016172328968989316, 0.9892706977087149, -0.08705855117684128)},
        factors={},
        measures={},
    ),
    # As "nfl", with the factors of ``statseye.football.Form``: the quarterbacks' own records.
    "nfl-passer": Settings(
        scale=14,
        draws=True,
        band=0.005,
        noise=0.49601616435260526,
        line=0.26022830248349016,
        cap=1.087589676511782,
        out=0.8262502156539511,
        stray=0.9135415194082125,
        home=0.14,
        home_sd=0.1,
        home_drift=0.004304599601329391,
        long=1.0,
        kinds={"team": Kind(0.15418771813645632, 0.02775196167745803, 0.7773009336718458, 0.0),
               "qb": Kind(0.18146722791542438, 0.003245649199813561, 0.8847789867147894, -0.013645998463292286)},
        factors={"record": 1.9964138416138608,
                 "unknown": 1.2337339442360036},
        measures={},
    ),
    "soccer": Settings(
        scale=1.65,
        draws=True,
        band=0.325,
        noise=0.45913387172472625,
        line=0.12294548209839036,
        cap=1.21632832514958,
        out=0.8976528631247682,
        stray=1.012189317900446,
        home=0.18,
        home_sd=0.1,
        home_drift=0.0024162756841072846,
        long=1.0,
        kinds={"team": Kind(0.49914180356215304, 0.025138541901404847, 0.9263530794807168, -0.6052759726676681)},
        factors={},
        measures={"shots": (0.12325733944274966, 0.5677978558275584),
                  "target": (0.2728048105635339, 0.7930820103869717)},
    ),
    # Each side also has its eleven starters, as "player:" parts of 1/11, and the factor
    # "worth" is the log of their mean market value, home less away.
    "soccer-lineups": Settings(
        scale=1.65,
        draws=True,
        band=0.3253935299203586,
        noise=0.4770349321302501,
        line=0.10997418920097861,
        cap=2.0316011574033808,
        out=0.8994888436700227,
        stray=1.0067440108469012,
        home=0.18,
        home_sd=0.1,
        home_drift=0.0024162756841072846,
        long=1.0,
        kinds={"team": Kind(0.2773007696876216, 0.025834302436951076, 0.893857664707242, -0.6052759726676681),
               "player": Kind(0.4103107023762643, 0.00412062240057062, 1.0, 0.0)},
        factors={"worth": 0.3248494176828139},
        measures={"shots": (0.10873944090030223, 0.5194185682738257),
                  "target": (0.2830150698557609, 0.6600213444334143)},
    ),
    # The factors come from ``statseye.baseball.Form``: the starting pitchers, the bullpens and
    # the nine batters of each side. The home prior is a plain value: the search was scored after
    # seasons of warming up, and its own .16 was too much for a start from nothing.
    "mlb": Settings(
        scale=4.4,
        draws=False,
        band=0.0,
        noise=4.051919993110301,
        line=0.155,
        cap=7.495162564322092,
        out=0.8409009396772257,
        stray=0.9491755389675495,
        home=0.09,
        home_sd=0.05,
        home_drift=0.001,
        long=1.0,
        kinds={"team": Kind(0.23261227420355157, 0.013969516233742612, 0.7753252396290218, 0.0)},
        factors={"fresh": 2.0461175711465778,
                 "lineup": 8.846155363281573,
                 "record": 4.707445022107196,
                 "relief": 2.4802088527486004,
                 "unknown": 0.42256565491963677},
        measures={},
    ),
    # The factors come from ``statseye.hockey.Form``. "shots" is shots on goal, home less away.
    "nhl": Settings(
        scale=2.5,
        draws=False,
        band=0.0,
        noise=1.085657667254176,
        line=0.155,
        cap=7.982577939614507,
        out=0.9103343424326316,
        stray=1.0100468462019467,
        home=0.1,
        home_sd=0.05,
        home_drift=0.001,
        long=1.0,
        kinds={"team": Kind(0.12225486955768435, 0.005709379947212477, 0.6920804761650526, 0.0)},
        factors={"fresh": 0.08117417375184452,
                 "skaters": 2.6421087232454554,
                 "tired": 0.47050459345709283},
        measures={"shots": (0.08902442420618072, 1.5)},
    ),
    "tennis": Settings(
        scale=1.0,
        draws=False,
        band=0.0,
        noise=0.2799367510604437,
        line=0.08168414905147604,
        cap=3,
        out=0.9844047514480682,
        stray=0.9844047514480682,
        home=0.0,
        home_sd=0.0,
        home_drift=0.0,
        long=1.1731239625045942,
        kinds={"team": Kind(0.7451757690618199, 0.004451436466628232, 1.0, -0.48633312733701306),
               "surface": Kind(0.11995621783133929, 0.005842132033714737, 1.0, 0.0),
               "pool": Kind(0.7534079956517629, 0.002, 1.0, 0.0)},
        factors={"busy": 0.043889302830984855,
                 "hurt": 0.1388800907597505,
                 "new": 0.1491875912786193,
                 "older": 0.011798824437687557,
                 "rest": 0.1056731136795788,
                 "youth": 0.04894185538353935},
    ),
}


WITHOUT_ODDS: dict[str, Settings] = {
    "nba": Settings(
        scale=13,
        draws=False,
        band=0.0,
        noise=1.0704187579859725,
        line=0.24440709489033566,
        cap=2.68339745044542,
        out=0.7762461174426489,
        stray=1.0401697973731496,
        home=0.17,
        home_sd=0.1,
        home_drift=0.0006878039467066747,
        long=1.0,
        kinds={"team": Kind(0.17819829334316584, 0.0016890389086216737, 0.35173850893922226, 0.0),
               "player": Kind(0.16581258304048904, 0.00037207742647692665, 1.0, 0.0)},
        factors={"back_to_back": 0.09157831985338367,
                 "short_rest": 0.015296965570964471,
                 "r_*": 0.11444724422153052},
        measures={},
    ),
    "nfl": Settings(
        scale=14,
        draws=True,
        band=0.005,
        noise=0.7334488212508725,
        line=0.26022830248349016,
        cap=1.6585932392241989,
        out=0.8020324981864879,
        stray=0.8572751598258219,
        home=0.14,
        home_sd=0.1,
        home_drift=0.0015593347145773518,
        long=1.0,
        kinds={"team": Kind(0.24153169587729925, 0.021510461197055287, 0.706943576043217, 0.0),
               "qb": Kind(0.24654080632966208, 0.004923785284642799, 0.9801277499544739, -0.178081317398097)},
        factors={},
        measures={},
    ),
    "nfl-passer": Settings(
        scale=14,
        draws=True,
        band=0.005,
        noise=0.5725353503624145,
        line=0.26022830248349016,
        cap=1.6715830199817325,
        out=0.7369588160077863,
        stray=0.9021088612129435,
        home=0.14,
        home_sd=0.1,
        home_drift=0.00154532761144538,
        long=1.0,
        kinds={"team": Kind(0.1421946276960512, 0.011064189403930549, 0.5920294783623754, 0.0),
               "qb": Kind(0.07231552377949312, 0.0009205346451874502, 0.9406255379975518, -0.00544386523776228)},
        factors={"record": 4.843367869173382,
                 "unknown": 0.911497549938297},
        measures={},
    ),
    "soccer": Settings(
        scale=1.65,
        draws=True,
        band=0.325,
        noise=0.6461930587944709,
        line=0.12294548209839036,
        cap=1.4257226763773234,
        out=0.9127792462280436,
        stray=1.0208839363998787,
        home=0.18,
        home_sd=0.1,
        home_drift=9.89768697020133e-05,
        long=1.0,
        kinds={"team": Kind(0.2048907126078098, 0.008998716482964141, 0.9500434596836068, -0.416274597053583)},
        factors={},
        measures={"shots": (0.14358755200639295, 1.0280964966968156),
                  "target": (0.30373242217529917, 1.7722712111472922)},
        ends=(0.2, 0.1, 0.004, 0.002),  # Draws learned as results come: held in W626.
    ),
    "soccer-lineups": Settings(
        scale=1.65,
        draws=True,
        band=0.3253935299203586,
        noise=0.814623783137614,
        line=0.10997418920097861,
        cap=5.969304264015557,
        out=0.8994888436700227,
        stray=1.0103213838278238,
        home=0.18,
        home_sd=0.1,
        home_drift=0.0002493934134129629,
        long=1.0,
        kinds={"team": Kind(0.04317207415487693, 0.004452322966194401, 0.7717213885997459, -0.10721142724300213),
               "player": Kind(0.5282762708804826, 0.01049353785677534, 0.6809139120674007, 0.0)},
        factors={"worth": 0.08895370424604654},
        measures={"shots": (0.07629511665340122, 0.8256157098964105),
                  "target": (0.500081235566012, 1.735264626505648)},
    ),
    "tennis": Settings(
        scale=1.0,
        draws=False,
        band=0.0,
        noise=1.7230217108280599,
        line=0.08168414905147604,
        cap=13.468023919382812,
        out=0.4840850478600085,
        stray=0.4840850478600085,
        home=0.0,
        home_sd=0.0,
        home_drift=0.0,
        long=1.342445476709768,
        kinds={"team": Kind(0.3080757866756794, 0.00646554720798425, 1.0, -0.16814659238043372),
               "surface": Kind(0.17727836257068869, 0.0020625612540229217, 1.0, 0.0),
               "pool": Kind(0.06621456304963505, 0.001270678187244102, 1.0, 0.0)},
        factors={"busy": 0.05408029305554918,
                 "hurt": 0.11646415216483617,
                 "new": 0.1347187808922393,
                 "older": 0.009258542422746553,
                 "rest": 0.5498073292668939,
                 "youth": 0.05268498577123139},
        measures={},
    ),
}
"""The same sports for whoever has no past prices to teach the filter. From ``frozen19.json``."""

PLAIN = dict(noise=0.47496178604261563, cap=2.1364015137925683, out=0.8154695751744346,
             stray=1.020078955491228, home_drift=0.0008449668578731454,
             kinds={"team": Kind(0.17324981425237843, 0.006822559976945605, 0.7151585684364917)})
"""One start for any sport without odds, tuned on all four together."""


def preset(sport: str, *, odds: bool = True) -> Settings:
    """The tuned settings of a sport: mlb, nba, nfl, nfl-passer, nhl, soccer, soccer-lineups or tennis.

    Say ``odds=False`` if you have no past closing lines to give to ``Skill.learn``. The usual
    settings lean on them. Baseball and hockey were tuned without, and are the same either way.
    """
    if sport not in TUNED:
        raise KeyError(f"{sport!r} was not tuned. Tuned: {', '.join(TUNED)}. For another, "
                       "use untuned(scale=...)")
    return TUNED[sport] if odds else WITHOUT_ODDS.get(sport, TUNED[sport])


def untuned(scale: float, *, draws: float = 0.0, home: bool = True, odds: bool = True,
            **more) -> Settings:
    """A start for a sport nobody has tuned, from plain facts of it.

    ``scale`` is the usual spread of a margin in its own points, and ``draws`` the share of
    contests that end level. Everything else is the middle of the tuned sports. Say
    ``odds=False`` if you have no past closing lines to teach it: that start is far better then.
    """
    if not 0 <= draws < 1:
        raise ValueError("draws is a share of all contests")
    start = {} if odds else PLAIN
    base = Settings(scale=scale, **start)
    band = 0.0
    if draws:
        lo, hi = 0.0, 5.0
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if erf(mid / base.out / sqrt(2)) < draws else (lo, mid)
        band = lo
    edge = {} if home else {"home": 0.0, "home_sd": 0.0, "home_drift": 0.0}
    return Settings(**(start | {"scale": scale, "draws": bool(draws), "band": band} | edge | more))
