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
from actors import Player, Parrot, body_obstacle
from scene import Scene


class LevelTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / 'scene.json').read_text(encoding='utf-8'))
        self.level = LevelOne(self.data['maze'])

    def test_both_characters_must_be_grounded_on_the_exit_pad(self):
        exit_pos, spawn = self.level.exit, self.level.spawn
        for human, human_grounded, bird, bird_grounded in (
            (exit_pos, True, spawn, True),
            (spawn, True, exit_pos, True),
            (exit_pos, True, exit_pos, False),
            (exit_pos, False, exit_pos, True),
        ):
            self.level.update(1, human, human_grounded, bird, bird_grounded)
            self.assertFalse(self.level.complete)
        self.level.update(1, exit_pos, True, exit_pos, True)
        self.assertTrue(self.level.complete)
        self.level.update(10, spawn, True, spawn, True)
        self.assertEqual(self.level.elapsed, 5)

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
        self.level.update(30, self.level.exit, True, self.level.exit, True)
        self.level.reset()
        self.assertFalse(self.level.complete)
        self.assertEqual((self.level.elapsed, self.level.switches), (0, 0))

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
        self.assertAlmostEqual(bird.pos[1], 20)

    def test_inactive_parrot_holds_position_and_ignores_movement(self):
        scene = Scene(ROOT / 'scene.json')
        bird = Parrot(scene.make(self.data['parrot']), scene.collider_heights)
        idle = np.zeros(3)
        forward = np.array([1., 0., 0.])
        for altitude in (6., bird.ground_altitude):
            bird.pos[:] = self.level.spawn + (0, altitude, 0)
            start = bird.pos.copy()
            for _ in range(100):
                bird.update(.05, forward, -1, controlled=False)
            np.testing.assert_allclose(bird.pos, start)
            self.assertEqual(bird.anim.clip.name, 'parrot-flight' if altitude == 6. else 'idle')
        bird.update(.2, idle, 1)
        self.assertAlmostEqual(bird.pos[1], bird.ground_altitude + .2*bird.CLIMB_SPEED)
        bird.update(.2, idle, -1)
        self.assertAlmostEqual(bird.pos[1], bird.ground_altitude)

    def test_controlled_parrot_lands_walks_and_takes_off(self):
        scene = Scene(ROOT / 'scene.json')
        bird = Parrot(scene.make(self.data['parrot']), scene.collider_heights)
        bird.pos[:] = self.level.spawn + (0, 6, 0)
        idle = np.zeros(3)
        forward = np.array([1., 0., 0.])
        for _ in range(100):
            bird.update(.05, idle, -1)
        self.assertAlmostEqual(bird.pos[1], bird.ground_altitude)
        self.assertEqual(bird.anim.clip.name, 'idle')
        start = bird.pos.copy()
        bird.update(.05, forward)
        self.assertGreater(bird.pos[0], start[0])
        self.assertEqual(bird.anim.clip.name, 'walk')
        bird.update(.05, idle)
        self.assertEqual(bird.anim.clip.name, 'idle')
        bird.update(.05, forward, 1)
        self.assertGreater(bird.pos[1], bird.ground_altitude)
        self.assertEqual(bird.anim.clip.name, 'parrot-flight')
        bird.update(.05, idle)
        self.assertEqual(bird.anim.clip.name, 'parrot-flight')

        bird.pos[:] = [-30, 6, -44]
        for _ in range(100):
            bird.update(.05, idle, -1)
        self.assertAlmostEqual(bird.inst.aabb()[0][1], self.data['maze']['wallHeight'])
        self.assertEqual(bird.anim.clip.name, 'idle')
        bird.update(.05, forward)
        self.assertEqual(bird.anim.clip.name, 'walk')
        bird.update(.05, idle, 1)
        self.assertEqual(bird.anim.clip.name, 'parrot-flight')

    def test_character_bodies_block_each_other_at_the_same_height(self):
        scene = Scene(ROOT / 'scene.json')
        human = Player(scene.make(self.data['player']), scene.colliders)
        bird = Parrot(scene.make(self.data['parrot']), scene.collider_heights)
        human.pos[:] = self.level.spawn
        bird.pos[:] = human.pos + (2, bird.ground_altitude, 0)
        forward = np.array([1., 0., 0.])
        idle = np.zeros(3)
        clearance = human.RADIUS + bird.RADIUS
        for _ in range(12):
            human.update(.05, forward, True, body=body_obstacle(human, bird))
        self.assertAlmostEqual(bird.pos[0] - human.pos[0], clearance)
        for _ in range(12):
            bird.update(.05, -forward, body=body_obstacle(bird, human))
        self.assertAlmostEqual(bird.pos[0] - human.pos[0], clearance)

        bird.pos[1] = 6
        for _ in range(8):
            bird.update(.05, -forward, body=body_obstacle(bird, human))
        self.assertLess(bird.pos[0], human.pos[0])
        bird.pos[0] = human.pos[0]
        for _ in range(80):
            bird.update(.05, idle, -1, body=body_obstacle(bird, human))
        self.assertAlmostEqual(bird.inst.aabb()[0][1], human.inst.aabb()[1][1])
        human.jump()
        human.update(.05, idle, False, body=body_obstacle(human, bird))
        self.assertAlmostEqual(human.pos[1], 0)


if __name__ == '__main__':
    unittest.main()
