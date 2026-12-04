"""Death animation and landing flow without a display or audio device."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from main import Game


class DeathTests(unittest.TestCase):
    def setUp(self):
        renderer = SimpleNamespace(upload=lambda model: None, set_environment=lambda sun: None)
        with patch('main.Sound'):
            self.game = Game(hud=object(), renderer=renderer, level_number=2)

    def kill(self, victim):
        self.game.puzzle.failed = True
        self.game.puzzle.victim = victim
        self.game.update(.05, np.zeros(3))

    def finish(self):
        for _ in range(120):
            self.game.update(.05, np.ones(3), vertical=1)

    def test_human_dies_once_then_menu_and_reset(self):
        game = self.game
        game.active_actor = game.parrot
        self.kill('human')
        self.assertIs(game.death_actor, game.player)
        self.assertEqual(game.player.anim.clip.name, 'die')
        self.assertFalse(game.player.anim.loop)
        self.assertIsNone(game.overlay_page(None))
        game.switch_character()
        self.assertIs(game.active_actor, game.parrot)
        self.finish()
        self.assertTrue(game.player.anim.finished)
        self.assertEqual(game.overlay_page(None), 'game_over')
        time = game.player.anim.time
        game.update(.5, np.zeros(3))
        self.assertEqual(game.player.anim.time, time)
        game.reset()
        self.assertFalse(game.dying)
        self.assertIsNone(game.death_actor)
        self.assertIsNone(game.death_cam)
        self.assertFalse(game.death_ready)

    def test_bird_static_lands_on_flat_ground(self):
        game = self.game
        for x, z, floor in ((0., -6., 0.), (4., -17., 0.)):
            with self.subTest(x=x, z=z):
                game.reset()
                game.parrot.pos[:] = (x, 3., z)
                self.kill('parrot')
                self.assertEqual(game.parrot.anim.clip.name, 'static')
                self.assertLess(game.parrot.pos[1], 3.)
                self.assertFalse(game.death_ready)
                self.finish()
                self.assertTrue(game.death_ready)
                self.assertAlmostEqual(game.parrot.inst.aabb()[0][1], floor)
                self.assertEqual(game.parrot.anim.clip.name, 'static')

    def test_focus_pause_freezes_death_sequence(self):
        self.kill('human')
        game = self.game
        elapsed = game.death_elapsed
        game.paused = True
        game.update(1., np.zeros(3))
        self.assertEqual(game.death_elapsed, elapsed)


if __name__ == '__main__':
    unittest.main()
