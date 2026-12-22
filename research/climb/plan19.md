# W614 · Settings for whoever has no odds

December 22, 2026. Written after tuning and before these settings were scored on any held-out game.

## The gap

The NBA, NFL, soccer and tennis settings were chosen with past closing prices to learn from. So were the numbers `untuned` starts any other sport with. A foundation for any sport is often used where there are no odds, and nobody had counted what the settings are worth there. On development games, taking the past prices away costs .012 (NBA), .013 (NFL), .021 (soccer) and .042 (tennis) in the mean of the two judges.

Some of that is information gone. Some is settings that no longer fit: they trust each result too much, as they were made to lean on a price.

## What tuning showed

No price is told to the filter, of any game. Closing prices only judge, on development games. Mean of the loss on what came and on the closing chance:

| | Shipped settings, no odds | Tuned for no odds |
|---|---:|---:|
| NBA | .60165 | .59583 |
| NFL | .66635 | .65942 |
| NFL with the passer's record | .66148 | .65537 |
| Soccer | 1.00041 | .98508 |
| Soccer with line-ups | 1.00485 | .98251 |
| Tennis | .65153 | .62578 |

For a sport nobody tuned, one set of plain numbers was tuned on all four together, with sides only. To see if that carries over, it was tuned on three and counted on the fourth: NBA .6112 to .6089, NFL .6729 to .6676, soccer 1.0118 to .9993, tennis .6481 to .6399. Better in each. Averaging the four tuned sets was tried first and was mixed.

## The test, once

Eight questions. In each, the new settings less the ones that ship, both without any odds, by the loss on what came. Each holds only if its interval over whole weeks is wholly below zero at 1 − .05/8 = 99.375%.

1. NBA 2018 to 2021 and 2027.
2. NFL 2001 to 2014 and 2026, regular seasons.
3. The same with the passer's record.
4. Soccer, eight leagues not tuned on, 2021-22 on.
5. The same with line-ups.
6. WTA tennis from July 2025.
7. **`untuned`, ice hockey**, seasons ending 2011 to 2027, sides only.
8. **`untuned`, baseball**, 1961 to 1994, sides only.

Neither hockey nor baseball had a part in the shared numbers.

A preset that holds ships as `preset(name, odds=False)`, and the last two together as `untuned(scale, odds=False)`: both have to hold for that one. `odds=True` stays the default and keeps today's numbers, so nothing changes for anyone who does not ask.

## What to hold against it

- Every one of these games was scored before, with other settings. None is unseen. None was used to choose anything here.
- Closing prices still choose the settings. Someone without odds gets settings that odds helped to find.
- The spread of a margin (`stray`) is not judged by who won. It is fitted on the development margins, and is not part of the test.
