import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import caseworker
import graphics
import pantheon
import save_system
import world_events
from engine import Client, GameState, Item, Player
from food_quests import handle_food_quest_at_landmark, handle_food_quest_client_delivery
from sourdough import ElderLoaf, FORM_HOMUNCULUS, SentientSourdough
from tumbleweave import start_tumbleweave_battle


ROOT = Path(__file__).resolve().parents[1]


class GameTest(unittest.TestCase):
    def setUp(self):
        resources = contextlib.ExitStack()
        self.addCleanup(resources.close)
        directory = resources.enter_context(tempfile.TemporaryDirectory())
        self.home = Path(directory)
        self.save_dir = self.home / ".cream_city_chronicles"
        resources.enter_context(patch.object(save_system, "SAVE_DIR", self.save_dir))
        resources.enter_context(patch.object(save_system, "TOKEN_FILE", self.save_dir / "collected_tokens.json"))
        resources.enter_context(patch.object(graphics, "fast_mode", True))
        self.output = resources.enter_context(contextlib.redirect_stdout(io.StringIO()))

    def run_game(self, choices):
        with (
            patch("builtins.input", side_effect=[*choices, EOFError()]),
            patch.object(world_events, "tick_neighborhood_events", return_value=None),
            patch("random.random", return_value=0.99),
        ):
            return caseworker.main(["--fast"])


class PersistenceTests(GameTest):
    def test_round_trip_full_state(self):
        player = Player("Chloé")
        player.current_location = "Bay View"
        player.add_item(Item("Coffee", "hot", 2, 4, 5))
        player.add_item("Legacy item")
        player.update_client_relationship("Liam", trust_change=3, set_cooldown=4)
        player.held_item = "Tall Boy"
        player.tallboy_state = {"phase": "BUZZED", "blocks": 4, "people": 1}
        game = caseworker.init_game_state(player)
        game.turn_count = 21
        game.reputation_414 = 7
        game.global_economy_modifier["Cheese_Index"] = 1.4
        caseworker.start_side_quest(game, "gold_rush_pilgrimage")
        world_events.advance_quest(game, "gold_rush_pilgrimage", "visit_ghost_north")
        game.client_roster.get_client("Liam").set_mood("Crisis")
        starter = SentientSourdough(generation=1, name="Dough", mutation_timer=5)
        starter.form = FORM_HOMUNCULUS
        starter.hunger = 3
        starter.age_turns = 9
        game.sourdough_manager.add_sourdough(starter)
        game.sourdough_manager.has_delivered_elder_loaf = True
        expected = save_system.serialize_game_state(player, game)
        self.assertTrue(save_system.save_game(player, game, "café save_2"))
        self.assertEqual(save_system.list_save_slots(), ["café save_2"])
        loaded_player, loaded_game = save_system.load_game("café save_2")
        actual = save_system.serialize_game_state(loaded_player, loaded_game)
        expected.pop("timestamp")
        actual.pop("timestamp")
        self.assertEqual(expected, actual)
        self.assertEqual(loaded_game.sourdough_manager.sourdoughs[0].mutation_timer, 5)
        self.assertFalse(GameState().sourdough_manager.sourdoughs)

    def test_elder_loaf_round_trip(self):
        player, game = Player("Tester"), GameState()
        game.sourdough_manager.elder_loaf = ElderLoaf([
            SentientSourdough(), SentientSourdough(generation=2),
        ])
        self.assertTrue(save_system.save_game(player, game))
        _, loaded = save_system.load_game()
        self.assertEqual(loaded.sourdough_manager.elder_loaf.weight, 25)
        self.assertTrue(loaded.sourdough_manager.deliver_elder_loaf())
        self.assertEqual(len(loaded.sourdough_manager.sourdoughs), 1)

    def test_previous_save_version_loads_with_defaults(self):
        data = save_system.serialize_game_state(Player("Old"), GameState())
        data["version"] = "1.0"
        data.pop("player_extra")
        data["game_state"].pop("sourdough")
        self.save_dir.mkdir()
        (self.save_dir / "save_old.json").write_text(json.dumps(data), encoding="utf-8")
        player, game = save_system.load_game("old")
        self.assertEqual(player.name, "Old")
        self.assertIsNone(player.held_item)
        self.assertFalse(game.sourdough_manager.sourdoughs)
        self.assertTrue(save_system.save_game(player, game, "old"))

    def test_corrupt_or_future_save_is_not_changed(self):
        self.save_dir.mkdir()
        path = self.save_dir / "save_old.json"
        invalid_stats = save_system.serialize_game_state(Player("Old"), GameState())
        invalid_stats["player"]["money"] = "not a number"
        for contents in ("{broken", "[]", '{"version": "2.0"}', json.dumps(invalid_stats)):
            with self.subTest(contents=contents):
                path.write_text(contents, encoding="utf-8")
                self.assertEqual(save_system.load_game("old"), (None, None))
                self.assertEqual(path.read_text(encoding="utf-8"), contents)

    def test_failed_replace_preserves_previous_save(self):
        player, game = Player("Before"), GameState()
        self.assertTrue(save_system.save_game(player, game))
        player.name = "After"
        with patch.object(Path, "replace", side_effect=OSError("disk unavailable")):
            self.assertFalse(save_system.save_game(player, game))
        self.assertEqual(save_system.load_game()[0].name, "Before")
        self.assertEqual([path.name for path in self.save_dir.iterdir()], ["save_default.json"])

    def test_slot_validation(self):
        for slot in ("../outside", r"a\b", "nested/folder", "\x00", ".."):
            with self.subTest(slot=slot):
                self.assertFalse(save_system.save_game(Player("Test"), GameState(), slot))
                self.assertEqual(save_system.load_game(slot), (None, None))
                self.assertFalse(save_system.delete_save(slot))
        self.assertFalse(self.save_dir.exists())

    def test_trophy_write_failure_can_be_retried(self):
        registry = save_system.TokenRegistry()
        name = "Fish Fry Certificate"
        with patch.object(Path, "replace", side_effect=OSError("disk unavailable")):
            self.assertIsNone(registry.mint_token(name, "Ada"))
        trophy = registry.mint_token(name, "Ada")
        self.assertEqual(trophy["supply_number"], 1)
        self.assertTrue(save_system.verify_token(trophy))
        self.assertFalse(save_system.verify_token({**trophy, "token_id": "wrong"}))
        self.assertEqual(save_system.TokenRegistry().get_player_tokens("Ada"), [trophy])

    def test_corrupt_trophy_file_is_not_overwritten(self):
        self.save_dir.mkdir()
        save_system.TOKEN_FILE.write_text("{broken", encoding="utf-8")
        self.assertIsNone(save_system.TokenRegistry().mint_token("Fish Fry Certificate", "Ada"))
        self.assertEqual(save_system.TOKEN_FILE.read_text(encoding="utf-8"), "{broken")


