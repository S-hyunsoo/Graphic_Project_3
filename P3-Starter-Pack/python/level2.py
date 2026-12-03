"""Level 2 prototype: free the parrot and use it to open the exit."""

import numpy as np

from actors import heading_of, turn_toward
from physics import push_out, ray_aabb
from scene import BoxModel, Instance, PlaneModel, SphereModel, load_model, srgb_hex_to_linear


class Gate:
    OPEN_TIME = 0.55

    def __init__(self, pieces, bounds, lift):
        self.pieces = pieces
        self.closed_positions = [piece.pos.copy() for piece in pieces]
        self.bounds = bounds
        self.lift = lift
        self.reset()

    @property
    def opened(self):
        return self.progress == 1.0

    def reset(self):
        self.progress = None
        for piece, closed in zip(self.pieces, self.closed_positions):
            piece.pos[:] = closed

    def update(self, dt):
        if self.progress is None or self.opened:
            return False
        self.progress = min(1.0, self.progress + dt / self.OPEN_TIME)
        eased = self.progress ** 2 * (3 - 2 * self.progress)
        for piece, closed in zip(self.pieces, self.closed_positions):
            piece.pos[1] = closed[1] + self.lift * eased
        return self.opened


class Zombie:
    DETECT_RANGE = 5.5
    LOSE_RANGE = 7.0
    PATROL_SPEED = 1.15
    CHASE_SPEED = 1.9
    STOP_DISTANCE = 0.95
    RADIUS = 0.40
    LOCAL_PATROL_RADIUS = 2.2
    DOOR_X = 3.5
    PATROL = ((8.5, 0, 3.8), (5.4, 0, 2.7), (5.6, 0, -2.8),
              (10.1, 0, -3.7), (10.7, 0, 2.6))

    def __init__(self):
        model = load_model('mini-characters/character-zombie.glb')
        self.instance = Instance(model, s=2.2, clip='idle')
        self.reset()

    @property
    def pos(self):
        return self.instance.pos

    def reset(self):
        self.pos[:] = self.PATROL[0]
        self.instance.heading = heading_of(np.subtract(self.PATROL[1], self.PATROL[0]))
        self.patrol = self.PATROL
        self.waypoint = 1
        self.target = None
        self.instance.animator.play('idle', fade=0.0, restart=True)

    def start_local_patrol(self, colliders):
        center = self.pos.copy()
        points = []
        for direction in ((1, 0, 0), (0, 0, 1), (-1, 0, 0), (0, 0, -1)):
            for radius in (self.LOCAL_PATROL_RADIUS, self.LOCAL_PATROL_RADIUS / 2):
                offset = np.array(direction) * radius
                samples = [center + offset * fraction for fraction in np.linspace(0.125, 1, 8)]
                if all(np.allclose(push_out(pos.copy(), self.RADIUS, colliders), pos,
                                   rtol=0, atol=1e-8) for pos in samples):
                    # Return through the center before visiting the next point.
                    points.extend((samples[-1], center))
                    break
        self.patrol = points or [center]
        self.waypoint = 0

    def update(self, dt, human, parrot, colliders, door_open):
        candidates = {'human': human, 'parrot': parrot}
        center = self.pos + (0, 0.75, 0)
        distances = {name: np.linalg.norm(pos - center) for name, pos in candidates.items()
                     if door_open or pos[0] > self.DOOR_X}
        if self.target is None:
            nearest = min(distances, key=distances.get, default=None)
            if nearest is not None and distances[nearest] <= self.DETECT_RANGE:
                self.target = nearest
        elif distances.get(self.target, np.inf) > self.LOSE_RANGE:
            self.target = None
            self.start_local_patrol(colliders)

        if self.target is None:
            destination = np.asarray(self.patrol[self.waypoint])
            if np.linalg.norm(destination - self.pos) < 0.03:
                self.waypoint = (self.waypoint + 1) % len(self.patrol)
                destination = np.asarray(self.patrol[self.waypoint])
            speed, stop = self.PATROL_SPEED, 0.0
        else:
            destination = candidates[self.target].copy()
            destination[1] = 0
            speed, stop = self.CHASE_SPEED, self.STOP_DISTANCE
            if door_open:
                # Line up with the opening before crossing the dividing wall.
                west, east = self.DOOR_X - 0.8, self.DOOR_X + 0.8
                if destination[0] < west and self.pos[0] > west:
                    destination[:] = (west, 0, 0)
                    stop = 0.0
                elif destination[0] > east and self.pos[0] < east:
                    destination[:] = (east, 0, 0)
                    stop = 0.0

        delta = destination - self.pos
        length = np.linalg.norm(delta)
        before = self.pos.copy()
        if length > stop:
            self.pos[:] += delta * (min(speed * dt, length - stop) / length)
            push_out(self.pos, self.RADIUS, colliders)
            self.instance.heading = turn_toward(self.instance.heading, heading_of(delta), 6.0, dt)
        moved = np.linalg.norm(self.pos - before) > 1e-6
        self.instance.animator.play('walk' if moved else 'idle', fade=0.12)
        self.instance.animator.speed = 1.25 if self.target is not None and moved else 1.0
        self.instance.animator.update(dt)


