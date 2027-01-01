"""Run with: python -m unittest tests -v   (no API keys or internet needed)"""
import json
import os
import random
import tempfile
import unittest
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest import mock

import creator
import grid
import news
import player
from check_puzzle import check

POOL = """WICKET MEDAL STRIKER PENALTY CAPTAIN COACH INNINGS BOWLER LEAGUE TROPHY SPRINT REFEREE DERBY KEEPER
TRAILER ALBUM ACTOR SINGER OSCAR SEQUEL CONCERT DRAMA NOVEL CINEMA GUITAR COMEDY STUDIO ENCORE FESTIVAL
BUDGET MERGER TARIFF SENATE ELECTION MINISTER INFLATION STRIKE TREATY BANK VOTE PROFIT CHIP ROBOT SHARES
STORM FLOOD COURT POLICE SCHOOL HOSPITAL RAIL ENERGY CLIMATE UNION""".split()
GROUPS = ["headline", "sports", "entertainment", "current_affairs"]
MIX = {"headline": 4, "sports": 2, "entertainment": 1, "current_affairs": 1}


def as_puzzle(result):
    """Wrap a grid in made-up clues and plays so the official checker can judge it."""
    day = "2026-12-30"
    source = {"title": "t", "url": "https://example.com", "published_date": day}
    words = [
        {k: w[k] for k in ("id", "direction", "row", "col", "answer")} | {"clue": "?", "topic": "other", "source": source}
        for w in result["words"]
    ]
    plays = [
        {"persona": p, "attempts": [], "gave_up": False, "words_solved": 0}
        for p in ("sports_fan", "entertainment_fan", "current_affairs_fan")
    ]
    return {"puzzle_id": "t", "news_date": day, "grid": result["grid"], "words": words, "plays": plays}


def random_day(seed):
    rng = random.Random(seed)
    cands = [{"answer": a, "group": GROUPS[i % 4]} for i, a in enumerate(rng.sample(POOL, 24))]
    return grid.build(cands, MIX, seed=seed)


class GridTest(unittest.TestCase):
    def test_100_random_days_pass_the_official_checker(self):
        exact = 0
        with ProcessPoolExecutor(min(6, os.cpu_count() or 1)) as pool:
            results = list(pool.map(random_day, range(100)))
        for seed, result in enumerate(results):
            self.assertIsNotNone(result, f"no grid for seed {seed}")
            self.assertEqual(check(as_puzzle(result)), [], result["grid"])
            counts = Counter(w["group"] for w in result["words"])
            off = sum(max(0, n - MIX[g]) for g, n in counts.items())
            self.assertLessEqual(off, result["off_mix"])
            exact += counts == MIX
        print(f"\n  wanted mix hit exactly in {exact}/100 grids")
        self.assertGreaterEqual(exact, 90)

    def test_word_cannot_lie_on_top_of_another(self):
        cells = grid.put({}, "CAT", 0, 0, "across")
        self.assertIsNone(grid.crossings_if_placed(cells, "CATTLE", 0, 0, "across"))

    def test_words_cannot_touch_side_by_side(self):
        cells = grid.put({}, "CAT", 0, 0, "across")
        self.assertIsNone(grid.crossings_if_placed(cells, "DOG", 1, 0, "across"))

    def test_impossible_words_return_none(self):
        cands = [{"answer": a, "group": "x"} for a in ("AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG", "HHH")]
        self.assertIsNone(grid.build(cands, tries=5))

    def test_unusable_answers_are_ignored(self):
        for bad in ("AI", "TOOLONGWORD", "NEW YORK", "CAFÉ", "lower"):
            self.assertFalse(grid.usable(bad), bad)


