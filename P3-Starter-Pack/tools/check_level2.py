"""Verify the level 2 button sequence and collision states without a window."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from level2 import LevelTwo
from physics import push_out


class PuzzleTests(unittest.TestCase):
    def test_zombie_patrols_tracks_the_first_target_and_loses_it(self):
        level = LevelTwo()
        zombie = level.zombie
        far = np.array([-7., 0., 0.])
        high = zombie.pos + np.array([0., 9., 0.])
        start = zombie.pos.copy()
        level.update(.1, far, True, high, False)
        self.assertIsNone(zombie.target)
        self.assertGreater(np.linalg.norm(zombie.pos - start), 0)

        bird = zombie.pos + np.array([0., 1., -3.])
        level.update(.1, far, True, bird, False)
        self.assertEqual(zombie.target, 'parrot')
        human = zombie.pos + np.array([1., 0., 0.])
        level.update(.1, human, True, bird, False)
        self.assertEqual(zombie.target, 'parrot')
        level.update(.1, human, True, high, False)
        self.assertIsNone(zombie.target)
        level.update(.1, human, True, high, False)
        self.assertEqual(zombie.target, 'human')

        level.reset()
        self.assertIsNone(zombie.target)
        np.testing.assert_allclose(zombie.pos, zombie.PATROL[0])

    def test_zombie_can_follow_through_an_open_door(self):
        level = LevelTwo()
        zombie = level.zombie
        zombie.pos[:] = (5.2, 0, 1.6)
        human = np.array([1.5, 0., 0.])
        high = np.array([2., 19., 0.])
        level.update(.05, human, True, high, False)
        self.assertIsNone(zombie.target)
        level.gates[1].progress = 1.0
        for _ in range(60):
            level.update(.05, human, True, high, False)
        self.assertEqual(zombie.target, 'human')
        self.assertLess(zombie.pos[0], zombie.DOOR_X)

    def test_zombie_patrols_near_where_it_lost_the_target(self):
        level = LevelTwo()
        zombie = level.zombie
        level.gates[1].progress = 1.0
        zombie.pos[:] = (-8.8, 0, 5.1)
        near = np.array([-7.5, 0., 4.])
        far = np.array([10., 0., 0.])
        high = np.array([2., 19., 0.])
        level.update(.05, near, True, high, False)
        self.assertEqual(zombie.target, 'human')

        anchor = zombie.pos.copy()
        travelled = 0.0
        for _ in range(240):
            before = zombie.pos.copy()
            level.update(.05, far, True, high, False)
            self.assertIsNone(zombie.target)
            self.assertLessEqual(np.linalg.norm(zombie.pos - anchor), zombie.LOCAL_PATROL_RADIUS + 1e-8)
            self.assertGreaterEqual(zombie.pos[0], -9.4 - 1e-8)
            self.assertLessEqual(zombie.pos[2], 5.4 + 1e-8)
            travelled += np.linalg.norm(zombie.pos - before)
        self.assertGreater(travelled, 5.0)

    def test_buttons_respect_roles_reach_and_gate_opening(self):
        level = LevelTwo()
        east = np.array([1., 0., 0.])
        low = level.buttons[0][0].pos - 2 * east
        high = level.buttons[1][0].pos - 2 * east
        cage, door = level.gates

        level.interact(high, east, True)
        level.interact(low - 2 * east, east, False)
        self.assertIsNone(cage.progress)
        self.assertIsNone(door.progress)
        level.interact(low, east, False)
        self.assertFalse(level.advance_gates(.25))
        self.assertFalse(level.can_switch)
        self.assertTrue(level.advance_gates(.5))
        self.assertTrue(level.can_switch)
        level.interact(high, east, False)
        self.assertIsNone(door.progress)

        doorway = np.array([3.5, 0., 0.])

        def resolve_doorway():
            walls = [collider for collider, bottom, _ in level.collider_heights() if bottom <= .01]
            return push_out(doorway.copy(), .35, walls)

        level.interact(high, east, True)
        level.advance_gates(.25)
        self.assertFalse(np.allclose(resolve_doorway(), doorway))
        level.advance_gates(.5)
        np.testing.assert_allclose(resolve_doorway(), doorway)

        human = np.array([8.0, 0., 0.])
        parrot = np.array([9.0, 0., 0.])
        far = np.array([6.5, 0., 0.])
        for human_pos, human_grounded, parrot_pos, parrot_grounded in (
            (human, True, far, True),
            (far, True, parrot, True),
            (human, True, parrot, False),
            (human, False, parrot, True),
        ):
            level.update(.05, human_pos, human_grounded, parrot_pos, parrot_grounded)
            self.assertFalse(level.complete)
        level.update(.05, human, True, parrot, True)
        self.assertTrue(level.complete)
        level.reset()
        level.update(.05, human, True, parrot, True)
        self.assertFalse(level.complete)
        self.assertFalse(level.can_switch)
        self.assertFalse(np.allclose(resolve_doorway(), doorway))


if __name__ == '__main__':
    unittest.main()
