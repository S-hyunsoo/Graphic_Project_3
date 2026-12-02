"""Level rules and character integration checks; no display required."""
import json
import sys
import unittest
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from level import LevelOne
from actors import Player, Parrot
from scene import Scene


class LevelTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / 'scene.json').read_text(encoding='utf-8'))
        self.level = LevelOne(self.data['maze'])

    def test_only_grounded_active_human_can_finish(self):
        self.level.update(1, self.level.exit, True, True)
        self.assertFalse(self.level.complete)
        self.level.update(1, self.level.exit, False, False)
        self.assertFalse(self.level.complete)
        self.level.update(1, self.level.spawn, False, True)
        self.assertFalse(self.level.complete)
        self.level.update(1, self.level.exit, False, True)
        self.assertTrue(self.level.complete)
        self.level.update(10, self.level.spawn, False, True)
        self.assertEqual(self.level.elapsed, 4)

    def test_entry_and_outer_shortcuts_are_blocked(self):
        pos = self.level.spawn.copy()
        pos[0] = -100
        self.level.constrain_human(pos)
        self.assertGreater(pos[0], self.level.start_room['min'][0])
        self.assertLess(pos[0], -self.level.half_x)
        pos[:] = [100, 0, -100]
        self.level.constrain_human(pos)
        self.assertLess(pos[0], self.level.half_x)
        self.assertGreater(pos[2], -self.level.half_z)
        pos[:] = self.level.exit
        self.level.constrain_human(pos)
        np.testing.assert_allclose(pos, self.level.exit)

    def test_restart_clears_progress(self):
        self.level.switches = 8
        self.level.update(30, self.level.exit, False, True)
        self.level.reset()
        self.assertFalse(self.level.complete)
        self.assertEqual((self.level.elapsed, self.level.switches), (0, 0))

    def test_switch_hint_appears_once_at_first_junction_and_fades(self):
        junction = self.data['maze']['switchHint']
        self.level.update(1, self.level.spawn, False, True)
        self.level.update(1, junction, True, True)
        self.assertEqual(self.level.switch_hint_opacity, 0)
        self.level.update(1, junction, False, True)
        self.assertEqual(self.level.switch_hint_opacity, 1)
        self.level.update(2.5, self.level.spawn, False, True)
        self.assertEqual(self.level.switch_hint_opacity, 1)
        self.level.update(.5, self.level.spawn, False, True)
        self.assertAlmostEqual(self.level.switch_hint_opacity, .5)
        self.level.update(.5, junction, False, True)
        self.assertEqual(self.level.switch_hint_opacity, 0)
        self.level.reset()
        self.assertEqual(self.level.switch_hint_opacity, 0)
        self.level.update(1, junction, False, True)
        self.assertEqual(self.level.switch_hint_opacity, 1)

    def test_tutorial_advances_in_order_for_each_character(self):
        for bird, steps in ((False, ('move', 'jump', 'sprint')), (True, ('move', 'ascend', 'descend'))):
            self.assertEqual(self.level.tutorial_hint(bird), ('move', 1.0))
            self.level.record_tutorial_action(bird, steps[-1])
            self.level.update(.5, self.level.spawn, bird, True)
            self.assertEqual(self.level.tutorial_hint(bird), ('move', 1.0))
            for step in steps:
                self.assertEqual(self.level.tutorial_hint(bird), (step, 1.0))
                self.level.record_tutorial_action(bird, step)
                self.level.update(.2, self.level.spawn, bird, True)
                action, opacity = self.level.tutorial_hint(bird)
                self.assertEqual(action, step)
                self.assertAlmostEqual(opacity, .5)
                self.level.update(.21, self.level.spawn, bird, True)
            self.assertEqual(self.level.tutorial_hint(bird), (None, 0.0))
        self.level.reset()
        self.assertEqual(self.level.tutorial_hint(False), ('move', 1.0))
        self.assertEqual(self.level.tutorial_hint(True), ('move', 1.0))

    def test_parrot_flies_over_wall_but_human_cannot(self):
        scene = Scene(ROOT / 'scene.json')
        human = Player(scene.make(self.data['player']), scene.colliders)
        bird = Parrot(scene.make(self.data['parrot']), scene.collider_heights)
        # The top boundary at x=-30 has a continuous cliff wall.
        human.pos[:] = [-30, 0, -42]
        bird.pos[:] = [-30, 6, -42]
        move = np.array([0., 0., -1.])
        for _ in range(30):
            human.update(.05, move, True)
            bird.update(.05, move)
        self.assertGreater(human.pos[2], -44)
        self.assertLess(bird.pos[2], -44)
        # Descent over a cliff stops above its top instead of entering it.
        bird.pos[:] = [-30, 6, -44]
        for _ in range(60):
            bird.update(.05, np.zeros(3), -1)
        self.assertGreater(bird.pos[1], 3.5)
        for _ in range(200):
            bird.update(.05, np.zeros(3), 1)
        self.assertAlmostEqual(bird.pos[1], 30)


if __name__ == '__main__':
    unittest.main()
