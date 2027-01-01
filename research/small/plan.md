# Plan: a better start for small leagues

Written on 1 January 2027, after the work on the `develop` half and before any forecast was scored
on the `test` half.

**Why.** Anybody can now type in a league. It starts with two results, where Quick, the default, is
at its weakest. Until a league has its first draw Quick calls draws all but impossible. On the
develop half its log loss with 2 to 19 earlier results was 1.44, beside 1.05 for Blend.

- **Leagues.** What [`data.py`](data.py) keeps of OpenLigaDB: district, youth, veterans', women's
  and regional leagues, cups and tournaments. Leagues that an earlier study used are left out by
  name, and so are copies. A hash of its number puts a league in either half.
- **Model.** [`statseye.starter`](../../src/statseye/starter.py), as committed with this plan. Who wins
  is the average of Blend without a sport and a small regression. Draws are Blend's. It counts alone
  up to 60 earlier results and fades into Quick by 100.
- **Chosen on** the develop half and on season starts of the NFL, NHL and two German soccer leagues.
  About 20 settings were tried. Values are round.
- **Scored.** Every game with 2 to 99 earlier results including a win, each league from nothing.
- **Primary measure.** Mean half Brier of Starter less Quick over all these games, with a 95% interval
  from drawing whole leagues again 10,000 times.
- **Rule.** Starter becomes the default under 100 results if that whole interval is below zero and mean
  log loss is lower too. Otherwise the app stays as it is. The comparison with Blend is reported and
  decides nothing.
- **Once.** The test half is scored once. Whatever comes out is written down here.

**Blend stays [frozen](../freeze/README.md).** Nothing in it changes, and neither does Quick as the rounds
there record it. What changes is which of them the app shows in a league with few results.
