![Tellwatch](docs/cover.svg)

<p><b>Find online poker players whose decisions track cards they should not be able to see.</b><br>A player who sees hidden cards (through a compromised client, a leaked feed, an insider account or a partner at the table) folds more often when secretly beaten and pushes harder when secretly ahead. Tellwatch measures exactly that, decision by decision, from ordinary hand histories that include every player's hole cards, as operators keep them.</p>

![Tellwatch on another team's simulated set: 5 of 6 planted cheaters flagged, none of 114 honest players](docs/hero.webp)

*On a public simulated set built by another team's tool, tellwatch flags 5 of the 6 planted cheaters and none of the 114 honest players. Details under [Results](#results).*

## Quick start

Requires Python 3.11+ and a C compiler (the hand evaluator is a small C extension).

```sh
git clone https://github.com/kozimateo/tellwatch
cd tellwatch
python -m venv .venv && . .venv/bin/activate
pip install .
tellwatch analyse data/demo --out report/
```

Expected output, in about 20 seconds on two CPU cores:

```text
4 flagged, 1 watched, 40 players
  flag   player000             z=  26.0  choices track hidden cards: z = 26.0 against this population
  flag   player001             z=  11.1  choices track hidden cards: z = 11.1 against this population
  flag   player003             z=   9.4  choices track hidden cards: z = 9.4 against this population; signal rises from decision 2212 of 3293 on: z = 15.0, q = 0.0000
  flag   player002             z=   0.2  choices track player037's cards far more than other opponents': z = 7.3, q = 2.1e-10
  watch  player037             z=   2.9  above the watch line: z = 2.9
```

`report/` then holds `report.md` for people, `report.json` for programs and `players.csv`
for spreadsheets. `data/demo` is simulated; its answer key is `data/demo/answer_key.json`.

## What it does

For every voluntary action tellwatch computes two numbers:

- **visible equity**: the hand's share of the pot against random hands, which is what
  anyone in the seat can know;
- **true equity**: its share against the opponents' actual cards.

A population model says how much of the true equity the visible situation predicts (board,
street, pot odds, bet size, betting so far). What it cannot predict is the hidden part.
Each player's own style is then modelled from visible information only, and a score test
asks one question: **do this player's choices also follow the hidden part?** An honest
player's cannot, however good or lucky they are.

Three kinds of choice are tested: fold or continue when facing a bet, call or raise when
continuing, and check or bet when not facing one. On top of the main score:

- **one-victim test**: is the signal against one opponent far above the signal against
  everyone else? That is the pattern of seeing one player's cards (a colluding partner, a
  hacked account).
- **changepoint test**: does the signal start part-way through the record? That catches an
  account that turns dishonest after building a clean history.

### Why it holds up

- **It measures information, not winning.** A losing cheater and a winning regular are
  judged on the same scale. Strong honest players are not flagged for being strong.
- **It calibrates itself.** Real players read opponents better than any model of the
  visible situation, so honest players show a small positive signal per unit of
  information. tellwatch estimates that baseline from the population and judges each
  player against it, by rate rather than raw z, so a busy honest regular does not drift up
  the list just by playing more.
- **The estimates are careful where it matters.** Noise in the visible equity would make
  honest players look informed (their real reaction to the true visible equity leaks into
  the residual). Visible equity therefore uses 1,500 draws, exact enumeration on the
  river, and a precomputed table before the flop.
- **Multiple testing is controlled.** One-victim and changepoint results are adjusted with
  Benjamini-Hochberg across all pairs and players.

## Usage

```text
tellwatch analyse PATH... [--out DIR] [--json] [--flag-z 4] [--watch-z 2.5]
                          [--min-decisions 150] [--samples 400] [--seed 1] [--fail-on-flag]
tellwatch simulate OUT [--days 20] [--hands-per-day 1000] [--players 40] [--seed 7]
tellwatch score REPORT.json ANSWER_KEY.json
```

- `analyse` reads files or folders. Exit code 0 on success, 1 with `--fail-on-flag` if
  anyone is flagged, 2 on bad input. Progress goes to stderr (`-q` silences it), results
  to stdout.
- `simulate` writes PHH hands with planted cheaters and an answer key.
- `score` compares a report with an answer key, either tellwatch's own or a list of
  `{"player": ..., "plant_id": ...}` plants.

### Input formats

