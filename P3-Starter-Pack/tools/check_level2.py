"""Sketch layout, rescue/latch sequence, trapping, AI and escape checks."""
import sys
import unittest
from pathlib import Path
import numpy as np
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from actors import Parrot, Player
from level2 import LevelTwo
from physics import push_out
from scene import Scene


class PuzzleTests(unittest.TestCase):
    def setUp(self):
        self.level = LevelTwo()

    def press(self, index, bird=False):
        level = self.level
        direction = np.array([0., 0., 1. if index == 1 else -1.])
        origin = level.buttons[index][0].pos - direction*1.5
        level.interact(origin, direction, bird)
        level.advance_gates(2.)

    def test_cage_can_reopen_and_reset(self):
        self.press(0)
        self.assertTrue(self.level.gates[0].opened)
        self.press(0)
        self.assertFalse(self.level.gates[0].opened)
        self.press(0)
        self.assertTrue(self.level.gates[0].opened)
        self.level.reset()
        self.assertFalse(self.level.gates[0].opened)

    def test_latch_requires_bird_on_north_side(self):
        level = self.level
        level.interact(np.array([0., 1.5, 1.5]), np.array([0., 0., -1.]), False)
        self.assertIn('바깥에서', level.hint(False))
        self.assertFalse(level.gates[1].want_open)
        self.press(1, False)
        self.assertFalse(level.gates[1].opened)
        self.press(0)
        self.press(1, True)
        self.assertTrue(level.gates[1].opened)
        self.press(1, True)
        self.assertTrue(level.gates[1].opened)

    def test_floor_lever_animates_with_door_and_resets_upright(self):
        level = self.level
        lever = level.levers[0]
        top = lever.handle.pos.copy()
        self.assertAlmostEqual(lever.base.aabb()[0][1], 0.)
        level.gates[0].toggle()
        level.advance_gates(.275)
        middle = lever.handle.pos.copy()
        self.assertLess(middle[1], top[1])
        self.assertGreater(middle[2], top[2])
        self.assertFalse(level.gates[0].opened)
        level.advance_gates(.275)
        bottom = lever.handle.pos.copy()
        self.assertLess(bottom[1], lever.pivot[1])
        self.assertTrue(level.gates[0].opened)
        self.press(0)
        np.testing.assert_allclose(lever.handle.pos, top)
        self.assertFalse(level.gates[0].opened)
        self.press(0)
        level.reset()
        np.testing.assert_allclose(lever.handle.pos, top)

    def test_rear_bar_drops_before_symmetric_doors_open(self):
        level = self.level
        door = level.gates[1]
        origin = door.pick.pos - np.array([0., 0., 1.5])
        direction = np.array([0., 0., 1.])
        level.interact(origin, direction, False)
        self.assertFalse(door.want_open)
        level.interact(origin, direction, True)
        level.advance_gates(.3)
        self.assertLess(door.bar.pos[1], 1.5)
        self.assertGreater(door.bar.pos[1], .12)
        self.assertFalse(door.opened)
        left = door.pieces[door.leaves[0][1][0]]
        right = door.pieces[door.leaves[1][1][0]]
        self.assertAlmostEqual(left.heading, 0.)
        level.advance_gates(.6)
        self.assertAlmostEqual(door.bar.pos[1], .12)
        self.assertGreater(left.heading, 0.)
        self.assertAlmostEqual(left.heading, -right.heading)
        self.assertAlmostEqual(left.pos[0], -right.pos[0])
        self.assertAlmostEqual(left.pos[2], right.pos[2])
        level.advance_gates(.5)
        self.assertTrue(door.opened)
        level.reset()
        np.testing.assert_allclose(door.bar.pos, (0, 1.5, -.36))
        self.assertAlmostEqual(left.heading, 0.)
        self.assertFalse(door.opened)

    def test_reach_and_wall_occlusion(self):
        level = self.level
        button = level.buttons[0][0].pos
        direction = np.array([0., 0., -1.])
        self.assertIsNone(level.interaction_target(button-direction*4, direction, False))
        self.assertEqual(level.interaction_target(button-direction*1.5, direction, False), 0)
        self.assertIsNone(level.interaction_target(button+direction*1.5, -direction, False))

    def test_window_passes_bird_but_blocks_ground_path(self):
        level = self.level
        scene = Scene(ROOT / 'level2.json')
        bird = Parrot(scene.make(scene.data['parrot']), level.collider_heights())
        human = Player(scene.make(scene.data['player']), level.ground_colliders)
        bird.pos[:] = (2.1, 2.65, 1.5)
        human.pos[:] = (2.1, 0., 1.5)
        move = np.array([0., 0., -1.])
        for _ in range(14):
            bird.update(.05, move)
            human.update(.05, move, True)
        self.assertLess(bird.pos[2], -.5)
        self.assertGreater(human.pos[2], .5)
        bird.pos[:] = (-8.5, 2, -10)
        for _ in range(80):
            bird.update(.05, np.zeros(3), 1)
        self.assertLess(bird.pos[1] + bird.height_offsets[1], 4.51)

    def test_cage_bars_block_movement_but_allow_sight(self):
        level = self.level
        start, end = np.array([4., 1., -8.]), np.array([6., 1., -8.])
        # Use points directly across the prison bars, away from corridor wall.
        self.assertTrue(level.line_clear(start, end, level.sight_bounds()))
        self.assertFalse(level.line_clear(start, end, level.blocker_bounds()))
        point = np.array([5., 0., -8.])
        self.assertFalse(np.allclose(point, push_out(point.copy(), .4, level.ground_colliders)))

    def test_zombie_attempts_attack_through_bars_without_crossing(self):
        level = self.level
        zombie = level.zombies[4]
        zombie.pos[:] = (3., 0., -8.)
        human = np.array([5.5, 0., -8.])
        bird = np.array([0., 20., 10.])
        attacked = False
        for _ in range(100):
            zombie.update(.05, human, bird, level)
            attacked |= zombie.instance.animator.clip.name.startswith('attack-melee')
            self.assertLessEqual(zombie.pos[0], 5.-.06-zombie.RADIUS+1e-6)
            self.assertFalse(level.failed)
        self.assertTrue(attacked)
        self.assertEqual(zombie.target, 'human')

    def test_zombies_cannot_overlap_in_a_crowd_or_cross_at_speed(self):
        level = self.level
        for i, zombie in enumerate(level.zombies):
            zombie.pos[:] = (-6.+i*2., 0., 6.)
        for _ in range(60):
            for zombie in level.zombies:
                delta = np.array([0., 0., 6.])-zombie.pos
                length = np.linalg.norm(delta)
                if length:
                    level.move_zombie(zombie, delta/length*min(.35, length))
            for i, a in enumerate(level.zombies):
                for b in level.zombies[i+1:]:
                    self.assertGreaterEqual(np.linalg.norm(a.pos-b.pos), a.RADIUS+b.RADIUS-1e-6)
        a, b = level.zombies[:2]
        a.pos[:] = (-9., 0., 10.)
        b.pos[:] = (-7., 0., 10.)
        level.move_zombie(a, np.array([5., 0., 0.]))
        self.assertLessEqual(a.pos[0], b.pos[0]-a.RADIUS-b.RADIUS+1e-6)
        b.pos[:] = (-11.4, 0., 10.)
        a.pos[:] = (-10.5, 0., 10.)
        level.move_zombie(a, np.array([-3., 0., 0.]))
        self.assertGreaterEqual(a.pos[0]-b.pos[0], a.RADIUS+b.RADIUS-1e-6)

    def test_detection_range_is_eight_metres(self):
        zombie = self.level.zombies[4]
        zombie.pos[:] = (0., 0., 6.)
        bird = np.array([0., 30., 6.])
        zombie.update(.01, np.array([9., 0., 6.]), bird, self.level)
        self.assertIsNone(zombie.target)
        zombie.update(.01, np.array([7., 0., 6.]), bird, self.level)
        self.assertEqual(zombie.target, 'human')

    def test_seven_spawns_and_trapping_routes(self):
        level = self.level
        self.assertEqual(len(level.zombies), 7)
        start, end = np.array([8.5, 0., -5.]), np.array([0., 0., 5.])
        self.assertEqual(level.route(start, end), [])
        self.press(2)
        self.assertTrue(level.route(start, end))
        self.press(2)
        self.assertEqual(level.route(start, end), [])
        for z, spawn in zip(level.zombies, level.ZOMBIE_SPAWNS):
            np.testing.assert_allclose(z.pos, spawn)

    def test_zombie_prioritizes_human_and_attacks_with_delay(self):
        level = self.level
        zombie = level.zombies[0]
        zombie.pos[:] = (0, 0, 6)
        human, bird = np.array([2., 0., 6.]), np.array([-2., 1., 6.])
        zombie.update(.01, human, bird, level)
        self.assertEqual(zombie.target, 'human')
        zombie.pos[:] = (0, 0, 6)
        human[:] = (.5, 0, 6)
        bird[:] = (0, 4, 6)
        zombie.update(.1, human, bird, level)
        self.assertEqual(zombie.instance.animator.clip.name, 'attack-melee-right')
        self.assertFalse(zombie.instance.animator.loop)
        self.assertFalse(level.failed)
        human[:] = (8, 0, 8)
        zombie.update(.6, human, bird, level)
        self.assertFalse(level.failed)
        human[:] = zombie.pos + (.5, 0, 0)
        zombie.update(.1, human, bird, level)
        self.assertEqual(zombie.instance.animator.clip.name, 'attack-melee-left')
        zombie.update(.6, human, bird, level)
        self.assertTrue(level.failed)
        level.reset()
        self.assertFalse(level.failed)

    def test_both_characters_must_land_at_exit(self):
        level = self.level
        self.press(0)
        self.press(1, True)
        # Isolate completion rules from the independently tested enemies.
        level.zombies = []
        human, bird = np.array([0., 0., -21.]), np.array([.5, 0., -21.])
        level.update(.05, human, True, bird, False)
        self.assertFalse(level.complete)
        level.update(.05, human, True, bird, True)
        self.assertTrue(level.complete)

    def test_exit_joins_prisons_with_open_central_passage(self):
        bounds = list(self.level.blocker_bounds())
        for side in (-1, 1):
            for z in (-16.1, -16.5, -17.9):
                start = np.array([side*5.5, 1., z])
                end = np.array([side*6.5, 1., z])
                self.assertFalse(self.level.line_clear(start, end, bounds))
        self.assertTrue(self.level.line_clear(np.array([0., 1., -15.]),
                                              np.array([0., 1., -21.]), bounds))


if __name__ == '__main__':
    unittest.main()
