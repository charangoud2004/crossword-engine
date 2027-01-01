"""Fits news words into a 9x9 crossword. Plain search, no AI.

Input:  candidates, each a dict with at least "answer" and "group".
        mix, how many words we want from each group, e.g. {"headline": 4, "sports": 2, ...}
Output: the grid rows and the 8 placed words, numbered the standard way.
"""
import random
from collections import Counter
from itertools import islice

SIZE = 9
WORDS = 8
STEP = {"across": (0, 1), "down": (1, 0)}


def usable(answer):
    return answer.isascii() and answer.isalpha() and answer.isupper() and 3 <= len(answer) <= SIZE


def crossings_if_placed(cells, answer, row, col, direction):
    """How many letters the word would share, or None if it cannot legally go there.

    cells maps (row, col) -> (letter, set of directions already using that cell).
    """
    dr, dc = STEP[direction]
    end_r, end_c = row + dr * (len(answer) - 1), col + dc * (len(answer) - 1)
    if row < 0 or col < 0 or end_r >= SIZE or end_c >= SIZE:
        return None
    # The cells just before and after must be empty, or two words would merge.
    if (row - dr, col - dc) in cells or (end_r + dr, end_c + dc) in cells:
        return None
    shared = 0
    for i, letter in enumerate(answer):
        r, c = row + dr * i, col + dc * i
        if (r, c) in cells:
            old_letter, used = cells[r, c]
            if old_letter != letter or direction in used:
                return None
            shared += 1
        elif (r + dc, c + dr) in cells or (r - dc, c - dr) in cells:
            return None  # touching a neighbour sideways would spell an accidental word
    return shared


def put(cells, answer, row, col, direction):
    """Return a copy of cells with the word added."""
    dr, dc = STEP[direction]
    new = dict(cells)
    for i, letter in enumerate(answer):
        pos = (row + dr * i, col + dc * i)
        used = new[pos][1] if pos in new else frozenset()
        new[pos] = (letter, used | {direction})
    return new


def spots(cells, answer):
    """Every legal place where the word crosses something already on the grid."""
    found = set()
    for (r, c), (letter, _) in cells.items():
        for i, mine in enumerate(answer):
            if mine == letter:
                for direction, (dr, dc) in STEP.items():
                    row, col = r - dr * i, c - dc * i
                    shared = crossings_if_placed(cells, answer, row, col, direction)
                    if shared:
                        found.add((shared, row, col, direction))
    return sorted(found)


def attempt(candidates, mix, slack, rng):
    """One random try. slack = how many words may fall outside the wanted mix."""
    pool = candidates[:]
    rng.shuffle(pool)
    cells, placed, used, counts, crossings, off_mix = {}, [], set(), Counter(), 0, 0
    while len(placed) < WORDS:
        options = []
        for cand in pool:
            extra = counts[cand["group"]] >= mix.get(cand["group"], 0)
            if cand["answer"] in used or (extra and off_mix >= slack):
                continue
            if not cells:
                direction = rng.choice(list(STEP))
                dr, dc = STEP[direction]
                row = rng.randint(0, SIZE - 1 - dr * (len(cand["answer"]) - 1))
                col = rng.randint(0, SIZE - 1 - dc * (len(cand["answer"]) - 1))
                options.append((0, row, col, direction, cand, extra))
                break
            options += [(*spot, cand, extra) for spot in spots(cells, cand["answer"])]
        if not options:
            return None
        # Mostly prefer more shared letters, with some randomness so tries differ.
        shared, row, col, direction, cand, extra = max(options, key=lambda o: o[0] + rng.random() * 1.5)
        cells = put(cells, cand["answer"], row, col, direction)
        placed.append({**cand, "direction": direction, "row": row, "col": col})
        used.add(cand["answer"])
        counts[cand["group"]] += 1
        off_mix += extra
        crossings += shared
    return cells, placed, crossings


def number(cells, placed):
    """Give standard crossword numbers and switch to 1-based rows and columns."""
    starts = sorted({(w["row"], w["col"]) for w in placed})
    numbers = {pos: n for n, pos in enumerate(starts, 1)}
    rows = ["".join(cells[r, c][0] if (r, c) in cells else "#" for c in range(SIZE)) for r in range(SIZE)]
    words = [
        {**w, "id": f"{numbers[w['row'], w['col']]}{w['direction'][0].upper()}", "row": w["row"] + 1, "col": w["col"] + 1}
        for w in placed
    ]
    return rows, sorted(words, key=lambda w: (int(w["id"][:-1]), w["id"][-1]))


def build(candidates, mix=None, seed=0, tries=3000, enough=10):
    """Best grid found, or None. Sticks to the mix if it can and relaxes one word at a time if not.

    Only about 1 try in 100 works, at roughly 1 ms each, so we allow many and stop at `enough` good ones.
    """
    unique = {c["answer"]: c for c in reversed(candidates) if usable(c["answer"])}
    candidates = list(unique.values())
    if mix is None:
        mix = Counter(c["group"] for c in candidates)
    rng = random.Random(seed)
    for slack in range(WORDS + 1):
        good = (r for r in (attempt(candidates, mix, slack, rng) for _ in range(tries)) if r)
        results = list(islice(good, enough))
        if results:
            cells, placed, crossings = max(results, key=lambda r: r[2])
            rows, words = number(cells, placed)
            return {"grid": rows, "words": words, "crossings": crossings, "off_mix": slack}
    return None
