"""Offline tests for danger, resource rules, bilingual input, and the one-call API budget."""

import copy
import importlib
import io
import json
import random
import sys
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from rich.console import Console

from .master import Master, parse_atmosphere
from .motor import MAX_TURNS, Game
from .texts import TEXT
from .world import CAPS

ui = importlib.import_module("roleplaygame.main")
ATMOSPHERE = """TITLE: The Last Crossing
INTRO: Rain erases the last footprints outside Aurora.
ROOM_1: Wet pavement reflects the failing lights.
ROOM_2: Rust and stagnant water sour the air.
ROOM_3: A single lamp burns behind the steel.
"""
LOCAL_MASTER = Master("local", offline=True)


# Fork only mutable rule state; previous events and immutable prose can be shared.
def fork(game, option):
    child = copy.copy(game)
    child.state = copy.copy(game.state)
    child.rooms = [copy.copy(room) for room in game.rooms]
    child.turns = game.turns.copy()
    child.choose(LOCAL_MASTER.get_scene(child), option)
    return child


def winning_path(game):
    if game.status != "in_progress":
        return [] if game.result == "survived" else None
    for option in range(1, 5):
        if game.blocked_reason(option):
            continue
        child = fork(game, option)
        if child.state.health <= 0:
            continue
        tail = winning_path(child)
        if tail is not None:
            return [option, *tail]
    return None


def fake_master(text=ATMOSPHERE):
    master = Master("test-model")
    master.client = SimpleNamespace(interactions=MagicMock(), close=MagicMock())
    master.client.interactions.create.return_value = SimpleNamespace(id="interaction_own_run", output_text=text)
    return master