class NewsTest(unittest.TestCase):
    """Uses a made-up API reply. This does not prove the real Guardian API works."""

    def reply(self, params):
        def item(n, day="2026-12-30", size=900):
            return {"webTitle": f"Story {n}", "webUrl": f"https://example.com/{n}",
                    "webPublicationDate": f"{day}T10:00:00Z", "fields": {"bodyText": "x" * size}}
        return {"response": {"results": [item(1), item(2, day="2026-12-29"), item(3, size=10), item(4), item(5)]}}

    def test_filters_and_caches(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(news, "CACHE", Path(tmp)), \
                mock.patch.dict(os.environ, {"GUARDIAN_API_KEY": "fake"}), \
                mock.patch.object(news, "get_json", side_effect=self.reply) as api:
            first = news.fetch("2026-12-30")
            self.assertEqual(len(first), 9)  # wrong-day and too-short stories dropped, 3 topics
            self.assertEqual({a["published_date"] for a in first}, {"2026-12-30"})
            self.assertEqual(news.fetch("2026-12-30"), first)
            self.assertEqual(api.call_count, 3)  # second fetch came from the saved file
            self.assertNotIn("fake", json.dumps(first))


class PlayerTest(unittest.TestCase):
    def setUp(self):
        self.puzzle = json.loads((Path(__file__).parent / "sample_puzzle.json").read_text(encoding="utf-8"))

    def test_player_never_receives_answers(self):
        seen = []

        def fake_ask(model, system, user, schema, **_):
            seen.append(system + user)
            return {"answers": []}
        with mock.patch.object(player, "ask", fake_ask):
            player.play(self.puzzle, [], "current_affairs_fan")
        for word in self.puzzle["words"]:
            self.assertNotIn(word["answer"], " ".join(seen).upper())

    def play_with(self, known, persona):
        """Play with a fake brain that knows some of the words."""
        answers = {w["id"]: w["answer"] for w in self.puzzle["words"]}

        def brain(_persona, _news, clues):
            return [(c["id"], answers[c["id"]] if c["id"] in known else "") for c in clues]
        with mock.patch.object(player, "think", brain):
            return player.play(self.puzzle, [], persona)

    def test_plays_match_the_official_rules(self):
        ids = [w["id"] for w in self.puzzle["words"]]
        for n in range(9):
            self.puzzle["plays"] = [self.play_with(ids[:n], p) for p in player.PERSONAS]
            self.assertEqual(check(self.puzzle), [])
            self.assertEqual([p["gave_up"] for p in self.puzzle["plays"]], [8 - n >= 3, 8 - n >= 4, 8 - n >= 6])

    def test_solved_words_reveal_crossing_letters(self):
        game = player.Game(self.puzzle, 3)
        game.submit("3A", "ALBUM")
        self.assertEqual({c["id"]: c["pattern"] for c in game.view()}["1D"], "__A____")

    def test_wrong_guesses_are_remembered_within_a_puzzle(self):
        game = player.Game(self.puzzle, 3)
        game.submit("3A", "MUSIC")
        clues = [c for c in game.view() if c["id"] == "3A"]
        with mock.patch.object(player, "ask", return_value={"answers": [{"id": "3A", "guess": "music"}]}):
            self.assertEqual(player.think("sports_fan", "", clues), [("3A", "")])


class StrategyTest(unittest.TestCase):
    def change(self, **mix):
        return {"mix": creator.START["mix"] | mix, "headline_level": 5, "article_level": 1, "lessons": ["a"] * 9}

    def test_changes_stay_within_limits(self):
        new = creator.limit(creator.START, self.change(headline=4, sports=1, entertainment=1))
        self.assertEqual((new["headline_level"], new["article_level"], len(new["lessons"])), (4, 2, 5))
        for bad in (self.change(headline=5), self.change(headline=5, sports=1, entertainment=1, current_affairs=1)):
            self.assertRaises(ValueError, creator.limit, creator.START, bad)

    def test_filler_words_are_not_answers(self):
        self.assertFalse(creator.worth_solving("UNDER") or creator.worth_solving("RED"))
        self.assertTrue(creator.worth_solving("BELGIUM"))

    def test_clues_that_give_away_the_answer(self):
        self.assertTrue(creator.gives_away("ELECTION", "He was elected on Sunday"))
        self.assertTrue(creator.gives_away("STRIKER", "Forward on strike"))
        self.assertFalse(creator.gives_away("ALBUM", "Collection of new songs"))


if __name__ == "__main__":
    unittest.main()
