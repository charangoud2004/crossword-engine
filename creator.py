"""The creator: writes a puzzle from a day's news, and improves its own strategy.

A strategy is the only thing that changes between rounds:
  mix            how many of the 8 answers appear in a headline, and how many appear only
                 inside a sports / entertainment / current affairs article
  headline_level how hard the clues are for headline answers, 1 (easy) to 5 (hard)
  article_level  the same for answers found only inside an article
  lessons        up to 5 short notes the creator writes to itself
"""
import json
import re
import unicodedata

import grid
from llm import CREATOR_MODEL, INT, STR, arr, ask, obj
from news import SECTIONS, reading

TOPICS = list(SECTIONS)
START = {  # a neutral starting point: an even mix and medium clues
    "mix": {"headline": 2, "sports": 2, "entertainment": 2, "current_affairs": 2},
    "headline_level": 3,
    "article_level": 3,
    "lessons": [],
}
LEVELS = {
    1: "very easy: a plain description using the same key facts and names as the report",
    2: "easy: a plain description with one clear identifying fact from the report",
    3: "medium: reword the report, but keep one clear identifying fact",
    4: "hard: indirect wording; the solver must connect two ideas",
    5: "very hard: brief, sly wording that gives little away but is still fair",
}
FILLER = set("""ABOUT ABOVE AFTER AGAIN AGAINST ALMOST ALONG ALSO AMID AMONG AROUND BECAUSE BEEN BEFORE BEHIND BEING
BELOW BETWEEN BOTH COULD DOES DOING DOWN DURING EACH EVEN EVER EVERY FIRST FROM HAVE HAVING HERE INTO JUST LAST LATEST
LESS LIKE MANY MIGHT MORE MOST MUCH MUST NEAR NEVER ONLY OTHER OVER SAID SAME SAYS SHOULD SINCE SOME STILL SUCH THAN
THAT THEIR THEM THEN THERE THESE THEY THIS THOSE THROUGH UNDER UNTIL UPON VERY WERE WHAT WHEN WHERE WHICH WHILE WILL
WITH WITHIN WITHOUT WOULD YOUR""".split())
MAX_MOVED = 2  # words the mix may shift per round, so one odd round cannot swing everything


def tokens(text):
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return set(re.findall(r"[A-Z]+", plain.upper()))


def gives_away(answer, clue):
    """True if the clue contains the answer or an obvious relative of it (ELECTION / elected)."""
    if answer in re.sub(r"[^A-Z]", "", clue.upper()):
        return True
    stem = answer[:max(4, len(answer) - 3)]
    return any(t.startswith(stem) or (len(t) >= 4 and answer.startswith(t)) for t in tokens(clue))


WRITER = """You write clues for a daily news crossword that people play for fun.
From the numbered news reports, suggest 14 answers with clues: 7 whose answer is a word in a report's HEADLINE,
and 7 whose answer is a word in a report's TEXT but not in any headline.

Answers:
- one word of 4 to 8 letters, A-Z only, spelled exactly as in the report
- interesting nouns or surnames that matter to the story; no filler words, no adverbs, no dull verbs
- a word that stands alone, never one piece of a longer title or name (surnames are fine)
- all different, spread across the reports
Clues:
- at most 14 words, and about what the report says, so a reader of that report can get it
- must make sense alone: never mention an article, report, feature, headline or "first word of"
- never use the answer or a word related to it
- have one clear answer, match its form (singular/plural), and be tasteful about deaths and disasters
- difficulty for HEADLINE answers is {headline}
- difficulty for TEXT answers is {article}
{lessons}"""


def worth_solving(answer):
    return grid.usable(answer) and len(answer) >= 4 and answer not in FILLER