# Rules must be beatable through planning, but legal waiting must not guarantee escape.
class EngineTests(unittest.TestCase):
    def game(self, seed=0, language="en"):
        return Game("Alex", "test-model", seed, language=language)

    def choose(self, game, option):
        return game.choose(LOCAL_MASTER.get_scene(game), option)

    def test_maximum_is_five_and_waiting_does_not_win(self):
        self.assertEqual(MAX_TURNS, 5)
        for seed in range(30):
            game = self.game(seed)
            while game.status == "in_progress":
                self.choose(game, 4)
            self.assertEqual(game.result, "died")
            self.assertLessEqual(len(game.turns), 5)
            with self.assertRaises(ValueError):
                self.choose(game, 4)

    def test_legal_action_can_kill_on_the_first_decision(self):
        game = self.game()
        game.state.health = 5
        game.room.phase, game.room.attack = 1, 14
        game.validate_option(4)
        self.assertEqual(game.preview(4)["damage"]["enemy"], 14)
        self.choose(game, 4)
        self.assertEqual(game.result, "died")
        self.assertEqual(len(game.turns), 1)

    def test_invalid_input_changes_no_state_room_or_turn(self):
        game = self.game()
        game.state.energy = 0
        before = copy.deepcopy(game.to_dict())
        for option in (0, 5, "1", 1.0, True, 1, 3):
            with self.assertRaises(ValueError):
                self.choose(game, option)
            self.assertEqual(game.to_dict(), before)

    def test_wait_is_available_without_any_spendable_resources(self):
        game = self.game()
        for field in ("energy", "supplies", "ammo", "bandages", "keycards"):
            setattr(game.state, field, 0)
        game.validate_option(4)
        self.assertTrue(any(item["available"] for item in game.action_data()))
        self.choose(game, 4)
        self.assertGreater(game.state.energy, 0)

    def test_preview_has_no_side_effects(self):
        game = self.game()
        before = copy.deepcopy(game.to_dict())
        for option in range(1, 5):
            if not game.blocked_reason(option):
                game.preview(option)
        self.assertEqual(game.to_dict(), before)

    def test_lunge_and_evasion_use_announced_damage(self):
        game = self.game(seed=1)
        game.room.phase, game.room.attack = 1, 17
        self.assertEqual(game.preview(4)["damage"]["enemy"], 17)
        self.assertEqual(game.preview(1)["damage"]["enemy"], 0)
        game.room.phase = 0
        self.assertEqual(game.preview(4)["damage"]["enemy"], 0)

    def test_waiting_advances_the_enemy_pattern(self):
        game = self.game()
        game.room.phase = 0
        self.choose(game, 4)
        self.assertEqual(game.room.intent, "lunge")
        self.choose(game, 4)
        self.assertEqual(game.room.intent, "recover")

    def test_noise_has_persistent_consequences(self):
        game = self.game(seed=1)
        game.room.phase = 0
        shot = self.choose(game, 2)
        self.assertEqual(game.state.noise, 3)
        self.assertEqual(shot["damage"]["pursuit"], 4)
        self.assertEqual(game.preview(4)["damage"]["pursuit"], 4)

    def test_cutting_a_fence_causes_bleeding_and_bandaging_does_not_evade(self):
        game = self.game()
        game.rooms[0].kind, game.rooms[0].phase = "rooftops", 0
        self.choose(game, 2)
        self.assertEqual(game.state.bleeding, 2)
        game.room.phase, game.room.attack = 1, 16
        self.assertEqual(game.actions()[2].code, "bandage")
        preview = game.preview(3)
        self.assertEqual(preview["damage"]["bleeding"], 0)
        self.assertEqual(preview["damage"]["enemy"], 16)
        self.choose(game, 3)
        self.assertEqual(game.state.bleeding, 0)
        self.assertEqual(game.state.bandages, 0)

    def test_food_is_consumed_and_missing_food_deals_six_damage(self):
        for initial_food in (0, 1):
            game = self.game()
            game.state.supplies = initial_food
            game.room.phase = 2
            self.choose(game, 4)
            game.room.phase = 2
            event = self.choose(game, 4)
            self.assertEqual(event["damage"]["starvation"], 6 if initial_food == 0 else 0)
            self.assertEqual(game.state.supplies, 0)

    def test_search_loot_is_finite(self):
        game = self.game()
        game.room.phase = 0
        self.choose(game, 3)
        self.assertTrue(game.room.searched)
        self.assertNotEqual(game.actions()[2].code, "search")

    def test_final_gate_requires_a_real_card_or_the_full_energy_cost(self):
        game = self.game()
        game.state.position, game.state.energy = 2, 21
        with self.assertRaisesRegex(ValueError, "Keycards"):
            game.validate_option(1)
        with self.assertRaisesRegex(ValueError, "22 Energy"):
            game.validate_option(2)
        game.state.keycards = 1
        game.validate_option(1)

    def test_many_seeded_worlds_have_a_winning_route(self):
        for seed in range(100):
            path = winning_path(self.game(seed))
            self.assertIsNotNone(path, f"Unbeatable seed: {seed}")
            self.assertLessEqual(len(path), 5)

    def test_world_and_outcome_do_not_depend_on_prose_or_language(self):
        english, spanish = self.game(), self.game(language="es")
        self.assertEqual(english.initial_world, spanish.initial_world)
        for option in (1, 1, 3, 4, 1):
            self.choose(english, option)
            self.choose(spanish, option)
        self.assertEqual(asdict(english.state), asdict(spanish.state))
        self.assertEqual(english.result, "survived")
        self.assertEqual(spanish.result, "survived")
        self.assertNotEqual(english.reason, spanish.reason)

    def test_bounded_resources_and_all_runs_finish_within_five_decisions(self):
        for seed in range(100):
            game = self.game(seed)
            rng = random.Random(seed)
            while game.status == "in_progress":
                choices = [n for n in range(1, 5) if not game.blocked_reason(n)]
                self.choose(game, rng.choice(choices))
                for resource, cap in CAPS.items():
                    self.assertTrue(0 <= getattr(game.state, resource) <= cap)
            self.assertLessEqual(len(game.turns), 5)

    def test_json_contains_facts_and_partial_runs_are_abandoned(self):
        game = self.game()
        event = self.choose(game, 1)
        game.abandon()
        with tempfile.TemporaryDirectory() as directory:
            path = game.save(Path(directory))
            game.save(Path(directory))
            data = json.loads(path.read_text())
            self.assertEqual(data["maximum_turns"], 5)
            self.assertEqual(data["status"], "abandoned")
            self.assertIsNone(data["result"])
            self.assertEqual(data["turns"][0]["action"], event["action"])
            self.assertEqual(data["current_state"], event["state_after"])
            self.assertEqual(len(list(Path(directory).iterdir())), 1)


