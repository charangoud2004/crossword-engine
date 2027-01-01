# Crossword engine that learns

One agent makes a 9x9 crossword from a day's news. A second agent plays it as three personas.
The creator then adjusts its own strategy from how they played, aiming for each persona to solve 5 or 6 of the 8 words.

## Run it

Needs Python 3.10 or newer. There is nothing to install.

1. Copy `.env.example` to `.env` and add a [Groq](https://console.groq.com/keys) key and a
   [Guardian](https://open-platform.theguardian.com/access/) key. Both have free plans.
2. Train for 5 rounds: `python run.py train`
3. Make the 3 final puzzles: `python run.py final 2026-12-30 2026-12-31 2027-01-01`
4. Check them: `python check_puzzle.py output/final-1.json output/final-2.json output/final-3.json`

Groq's free plan has daily limits. If a run stops for that reason, run the same command later and it carries on.
Replies are saved in `data/llm_cache`, so repeating a command gives the same result; delete that folder for a fresh run.

Tests (no keys needed): `python -m unittest tests`

## How it works

| File | Job |
|---|---|
| `news.py` | Gets and saves a day's Guardian articles |
| `creator.py` | Asks the model for clued answers, checks them in code, and improves the strategy |
| `grid.py` | Fits 8 words into the grid by search, with no AI |
| `player.py` | Plays as the three personas, which never receive the answers |
| `run.py` | Runs training and the final comparison |
| `llm.py` | Calls Groq and saves replies |

The strategy is the only thing that changes between rounds: how many answers come from headlines or from inside
articles on each topic, how hard the clues are, and up to five short lessons. Each round may move at most 2 words in
the mix and change each clue level by 1. Every version is saved in `strategy/`.

## Status

First working version. All 5 training rounds ran from one command, but the creator did not improve: the personas were
0, 3, 0, 2 and then 5 words off target in total. It over-corrected and rewrote its lessons every round. The learning
step is being reworked, and the final puzzles have not been made yet.

## Results

- `output/improvement_log.md`: one entry per training round, written by the code
- `output/final-1.json` to `final-3.json`: the final puzzles
- `output/comparison.md`: the trained and untrained creators on the same 3 days

## Known limits

- "Full article" means the opening 1,300 characters or so, to fit Groq's free limits. The creator sees the same text.
- The player is told at once whether a guess is right, and right answers reveal crossing letters.
- The player is a language model, so it may know things its persona has not read.