class LevelTwo:
    REACH = 2.6
    GOAL_CENTER = (8.5, 0.0)
    GOAL_SIZE = 2.5

    def __init__(self):
        wall = BoxModel(srgb_hex_to_linear('#556d77'))
        metal = BoxModel(srgb_hex_to_linear('#304450'))
        door = BoxModel(srgb_hex_to_linear('#7696a0'))
        locked = SphereModel(0.26, srgb_hex_to_linear('#f5a849'))
        used = SphereModel(0.26, srgb_hex_to_linear('#69db91'))
        self.fixed = []
        self.solid_bounds = []

        def box(model, pos, size):
            return Instance(model, pos, s=size)

        def solid(model, pos, size):
            part = box(model, pos, size)
            self.fixed.append(part)
            self.solid_bounds.append(part.aabb())

        for z in (-6, 6):
            solid(wall, (1, 2.3, z), (22.4, 4.6, 0.4))
        for x in (-10, 12):
            solid(wall, (x, 2.3, 0), (0.4, 4.6, 12))
        for z in (-3.75, 3.75):
            solid(wall, (3.5, 3.35, z), (0.56, 6.7, 4.9))
        solid(wall, (3.5, 4.85, 0), (0.56, 3.7, 2.6))

        # A single collider per side keeps the gaps between the bars decorative.
        for x in (-5.3, -2.7):
            for z in np.linspace(-4.0, -1.4, 6):
                self.fixed.append(box(metal, (x, 1.25, z), (0.12, 2.5, 0.12)))
            self.solid_bounds.append(box(metal, (x, 1.25, -2.7), (0.12, 2.5, 2.6)).aabb())
        for x in np.linspace(-5.04, -2.96, 5):
            self.fixed.append(box(metal, (x, 1.25, -4.0), (0.12, 2.5, 0.12)))
        self.solid_bounds.append(box(metal, (-4, 1.25, -4.0), (2.6, 2.5, 0.12)).aabb())
        solid(metal, (-4, 2.54, -2.7), (2.75, 0.12, 2.75))
        front = [box(door, (x, 1.25, -1.4), (0.12, 2.5, 0.12))
                 for x in np.linspace(-5.04, -2.96, 5)]
        front.append(box(door, (-4, 1.3, -1.4), (2.48, 0.14, 0.16)))
        cage_bounds = box(door, (-4, 1.25, -1.4), (2.6, 2.5, 0.16)).aabb()
        exit_door = box(door, (3.5, 1.5, 0), (0.38, 3, 2.6))
        self.gates = (Gate(front, cage_bounds, 2.65), Gate([exit_door], exit_door.aabb(), 3.08))

        solid(metal, (-4.85, 0.72, 0.15), (0.38, 1.44, 0.46))
        self.fixed.append(box(metal, (-4.94, 1.43, 0.15), (0.22, 0.70, 0.70)))
        self.fixed.append(box(metal, (3.16, 5.5, 1.5), (0.20, 0.72, 0.72)))
        button_positions = ((-5.12, 1.43, 0.15), (2.99, 5.5, 1.5))
        self.buttons = [(box(locked, pos, (0.46, 1, 1)), box(used, pos, (0.46, 1, 1)))
                        for pos in button_positions]
        goal = PlaneModel(self.GOAL_SIZE, srgb_hex_to_linear('#f4bc4c'))
        x, z = self.GOAL_CENTER
        self.fixed.append(Instance(goal, (x, 0.015, z)))
        self.zombie = Zombie()
        self.reset()

    def reset(self):
        self.complete = False
        self.elapsed = 0.0
        self.switches = 0
        for gate in self.gates:
            gate.reset()
        self.zombie.reset()

    @property
    def can_switch(self):
        return self.gates[0].opened

    def hint(self, bird):
        if not self.can_switch:
            if self.gates[0].progress is not None:
                return '새장이 열리는 중입니다'
            return '사람으로 새장 옆 버튼을 누르세요'
        if not self.gates[1].opened:
            if self.gates[1].progress is not None:
                return '문이 열리는 중입니다'
            if bird:
                return '높이 날아오른 뒤 벽의 버튼을 누르세요'
            return 'Alt로 앵무새로 바꿔 높은 버튼을 누르세요'
        if bird:
            return '발판 위에서 Alt로 전환하면 앵무새가 착지합니다'
        return '사람과 앵무새 모두 노란 발판에 도착하세요'

    def objects(self):
        for part in self.fixed:
            yield part
        yield self.zombie.instance
        for gate, (locked, used) in zip(self.gates, self.buttons):
            yield from gate.pieces
            yield locked if gate.progress is None else used

    def blocker_bounds(self):
        yield from self.solid_bounds
        for gate in self.gates:
            if not gate.opened:
                yield gate.bounds

    def collider_heights(self):
        return [(('box', lo[[0, 2]], hi[[0, 2]], hi[1] - lo[1]), lo[1], hi[1])
                for lo, hi in self.blocker_bounds()]

    def interaction_target(self, origin, direction, bird):
        index = int(bird)
        if self.complete or self.gates[index].progress is not None or (bird and not self.can_switch):
            return None
        if direction[0] <= 0:  # The buttons face the entrance.
            return None
        distance = ray_aabb(origin, direction, *self.buttons[index][0].aabb())
        if distance is None or not 0 < distance <= self.REACH:
            return None
        for lo, hi in self.blocker_bounds():
            obstacle = ray_aabb(origin, direction, lo, hi)
            if obstacle is not None and 0 < obstacle < distance:
                return None
        return index

    def interact(self, origin, direction, bird):
        target = self.interaction_target(origin, direction, bird)
        if target is not None:
            self.gates[target].progress = 0.0

    def advance_gates(self, dt):
        cage_changed, exit_changed = (gate.update(dt) for gate in self.gates)
        return cage_changed or exit_changed

    @staticmethod
    def constrain_human(pos):
        pos[0] = np.clip(pos[0], -9.45, 11.45)
        pos[2] = np.clip(pos[2], -5.45, 5.45)

    @staticmethod
    def constrain_parrot(pos):
        pos[0] = np.clip(pos[0], -9.2, 11.2)
        pos[2] = np.clip(pos[2], -5.2, 5.2)

    def on_goal(self, pos):
        x, z = self.GOAL_CENTER
        half = self.GOAL_SIZE / 2
        return abs(pos[0] - x) <= half and abs(pos[2] - z) <= half

    def update(self, dt, human_pos, human_grounded, parrot_pos, parrot_grounded):
        if self.complete:
            return
        self.elapsed += dt
        colliders = [collider for collider, bottom, _ in self.collider_heights() if bottom <= .01]
        self.zombie.update(dt, human_pos, parrot_pos, colliders, self.gates[1].opened)
        self.complete = (self.gates[1].opened
                         and human_grounded and self.on_goal(human_pos)
                         and parrot_grounded and self.on_goal(parrot_pos))