| Format | Files | Notes |
| --- | --- | --- |
| [PHH](https://phh.readthedocs.io) | `.phh`, `.phhs` | No-limit hold'em (`variant = 'NT'`). Hands without a date are ordered by file order. |
| PokerStars-style text | `.txt`, `.log` | The layout many sites and tools export. Player names may contain `: `. |

A decision is used only when the acting player's and every live opponent's hole cards are
known. Public hand histories usually hide folded cards, so tellwatch is meant for data an
operator holds, or for research data sets that show all cards.

### Reading the results

- **z** is calibrated: about 0 for a typical player, roughly standard normal across honest
  players. `flag` is at 4 or more, or a significant one-victim or changepoint result.
  `watch` is from 2.5.
- **too-few-decisions**: fewer than 150 scored decisions. The score is shown but not judged.

A flag is a lead for a human reviewer, not proof. Innocent explanations include an
unusually good reader of opponents, a small or unusual sample, people who share a
computer or account, and errors in the hand histories. One more to know: honest players
who often face a cheater can score slightly high, because the cheater's bets give away
more than usual. In the demo, the victim `player037` is on the watch list for this reason.

## Results

All numbers below come from the files in [`results/`](results), produced by the commands
under [Reproduce](#reproduce).

### Against another team's simulator

[A5 Labs' superuser detector](https://github.com/quintace-external/superuser_detection_poker)
(MIT licence) ships a simulator that plants cheaters in a population of bots. Its
`sim_selective` set, extended with one 10% cheater for this test, has 120 players and
99,436 hands. tellwatch never saw this simulator while being designed, so this is the
fairest test here.

| Planted cheater | Result | tellwatch z | Caught by |
| --- | --- | ---: | --- |
| Sees all cards, every decision (+136 bb/100) | flag | 25.9 | main score |
| Sees all cards, 50% of decisions (+101 bb/100) | flag | 10.8 | main score |
| Sees one victim (+83 bb/100) | flag | 10.0 | main score and one-victim test |
| Sees all cards, 25% of decisions (+37 bb/100) | flag | 7.7 | main score |
| Starts cheating on day 30 of 40 (+81 bb/100) | flag | 7.6 | main score and changepoint (found from 28 January; planted 31 January) |
| Sees all cards, 10% of decisions (-16 bb/100) | not flagged | 1.9 | ranked 6th of 120, above every honest player |

**Honest players flagged: 0 of 114** (highest honest z: 1.7).

The same data through A5's own pipeline, from a separate run: its main screen flagged the
first, second and fourth; the victim and late starter needed its pair and changepoint
tests; the 10% cheater was also missed; and its simple per-hand escalation rule flagged 2
honest strong players. tellwatch has no such rule to trip over. The scores are on
different scales, so compare outcomes, not numbers.

### On real hands: Pluribus

[`data/pluribus`](data/pluribus) holds the 10,000 public hands of the 2019 Pluribus
experiment, six-handed, with every player's cards. Nobody at that table cheated; one
player is a superhuman AI. A detector that confused skill with hidden information would
flag it.

| Player | Decisions | Result (bb/100) | z | Status |
| --- | ---: | ---: | ---: | --- |
| Pluribus | 18,677 | -7.1 | 0.59 | clear |
| MrBlue (most decisions of the professionals) | 18,848 | +16.5 | 0.92 | clear |
| Highest of all 14 players | | | 0.92 | clear |

All 14 players are clear; full table in
[`results/pluribus/report.md`](results/pluribus/report.md). The raw results over 10,000
hands are dominated by luck; the published Pluribus win rate used variance reduction.
These hands have no clock, so the changepoint test runs on hand order only.

### On its own simulator

The demo set (`data/demo`, 10,000 hands, 40 players) catches all 4 planted cheaters with
no honest player flagged. Its bots decide from exactly the visible equity tellwatch
models, so this is the easy case and serves as a working example rather than as evidence.

## Limits

- **It cannot catch real-time assistance (RTA).** A player getting live advice from a
  solver uses no hidden cards; to this test they look like Pluribus. Catching RTA needs
  other evidence: agreement with solver output, timing, device and session signals.
- **Low-rate cheating needs volume.** A cheater who uses hidden cards on 10% of decisions
  stayed under the flag line after about 2,600 decisions, though above every honest player.
- **Hole cards for everyone are required.** Without them a decision cannot be scored.
- **No-limit hold'em, cash-game style only.** Tournaments, other games and side pots in the
  simulator are not handled.
- **Evidence so far is two simulators and one real data set.** Thresholds are defaults,
  not tuned to any operator's population.

## Reproduce

```sh
pip install -e ".[dev]"
pytest                                   # 22 tests, under a minute
tellwatch simulate data/demo --days 10
tellwatch analyse data/demo --out results/demo
tellwatch score results/demo/report.json data/demo/answer_key.json
tellwatch analyse data/pluribus --out results/pluribus
```

For the A5 comparison: clone their repository at commit `fb91e18`, add the plant
`SU_FULL_010` (full table, u = 0.10) to the `sim_selective` dataset in `config/sim.toml`,
run their simulator, then `tellwatch analyse <their warehouse>/sim_selective/hands` and
`tellwatch score` with their `ground_truth.json`. Their generated hands are not
redistributed here.

Timings on a two-core cloud machine: 10,000 Pluribus hands in 20 s; 99,436 simulated
hands (759,666 decisions) in 1 min 47 s.

## Project layout

```text
src/tellwatch/
  _equity.c       7-card evaluator and batch equity (C extension)
  formats/        PHH and PokerStars-style readers
  decisions.py    hands to decisions, with visible and true equity
  stats.py        population model, style models, score test, changepoint
  analysis.py     verdicts, calibration, one-victim test
  report.py       Markdown, JSON and CSV output
  simulate.py     bots with planted cheaters
  cli.py
tests/            evaluator checked against phevaluator on 20,000 hands; readers; detection
data/             demo set and Pluribus hands
results/          reports behind the numbers above
```

## Credits and licences

tellwatch is MIT-licensed. The Pluribus hands are by Noam Brown and Tuomas Sandholm (2019),
in the PHH format by the University of Toronto Computer Poker Research Group, MIT-licensed
([`data/pluribus/LICENSE`](data/pluribus/LICENSE)). A5 Labs' detector and simulator were
used only for comparison; no code from them is included. Tests use
[phevaluator](https://github.com/HenryRLee/PokerHandEvaluator) (Apache 2.0) as an
independent reference.