def suggest(articles, topic, strategy):
    """Ask for clued answers from one topic's reports, and keep only those that check out."""
    mine = [a for a in articles if a["topic"] == topic]
    reports = "\n\n".join(f"[{i}] HEADLINE: {a['title']}\nTEXT: {reading(a)}" for i, a in enumerate(mine))
    lessons = "".join(f"- {n}\n" for n in strategy["lessons"])
    system = WRITER.format(
        headline=LEVELS[strategy["headline_level"]],
        article=LEVELS[strategy["article_level"]],
        lessons=f"Lessons from earlier puzzles:\n{lessons}" if lessons else "",
    )
    schema = obj(items=arr(obj(report=INT, answer=STR, clue=STR)))
    reply = ask(CREATOR_MODEL, system, reports, schema, max_tokens=3500, temperature=0.4)
    all_headlines = set().union(*(tokens(a["title"]) for a in articles))
    kept = []
    for item in reply["items"]:
        answer = item["answer"].strip().upper()
        if not (0 <= item["report"] < len(mine)) or not worth_solving(answer) or gives_away(answer, item["clue"]):
            continue
        article = mine[item["report"]]
        in_title = answer in tokens(article["title"])
        if not in_title and (answer in all_headlines or answer not in tokens(reading(article))):
            continue  # not really from this report, or exposed by another story's headline
        kept.append({
            "answer": answer, "clue": item["clue"].strip(), "topic": topic,
            "group": "headline" if in_title else topic,
            "source": {k: article[k] for k in ("title", "url", "published_date")},
        })
    return kept


def create(articles, strategy, puzzle_id, day):
    """Return the puzzle (plays still empty), plus where each answer came from."""
    candidates = [c for topic in TOPICS for c in suggest(articles, topic, strategy)]
    built = grid.build(candidates, strategy["mix"])
    if not built:
        raise SystemExit(f"No grid found for {day} from {len(candidates)} candidate words.")
    keys = ("id", "direction", "row", "col", "answer", "clue", "topic", "source")
    puzzle = {
        "puzzle_id": puzzle_id, "news_date": day, "grid": built["grid"],
        "words": [{k: w[k] for k in keys} for w in built["words"]], "plays": [],
    }
    return puzzle, {w["id"]: w["group"] for w in built["words"]}


LEARNER = """You are the creator of a news crossword, improving your own strategy after each puzzle.
Three personas play every puzzle. The target is that EACH persona solves 5 or 6 of the 8 words.
Fewer than 5 is too hard for that persona; more than 6 is too easy.

Strategy settings:
- mix: how many answers appear in a headline ("headline") and how many appear only inside an article, by topic.
  Whole numbers from 0 to 6 that add up to exactly 8. You may move at most 2 words between categories.
- headline_level and article_level: clue difficulty from 1 (easy) to 5 (hard). Each may change by at most 1.
- lessons: at most 5 short, general notes on clue writing for next time. They must not mention specific stories.

Work from the evidence on which kinds of word each persona solved or missed, across ALL rounds, not just the last.
Estimate how many words each persona would solve under your new mix before you choose it.
If all three personas were on target, change little or nothing. Prefer few, well-supported changes."""


def moved(old, new):
    return sum(abs(new[k] - old[k]) for k in old) // 2


def limit(old, proposal):
    """Apply the proposed change within fixed limits. Raises ValueError if the mix is not allowed."""
    mix = proposal["mix"]
    if sum(mix.values()) != grid.WORDS or any(not 0 <= n <= 6 for n in mix.values()):
        raise ValueError(f"mix must be whole numbers from 0 to 6 adding up to 8, but it was {mix}")
    if moved(old["mix"], mix) > MAX_MOVED:
        raise ValueError(f"mix moved {moved(old['mix'], mix)} words; the most allowed is {MAX_MOVED}")
    new = {"mix": dict(mix)}
    for key in ("headline_level", "article_level"):
        new[key] = max(1, min(5, max(old[key] - 1, min(old[key] + 1, proposal[key]))))
    new["lessons"] = [n.strip()[:160] for n in proposal["lessons"] if n.strip()][:5]
    return new


def improve(strategy, history):
    """Work out the next strategy from how the personas played. Returns (strategy, reason)."""
    schema = obj(
        analysis=STR, mix=obj(**{g: INT for g in START["mix"]}),
        headline_level=INT, article_level=INT, lessons=arr(STR), reason=STR,
    )
    user = f"Rounds so far:\n{json.dumps(history, indent=1)}\n\nCurrent strategy:\n{json.dumps(strategy)}"
    problem = ""
    for _ in range(3):
        reply = ask(CREATOR_MODEL, LEARNER, user + problem, schema, effort="medium", max_tokens=3500)
        try:
            return limit(strategy, reply), reply["reason"]
        except ValueError as err:
            problem = f"\n\nYour last proposal was rejected: {err}. Try again."
    return strategy, "No allowed change was proposed, so the strategy stayed the same."
