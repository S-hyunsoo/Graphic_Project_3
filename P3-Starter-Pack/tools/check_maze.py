"""Check real GLB bounds and walk the solution through the game's collision code."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from scene import Scene
from physics import push_out
from level import LevelOne


def check():
    scene = Scene(ROOT / 'scene.json')
    maze = scene.data['maze']
    walls = [instance for desc, instance in zip(scene.data['props'], scene.props)
             if desc['model'] == 'nature-kit/cliff_block_white.glb']
    assert len(walls) == 393
    bounds = [instance.aabb() for instance in walls]
    for instance, (lo, hi) in zip(walls, bounds):
        assert abs(lo[1]) < 1e-5
        assert abs(hi[1] - maze['wallHeight']) < 1e-5
        instance.matrix()  # exercise cached transforms with vector scales
    room = maze['startRoom']
    level = LevelOne(maze)
    flight_min = np.array([-np.inf, 0, -np.inf])
    flight_max = np.array([np.inf, 0, np.inf])
    level.constrain_parrot(flight_min)
    level.constrain_parrot(flight_max)
    scenery = set(scene.props) - set(walls)
    for instance in scenery:
        lo, hi = instance.aabb()
        assert (np.any(hi[[0, 2]] < flight_min[[0, 2]])
                or np.any(lo[[0, 2]] > flight_max[[0, 2]])), instance.name
    # Each corner must be inside both joining meshes, including the maze perimeter.
    for x in (room['min'][0], room['max'][0]):
        for z in (room['min'][2], room['max'][2]):
            corner = np.array([x, maze['wallHeight'] / 2, z])
            joins = sum(np.all(lo < corner) and np.all(corner < hi) for lo, hi in bounds)
            assert joins >= 2, f'Gap between start-room walls at {corner}'
    spawn = (np.array(room['min']) + room['max']) / 2
    points = [spawn, maze['entrance']]
    points += [[(x + 0.5 - maze['columns'] / 2) * maze['cellSize'], 0,
                (z + 0.5 - maze['rows'] / 2) * maze['cellSize']]
               for x, z in maze['solutionCells']]
    points += [maze['exit']]
    samples = 0
    for a, b in zip(points, points[1:]):
        a, b = np.array(a), np.array(b)
        for t in np.linspace(0, 1, 41):
            pos = a * (1 - t) + b * t
            resolved = push_out(pos.copy(), 0.35, scene.colliders)
            assert np.allclose(pos, resolved), f'Blocked solution at {pos}'
            samples += 1
    # An attempted crossing at a wall midpoint must be pushed out.
    for collider in scene.colliders:
        center = (collider[1] + collider[2]) / 2 if collider[0] == 'box' else collider[1]
        pos = np.array([center[0], 0, center[1]])
        assert not np.allclose(pos, push_out(pos.copy(), 0.35, [collider]))
    # The original scalar-scale scene remains compatible.
    town = Scene(ROOT / 'town.json')
    assert town.props
    town.props[0].matrix()
    print(f'PASS: {samples} route samples, 393 blocking walls, exterior scenery, and town compatibility')


if __name__ == '__main__':
    check()
