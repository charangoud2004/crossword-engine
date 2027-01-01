"""The player: three personas who solve a puzzle from what they have read that day.

The Game holds the answers. The player only ever gets clues, word lengths and the letters
of words it has already solved. It keeps nothing from one puzzle to the next.
"""
from llm import PLAYER_MODEL, STR, arr, ask, obj
from news import reading

PERSONAS = {  # name: (topic read in full, misses in a row before giving up)
    "sports_fan": ("sports", 3),
    "entertainment_fan": ("entertainment", 4),
    "current_affairs_fan": ("current_affairs", 6),
}

PROMPT = """You are {who}, solving today's news crossword. This morning you read some articles in full and only the
headlines of the rest. That reading is everything you know about today's news.

For every clue, give your answer, or an empty string if you don't know.
- Use your reading and ordinary vocabulary. Do not pretend to know news you have not read.
- An answer is one word with exactly the stated number of letters, and must fit any letters shown in the pattern.
- List the clues in the order you would fill them in: the ones you are surest of first, unknown ones last."""


class Game:
    def __init__(self, puzzle, miss_limit):
        self._words = {w["id"]: w for w in puzzle["words"]}
        self._letters = {}  # cells revealed by solved words
        self._limit = miss_limit
        self._streak = 0
        self.attempts = []
        self.solved = set()

    @staticmethod
    def _cells(word):
        down = word["direction"] == "down"
        return [(word["row"] + i * down, word["col"] + i * (not down)) for i in range(len(word["answer"]))]

    def view(self):
        """What the player may see: unsolved clues only, never answers."""
        return [
            {
                "id": w["id"], "clue": w["clue"], "length": len(w["answer"]),
                "tried": [a["guess"] for a in self.attempts if a["word"] == w["id"] and a["guess"]],
                "pattern": "".join(self._letters.get(cell, "_") for cell in self._cells(w)),
            }
            for w in self._words.values() if w["id"] not in self.solved
        ]

    @property
    def gave_up(self):
        return self._streak >= self._limit

    def submit(self, word_id, guess):
        word = self._words[word_id]
        self.attempts.append({"word": word_id, "guess": guess})
        if guess == word["answer"]:
            self.solved.add(word_id)
            self._letters.update(zip(self._cells(word), guess))
            self._streak = 0
        else:
            self._streak += 1


def what_they_read(articles, topic):
    full = "\n\n".join(f"{a['title']}\n{reading(a)}" for a in articles if a["topic"] == topic)
    headlines = "\n".join(f"- {a['title']}" for a in articles if a["topic"] != topic)
    return f"ARTICLES YOU READ IN FULL:\n{full}\n\nHEADLINES YOU SAW:\n{headlines}"


def think(persona, news_read, clues):
    """One look at the remaining clues. Returns [(id, guess)], surest first, every clue once."""
    lines = "\n".join(
        f"{c['id']}: {c['clue']} ({c['length']} letters, pattern {c['pattern']})"
        + (f" - not {', '.join(c['tried'])}" if c["tried"] else "") for c in clues
    )
    reply = ask(
        PLAYER_MODEL, PROMPT.format(who=f"a {persona.replace('_', ' ')}"), f"{news_read}\n\nCLUES:\n{lines}",
        obj(answers=arr(obj(id=STR, guess=STR))), max_tokens=2500,
    )
    shown, guesses = {c["id"]: c for c in clues}, {}
    for item in reply["answers"]:
        clue = shown.get(item["id"])
        if clue and item["id"] not in guesses:
            guess = "".join(ch for ch in item["guess"].upper() if "A" <= ch <= "Z")
            fits = len(guess) == clue["length"] and all(p in ("_", g) for p, g in zip(clue["pattern"], guess))
            fits = fits and guess not in clue["tried"]
            guesses[item["id"]] = guess if fits else ""
    return list(guesses.items()) + [(i, "") for i in shown if i not in guesses]


def play(puzzle, articles, persona):
    """First pass: fill in what they think they know. Second pass: use the crossing letters,
    and count any clue they still cannot answer as a miss."""
    topic, miss_limit = PERSONAS[persona]
    game, news_read = Game(puzzle, miss_limit), what_they_read(articles, topic)
    for final_pass in (False, True):
        clues = game.view()
        if game.gave_up or not clues:
            break
        guesses = think(persona, news_read, clues)
        for word_id, guess in sorted(guesses, key=lambda g: g[1] == ""):  # blanks go last
            if game.gave_up:
                break
            if guess or final_pass:
                game.submit(word_id, guess)
    return {"persona": persona, "attempts": game.attempts, "gave_up": game.gave_up, "words_solved": len(game.solved)}