class GameplayTests(GameTest):
    def test_world_is_connected_and_places_are_registered(self):
        world = caseworker.MILWAUKEE_MAP
        frontier, visited = ["Downtown"], set()
        while frontier:
            location = frontier.pop()
            if location not in visited:
                visited.add(location)
                for neighbor in world[location]["neighbors"]:
                    self.assertIn(location, world[neighbor]["neighbors"])
                    frontier.append(neighbor)
        self.assertEqual(visited, set(world))
        landmarks = set()
        for location in world.values():
            landmark = location["landmark"]
            landmarks.update([landmark] if isinstance(landmark, str) else landmark)
        self.assertTrue(caseworker.landmark_menus.keys() <= landmarks)
        for quest in world_events.SIDE_QUESTS.values():
            self.assertIn(quest["neighborhood"], world)
            if "landmark" in quest:
                self.assertIn(quest["landmark"], landmarks)

    def test_gold_rush_quest_rewards_once(self):
        player, game = Player("Test"), GameState()
        caseworker.start_side_quest(game, "gold_rush_pilgrimage")
        howell = "Gold Rush Chicken (Howell)"
        self.assertIsNone(handle_food_quest_at_landmark(player, game, howell, "Chicken Bucket"))
        handle_food_quest_at_landmark(player, game, "Gold Rush Chicken (North Ave — Closed)")
        handle_food_quest_at_landmark(player, game, howell, "Chicken Bucket")
        with patch("builtins.input", return_value="y"):
            self.assertIn("QUEST COMPLETE", handle_food_quest_client_delivery(player, game, "Bobbie"))
            self.assertIsNone(handle_food_quest_client_delivery(player, game, "Bobbie"))
        self.assertEqual(player.billable_hours, 2.5)
        self.assertEqual(game.reputation_414, 3)

    def test_sourdough_can_reproduce_and_form_elder_loaf(self):
        manager = GameState().sourdough_manager
        manager.add_sourdough(SentientSourdough())
        for _ in range(60):
            manager.advance_turn()
        self.assertIsNotNone(manager.elder_loaf)
        self.assertIn(2, {starter.generation for starter in manager.elder_loaf.components})

    def test_kennedy_accepts_and_consumes_object_and_legacy_items(self):
        player = Player("Test")
        player.add_item(Item("Ancient Coffee", "old"))
        player.add_item("Forbidden Form 1040-X")
        self.assertTrue(pantheon.summon_kennedy(player))
        self.assertEqual(player.inventory, ["Administrative Override"])
        self.assertFalse(pantheon.summon_kennedy(player))
        game, client = GameState(), Client("Liam", "Bay View", "Crisis")
        with patch("builtins.input", return_value="y"):
            caseworker.handle_crisis(player, client, game)
        self.assertEqual(client.mood, "Chill")
        self.assertEqual(game.reputation_414, 2)
        self.assertGreater(player.billable_hours, 0)
        self.assertFalse(player.has_item("Administrative Override"))

    def test_eof_propagates_from_crisis_and_boss(self):
        player = Player("Test")
        with patch("builtins.input", side_effect=EOFError):
            with self.assertRaises(EOFError):
                caseworker.handle_crisis(player, Client("Liam", "Bay View"))
            with self.assertRaises(EOFError):
                start_tumbleweave_battle(player)

    def test_failed_boss_dodge_allows_a_counterattack(self):
        player = Player("Test")
        with (
            patch("builtins.input", return_value="4"),
            patch("random.random", return_value=0.99),
            patch("tumbleweave.TumbleweaveBoss.attack") as attack,
        ):
            def defeat(target):
                target.hp = 0
                return "Defeated"

            attack.side_effect = defeat
            self.assertFalse(start_tumbleweave_battle(player)["victory"])
            attack.assert_called_once_with(player)

    def test_new_save_load_and_quit_keeps_same_slot_and_turn(self):
        self.assertEqual(self.run_game(["1", "Ada", "9", "shift", "", "0", "y", "5"]), 0)
        self.assertEqual(save_system.list_save_slots(), ["shift"])
        self.assertEqual(save_system.load_game("shift")[1].turn_count, 1)
        self.assertEqual(self.run_game(["2", "1", "0", "y", "5"]), 0)
        self.assertEqual(save_system.load_game("shift")[1].turn_count, 1)
        self.assertIn("Welcome back, Ada!", self.output.getvalue())

    def test_declined_delete_and_overwrite_leave_slot_unchanged(self):
        save_system.save_game(Player("Original"), GameState(), "default")
        self.run_game(["4", "1", "n", "", "1", "New", "9", "", "n", "", "0", "n", "5"])
        self.assertEqual(save_system.load_game()[0].name, "Original")
        self.assertIn("Delete canceled.", self.output.getvalue())
        self.assertIn("Save canceled.", self.output.getvalue())

    def test_bad_quest_selection_and_zero_transport_do_not_crash_or_travel(self):
        self.run_game(["1", "Ada", "q", "999", "", "2", "1", "0", "0", "y", "5"])
        player, game = save_system.load_game()
        self.assertEqual(player.current_location, "Downtown")
        self.assertEqual(player.money, 60)
        self.assertIsNone(game.active_quest)
        self.assertIn("Invalid quest selection.", self.output.getvalue())

    def test_travel_and_submit_timesheet_through_menu(self):
        player, game = Player("Ada"), GameState()
        player.money = -5
        player.add_billable_hours(2)
        save_system.save_game(player, game, "work")
        neighbors = caseworker.MILWAUKEE_MAP["Downtown"]["neighbors"]
        destination = str(neighbors.index("The Center") + 1)
        transport = str(list(caseworker.TravelCost.MODES).index("Walking") + 1)
        self.run_game(["2", "1", "2", destination, transport, "", "7", "", "0", "y", "5"])
        loaded, _ = save_system.load_game("work")
        self.assertEqual(loaded.current_location, "The Center")
        self.assertEqual(loaded.money, 25)
        self.assertEqual(loaded.billable_hours, 0)

    def test_loaded_economy_sets_real_menu_price(self):
        player, game = Player("Ada"), GameState()
        game.global_economy_modifier["Gentrification_Meter"] = 1.5
        save_system.save_game(player, game, "prices")
        landmarks = caseworker.MILWAUKEE_MAP["Downtown"]["landmark"]
        library = str(landmarks.index("Central Library") + 1)
        self.run_game(["2", "1", "3", library, "1", "", "0", "y", "5"])
        loaded, _ = save_system.load_game("prices")
        self.assertTrue(loaded.has_item("Ancient Coffee"))
        self.assertEqual(loaded.money, 52.50)

    def test_source_entrypoint_eof_does_not_create_save_directory(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "caseworker.py"), "--fast"],
            cwd=self.home, input="1\n", text=True, encoding="utf-8", capture_output=True,
            env={**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home), "PYTHONUTF8": "1"},
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Input closed.", result.stdout)
        self.assertFalse(self.save_dir.exists())


if __name__ == "__main__":
    unittest.main()
