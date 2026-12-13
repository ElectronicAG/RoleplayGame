"""Offline tests for game rules, model text parsing, and factual JSON logs."""

# Standard-library tests require no live Gemini requests.
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from .master import Master, compact_context, local_scene, parse_scene
from .motor import Game

# A small valid model response exercises the plain-text scene contract.
RESPONSE = """SCENE: The gate shakes under the weight of the infected. You must act.
MEMORY: Aurora shelter is east. The gate is about to fall.
1: Cross the street under cover.
2: Search the warehouse for cans of food.
3: Eat and catch your breath behind a wall.
4: Sprint across the infested square.
"""


# Engine tests check turn accounting, survival rules, resources, and saved facts.
class EngineTests(unittest.TestCase):
    def new_game(self, seed=7):
        return Game("Alex [green]", "gemini-4-hydrogen", seed)

    def choose(self, game, option):
        return game.choose(local_scene(game, "demo"), option)

    def test_invalid_input_changes_neither_state_nor_random_rolls(self):
        game, control = self.new_game(), self.new_game()
        for option in (0, 5, -1, True, "1", 1.0):
            with self.assertRaises(ValueError):
                self.choose(game, option)
        self.assertEqual(game.turns, [])
        actual, expected = self.choose(game, 1), self.choose(control, 1)
        self.assertEqual(actual["state_after"], expected["state_after"])

    def test_exactly_ten_decisions_and_no_eleventh_turn(self):
        game = self.new_game()
        for index in range(10):
            self.choose(game, 4)
            self.assertEqual(len(game.turns), index + 1)
            self.assertEqual(game.result is None, index < 9)
        self.assertEqual(game.result, "died")
        with self.assertRaises(ValueError):
            self.choose(game, 1)

    def test_strategy_can_win_and_resources_stay_within_bounds(self):
        wins = 0
        for seed in range(100):
            game = self.new_game(seed)
            for option in (2, 1, 1, 2, 1, 1, 3, 1, 1, 4):
                self.choose(game, option)
                self.assertTrue(0 <= game.state.energy <= 100)
                self.assertTrue(0 <= game.state.progress <= 100)
                self.assertTrue(0 <= game.state.supplies <= 12)
            wins += game.result == "survived"
        self.assertGreater(wins, 0)

    def test_arrival_does_not_end_game_and_exhaustion_is_recoverable(self):
        game = self.new_game()
        game.state.progress, game.state.energy = 100, 0
        self.choose(game, 3)
        self.assertGreater(game.state.energy, 0)
        self.assertIsNone(game.result)
        self.assertEqual(game.status, "in_progress")

    def test_hunger_charges_only_the_missing_rations(self):
        game = self.new_game()
        game.state.supplies = 1
        event = self.choose(game, 3)
        self.assertEqual(event["missing_rations"], 1)
        self.assertEqual(event["hunger_penalty"], 12)
        self.assertEqual(event["state_after"]["supplies"], 0)

    def test_missing_the_shelter_deadline_means_defeat(self):
        game = self.new_game()
        for option in (2, 3) * 5:
            self.choose(game, option)
        self.assertGreater(game.state.energy, 0)
        self.assertEqual(game.result, "died")
        self.assertIn("deadline", game.reason)

    def test_json_records_facts_and_updates_one_file(self):
        game = self.new_game()
        with tempfile.TemporaryDirectory() as directory:
            path = game.save(Path(directory))
            event = self.choose(game, 2)
            self.assertEqual(game.save(Path(directory)), path)
            game.abandon()
            game.save(Path(directory))
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["player"], "Alex [green]")
            self.assertEqual(data["turns"], [event])
            self.assertEqual(data["status"], "abandoned")
            self.assertIsNone(data["result"])
            self.assertEqual(len(list(Path(directory).iterdir())), 1)


# Master tests validate its text interface and fallbacks without spending tokens.
class MasterTests(unittest.TestCase):
    def test_plain_text_requires_exactly_four_options(self):
        scene = parse_scene(RESPONSE)
        self.assertEqual(len(scene.options), 4)
        for text in (RESPONSE.replace("4:", "5:"), "{}", "", RESPONSE + "Extra line"):
            with self.assertRaises(ValueError):
                parse_scene(text)

    def test_duplicate_options_are_rejected(self):
        with self.assertRaises(ValueError):
            parse_scene(RESPONSE.replace("Search the warehouse for cans of food.", "Cross the street under cover."))

    def test_next_prompt_contains_memory_and_actual_previous_effects(self):
        game = Game("Alex", "model", 1)
        game.choose(parse_scene(RESPONSE), 2)
        context = json.loads(compact_context(game))
        self.assertEqual(context["memory"], game.turns[-1]["memory"])
        self.assertEqual(context["previous_decision"], game.turns[-1]["decision"])
        self.assertEqual(context["previous_effects"], game.turns[-1]["actual_changes"])

    def test_malformed_response_uses_fallback_without_an_extra_request(self):
        game = Game("Alex", "model", 1)
        master = Master("model", demo=True)
        master.demo = False
        with patch.object(master, "_request", return_value="malformed") as request:
            scene = master.get_scene(game)
        request.assert_called_once()
        self.assertEqual(scene.source, "local_fallback")
        self.assertEqual(len(scene.options), 4)

    def test_demo_uses_no_api_and_respects_the_calculated_ending(self):
        game = Game("Alex", "model", 7, mode="demo")
        master = Master("model", demo=True)
        for option in (2, 1, 1, 2, 1, 1, 3, 1, 1, 4):
            game.choose(master.get_scene(game), option)
        text, source, warning = master.get_ending(game)
        self.assertEqual(game.result, "survived")
        self.assertEqual(source, "demo")
        self.assertEqual(warning, "")
        self.assertIn(game.reason, text)
        self.assertEqual(game.api_calls, 0)

    def test_missing_key_fails_before_creating_a_client(self):
        with patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
            with self.assertRaisesRegex(ValueError, "GEMINI_API_KEY"):
                Master("model")


# Run directly with uv run python -m roleplaygame.test_juego.
if __name__ == "__main__":
    unittest.main()
