# tellwatch report

0 of 14 players flagged, 0 on the watch list. 10,000 hands read, 10,000 with every live player's cards, 112,306 decisions scored.

A flag is a lead for a human reviewer, not proof of cheating. Innocent explanations include an unusually good reader of opponents, a small or unusual sample, players who share a computer or account, and errors in the hand histories (wrong cards, missing folds). Review the hands before acting.

The input has no clock, so "later" below means later in file order.

## All players

z is calibrated against this population: about 0 for a typical player, 4 or more is flagged.

| Player | Status | Hands | Decisions | Result (bb/100) | z | Fold-or-continue z | Bet-or-check z |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| MrBlue | clear | 9,121 | 18,848 | +16.4 | 0.92 | 6.89 | 3.85 |
| Hattori | clear | 1,365 | 2,574 | +3.4 | 0.79 | 1.65 | 2.54 |
| Pluribus | clear | 10,000 | 18,677 | -7.1 | 0.59 | 7.25 | 3.54 |
| ORen | clear | 771 | 1,403 | +2.6 | 0.14 | 2.58 | 0.81 |
| Bill | clear | 6,713 | 12,863 | -3.4 | 0.00 | 3.42 | 3.31 |
| Joe | clear | 1,535 | 2,661 | -18.4 | -0.24 | 1.50 | 1.28 |
| MrOrange | clear | 7,512 | 12,842 | -12.1 | -0.29 | 5.50 | 0.76 |
| MrPink | clear | 6,055 | 11,234 | -2.7 | -0.46 | 5.21 | 1.11 |
| MrBrown | clear | 1,378 | 2,544 | +15.0 | -0.87 | 1.89 | 0.07 |
| MrBlonde | clear | 2,560 | 4,290 | -10.2 | -0.89 | 1.81 | 0.85 |
| Gogo | clear | 488 | 1,038 | -57.2 | -1.16 | 1.35 | -0.50 |
| Budd | clear | 2,509 | 4,447 | +28.7 | -1.67 | 1.32 | 0.28 |
| MrWhite | clear | 4,483 | 8,322 | -7.4 | -1.82 | 2.10 | 1.09 |
| Eddie | clear | 5,510 | 10,563 | +12.2 | -2.19 | 1.89 | 1.71 |

## Method

For every decision tellwatch compares the hand's equity against random hands (what the player could know) with its equity against the opponents' real cards (what was true). A model of the whole population says how much of the truth the visible situation predicts; the rest is hidden. Each player's style is modelled from visible information alone, and a score test asks whether their choices also follow the hidden part. Scores are then calibrated against the population's own baseline (0.63905 per unit of information, spread 1).