# Mocked interactions test generation/deletion ordering without using credentials.
class AtmosphereTests(unittest.TestCase):
    def test_plain_text_parser_accepts_only_the_five_decorative_fields(self):
        pack = parse_atmosphere(ATMOSPHERE)
        self.assertEqual(len(pack["rooms"]), 3)
        for invalid in ("{}", "", ATMOSPHERE + "6: You win", ATMOSPHERE.replace("ROOM_3:", "VICTORY:")):
            with self.assertRaises(ValueError):
                parse_atmosphere(invalid)

    def test_generation_once_then_no_requests_during_five_turns_or_ending(self):
        master = fake_master()
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            game = Game("Alex", "test-model", 0)
            master.prepare(game, directory / "cache")
            master.prepare(game, directory / "cache")
            with patch.object(ui, "console", Console(file=io.StringIO())):
                ui.save_game(game, directory / "saves", master)
                for option in (1, 1, 3, 4, 1):
                    game.choose(master.get_scene(game), option)
                    ui.save_game(game, directory / "saves", master)
                master.get_ending(game)
            self.assertEqual(game.result, "survived")
            self.assertEqual(game.generation_calls, 1)
            self.assertEqual(game.deletion_calls, 1)
            self.assertEqual(game.api_calls, 2)
            master.client.interactions.create.assert_called_once()
            master.client.interactions.delete.assert_called_once_with(id="interaction_own_run")
            request = master.client.interactions.create.call_args.kwargs
            self.assertTrue(request["store"])
            self.assertNotIn("previous_interaction_id", request)

    def test_cache_reuse_makes_zero_requests_for_another_player(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first, game = fake_master(), Game("Alex", "test-model", 0)
            first.prepare(game, root / "cache")
            with patch.object(ui, "console", Console(file=io.StringIO())):
                ui.save_game(game, root / "saves", first)
            second, replay = fake_master(), Game("Someone else", "test-model", 0)
            second.prepare(replay, root / "cache")
            self.assertEqual(replay.mode, "cached")
            self.assertEqual(replay.generation_calls, 0)
            second.client.interactions.create.assert_not_called()
            second.client.interactions.delete.assert_not_called()

    def test_delete_occurs_after_the_initial_game_json_exists(self):
        master, game = fake_master(), Game("Alex", "test-model", 0)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            master.prepare(game, root / "cache")

            def check(**arguments):
                saved = json.loads(next((root / "saves").glob("*.json")).read_text())
                self.assertEqual(saved["interactions"][0]["deletion_status"], "pending")
                self.assertEqual(saved["atmosphere"]["intro"], game.atmosphere["intro"])
                self.assertEqual(arguments, {"id": "interaction_own_run"})

            master.client.interactions.delete.side_effect = check
            with patch.object(ui, "console", Console(file=io.StringIO())):
                path = ui.save_game(game, root / "saves", master)
            saved = json.loads(path.read_text())
            self.assertEqual(saved["interactions"][0]["deletion_status"], "deleted")
            self.assertEqual(saved["api_calls"], 2)

    def test_failed_save_neither_deletes_nor_caches(self):
        master, game = fake_master(), Game("Alex", "test-model", 0)
        with tempfile.TemporaryDirectory() as temporary:
            master.prepare(game, Path(temporary) / "cache")
            with patch.object(game, "save", side_effect=OSError("disk full")), \
                 patch.object(ui, "console", Console(file=io.StringIO())):
                self.assertIsNone(ui.save_game(game, Path(temporary), master))
            master.client.interactions.delete.assert_not_called()
            self.assertFalse(master.cache_written)

    def test_bad_output_is_not_retried_but_its_real_id_is_deleted(self):
        master, game = fake_master("invalid"), Game("Alex", "test-model", 0)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            master.prepare(game, root / "cache")
            master.prepare(game, root / "cache")
            self.assertEqual(game.mode, "local_fallback")
            self.assertEqual(game.atmosphere["source"], "local")
            with patch.object(ui, "console", Console(file=io.StringIO())):
                ui.save_game(game, root / "saves", master)
            master.client.interactions.create.assert_called_once()
            master.client.interactions.delete.assert_called_once()

    def test_delete_failure_is_recorded_then_retried_after_a_later_save(self):
        master, game = fake_master(), Game("Alex", "test-model", 0)
        error = RuntimeError("Do not print raw SDK messages")
        error.status_code = 503
        master.client.interactions.delete.side_effect = [error, None]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            master.prepare(game, root / "cache")
            with patch.object(ui, "console", Console(file=io.StringIO())):
                path = ui.save_game(game, root / "saves", master)
                saved = json.loads(path.read_text())
                self.assertEqual(saved["interactions"][0]["deletion_status"], "failed")
                self.assertEqual(saved["interactions"][0]["deletion_error"], "HTTP 503")
                ui.save_game(game, root / "saves", master)
            self.assertEqual(game.interactions[0]["deletion_status"], "deleted")
            self.assertEqual(game.generation_calls, 1)
            self.assertEqual(game.deletion_calls, 2)

    def test_offline_and_missing_credentials_need_no_sdk_or_api(self):
        for offline in (True, False):
            master, game = Master("test-model", offline=offline), Game("Alex", "test-model", 0)
            with tempfile.TemporaryDirectory() as temporary, patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
                master.prepare(game, Path(temporary))
            self.assertIsNone(master.client)
            self.assertEqual(game.api_calls, 0)
            self.assertEqual(game.atmosphere["source"], "local")

    def test_cache_and_prompt_respect_the_selected_language(self):
        master, game = fake_master(), Game("Alex", "test-model", 0, language="es")
        with tempfile.TemporaryDirectory() as temporary:
            master.prepare(game, Path(temporary))
        request = master.client.interactions.create.call_args.kwargs
        self.assertIn("Spanish", request["system_instruction"])
        self.assertIn('"language": "es"', request["input"])


# The UI must explain rejection locally and preserve the existing package entry point.
class InterfaceTests(unittest.TestCase):
    def test_invalid_input_only_repeats_input_and_explains_why(self):
        game = Game("Alex", "test-model", 0)
        game.state.energy = 0
        output = io.StringIO()
        with patch.object(ui, "console", Console(file=output, width=140)), \
             patch.object(ui.Prompt, "ask", side_effect=["text", "1", "4"]), \
             patch("roleplaygame.master.generate_response") as request:
            self.assertEqual(ui.ask_valid_option(game), 4)
        request.assert_not_called()
        self.assertIn("Energy", output.getvalue())
        self.assertIn("only have 0", output.getvalue())
        self.assertEqual(len(game.turns), 0)

    def test_menu_defaults_to_english_and_switches_to_spanish(self):
        output = io.StringIO()
        with patch.object(ui, "console", Console(file=output)), \
             patch.object(ui.Prompt, "ask", side_effect=["3", "2", "2"]), \
             patch.object(sys, "argv", ["roleplaygame", "--offline"]):
            ui.main()
        self.assertIn("Start", output.getvalue())
        self.assertIn("Iniciar", output.getvalue())

    def test_all_translation_keys_match(self):
        self.assertEqual(set(TEXT["en"]), set(TEXT["es"]))

    def test_package_entry_point_remains_a_function(self):
        package = importlib.import_module("roleplaygame")
        self.assertTrue(callable(package.main))

    def test_spanish_validation_is_localized(self):
        game = Game("Alex", "test-model", 0, language="es")
        game.state.energy = 0
        with self.assertRaisesRegex(ValueError, "Energía"):
            game.validate_option(1)


if __name__ == "__main__":
    unittest.main()
