"""python run.py train                 5 rounds of create, play, improve
python run.py final DAY DAY DAY      3 unseen days with the trained creator, compared with the untrained one

If Groq's daily limit stops a run, use the same command again later: finished calls are saved.
"""
import json
import sys

from check_puzzle import check
from creator import START, create, improve
from news import HERE, fetch
from player import PERSONAS, play

TRAIN_DAYS = ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-28", "2026-12-29"]
OUTPUT, STRATEGIES = HERE / "output", HERE / "strategy"
TRAINED = STRATEGIES / f"after_round_{len(TRAIN_DAYS)}.json"


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def off_target(scores):
    """Words away from the 5-6 target, added up over the three personas. 0 is perfect."""
    return sum(max(0, 5 - n, n - 6) for n in scores.values())


def make_and_play(day, strategy, puzzle_id, path):
    articles = fetch(day)
    print(f"{puzzle_id} ({day}): creating", flush=True)
    puzzle, groups = create(articles, strategy, puzzle_id, day)
    puzzle["plays"] = [play(puzzle, articles, persona) for persona in PERSONAS]
    errors = check(puzzle)
    if errors:
        raise SystemExit(f"{puzzle_id} failed check_puzzle.py: {errors}")
    save(path, puzzle)
    scores = {p["persona"]: p["words_solved"] for p in puzzle["plays"]}
    print(f"  solved: {scores}  off target by {off_target(scores)}", flush=True)
    return puzzle, groups, scores


def evidence(number, strategy, puzzle, groups, scores):
    """What the creator gets to learn from: its settings and how each persona played."""
    solved_by = {w["id"]: [] for w in puzzle["words"]}
    wrong = {w["id"]: [] for w in puzzle["words"]}
    answers = {w["id"]: w["answer"] for w in puzzle["words"]}
    for p in puzzle["plays"]:
        for a in p["attempts"]:
            if a["guess"] == answers[a["word"]]:
                solved_by[a["word"]].append(p["persona"])
            elif a["guess"]:
                wrong[a["word"]].append(a["guess"])
    return {
        "round": number,
        "settings": {k: strategy[k] for k in ("mix", "headline_level", "article_level")},
        "words_solved": scores,
        "gave_up": [p["persona"] for p in puzzle["plays"] if p["gave_up"]],
        "words": [
            {"found_in": "headline" if groups[w["id"]] == "headline" else f"{w['topic']} article only",
             "answer": w["answer"], "clue": w["clue"], "solved_by": solved_by[w["id"]], "wrong_guesses": wrong[w["id"]]}
            for w in puzzle["words"]
        ],
    }


def describe(old, new):
    lines = [f"{g} words {old['mix'][g]} -> {new['mix'][g]}" for g in old["mix"] if old["mix"][g] != new["mix"][g]]
    lines += [f"{k.replace('_', ' ')} {old[k]} -> {new[k]}" for k in ("headline_level", "article_level") if old[k] != new[k]]
    lines += [f"new lesson: {n}" for n in new["lessons"] if n not in old["lessons"]]
    lines += [f"dropped lesson: {n}" for n in old["lessons"] if n not in new["lessons"]]
    return lines or ["nothing"]


def train():
    strategy, history = START, []
    log = "# Improvement log\n\nWritten by run.py. The target is 5 or 6 words solved by each persona.\n"
    save(STRATEGIES / "start.json", START)
    for number, day in enumerate(TRAIN_DAYS, 1):
        name = f"train-{number}"
        puzzle, groups, scores = make_and_play(day, strategy, name, OUTPUT / "training" / f"{name}.json")
        history.append(evidence(number, strategy, puzzle, groups, scores))
        new, reason = improve(strategy, history)
        changes = describe(strategy, new)
        log += f"\n## Round {number}: news from {day}\n\n| Persona | Words solved |\n|---|---|\n"
        log += "".join(f"| {p} | {n} of 8 |\n" for p, n in scores.items())
        log += f"\nOff target by {off_target(scores)} words in total.\n\nMix used: {strategy['mix']}; "
        log += f"clue levels: headline {strategy['headline_level']}, article {strategy['article_level']}\n\n"
        log += "What the creator changed:\n" + "".join(f"- {c}\n" for c in changes) + f"\nWhy: {reason}\n"
        save(OUTPUT / "improvement_log.md", log)
        save(STRATEGIES / f"after_round_{number}.json", new)
        print("  changed: " + "; ".join(changes), flush=True)
        strategy = new


def final(days):
    if len(set(days)) != 3 or set(days) & set(TRAIN_DAYS):
        raise SystemExit("Give 3 different days that were not used in training.")
    if not TRAINED.exists():
        raise SystemExit("Run `python run.py train` first.")
    trained = json.loads(TRAINED.read_text(encoding="utf-8"))
    rows, totals = "", {"trained": 0, "untrained": 0}
    for number, day in enumerate(days, 1):
        for label, strategy, path in (
            ("trained", trained, OUTPUT / f"final-{number}.json"),
            ("untrained", START, OUTPUT / "untrained" / f"untrained-{number}.json"),
        ):
            _, _, scores = make_and_play(day, strategy, path.stem, path)
            totals[label] += off_target(scores)
            rows += f"| {day} | {label} | {' | '.join(str(n) for n in scores.values())} | {off_target(scores)} |\n"
    save(OUTPUT / "comparison.md",
         "# Trained and untrained creator on the same unseen days\n\nNo learning happens here. "
         "\"Off target\" adds up how many words each persona is away from 5-6.\n\n"
         f"| Day | Creator | {' | '.join(PERSONAS)} | Off target |\n|---|---|---|---|---|---|\n{rows}\n"
         f"Total off target: trained {totals['trained']}, untrained {totals['untrained']}.\n")
    print(f"Total off target: {totals}")


if __name__ == "__main__":
    if sys.argv[1:] == ["train"]:
        train()
    elif len(sys.argv) == 5 and sys.argv[1] == "final":
        final(sys.argv[2:])
    else:
        raise SystemExit(__doc__)
