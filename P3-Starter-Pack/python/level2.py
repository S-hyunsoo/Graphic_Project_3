"""Sketch-based level 2: rescue, rear latch, zombie luring and escape."""
import heapq
import numpy as np

from actors import heading_of, turn_toward
from camera import rotate_y
from physics import push_out, ray_aabb
from scene import BoxModel, Instance, PlaneModel, SphereModel, load_model, srgb_hex_to_linear


class Gate:
    OPEN_TIME = 0.55

    def __init__(self, pieces, bounds, lift):
        self.pieces, self.bounds, self.lift = pieces, bounds, lift
        self.closed_positions = [p.pos.copy() for p in pieces]
        self.reset()

    @property
    def opened(self):
        return self.progress == 1.0 and self.want_open

    @property
    def moving(self):
        return self.progress != float(self.want_open)

    def reset(self):
        self.progress, self.want_open = 0.0, False
        for p, closed in zip(self.pieces, self.closed_positions):
            p.pos[:] = closed

    def toggle(self):
        self.want_open = not self.want_open

    def update(self, dt):
        was_open = self.opened
        step = dt / self.OPEN_TIME
        self.progress = (min(1., self.progress + step) if self.want_open
                         else max(0., self.progress - step))
        eased = self.progress ** 2 * (3 - 2 * self.progress)
        for p, closed in zip(self.pieces, self.closed_positions):
            p.pos[1] = closed[1] + self.lift * eased
        return was_open != self.opened


class LeverArm(Instance):
    """A box whose long Y axis rotates around the lever's X hinge."""
    tilt = 0.

    def matrix(self):
        # Rotate before applying the nonuniform box scale.
        c, s = np.cos(self.tilt), np.sin(self.tilt)
        matrix = np.array([[1., 0., 0., self.pos[0]],
                           [0., c, -s, self.pos[1]],
                           [0., s, c, self.pos[2]],
                           [0., 0., 0., 1.]])
        return matrix @ np.diag([*self.scale, 1.])


class DoubleDoor(Gate):
    OPEN_TIME = 1.3
    DROP_TIME = .65

    def __init__(self, metal):
        wood = BoxModel(srgb_hex_to_linear('#70452e'))
        trim = BoxModel(srgb_hex_to_linear('#a77447'))
        brass = BoxModel(srgb_hex_to_linear('#d4a64c'))
        pieces = []
        self.leaves = []
        for side in (-1, 1):
            group = []
            def add(model, pos, size):
                group.append(len(pieces))
                pieces.append(Instance(model, pos, s=size))
            center = side*.7
            add(wood, (center, 1.55, 0), (1.37, 3.08, .24))
            # Mirrored plank seams and raised frame on both faces.
            for face in (-1, 1):
                for x in (center-.53, center+.53):
                    add(trim, (x, 1.55, face*.15), (.1, 2.9, .08))
                for y in (.16, 1.03, 2.07, 2.94):
                    add(trim, (center, y, face*.15), (1.16, .1, .08))
                for offset in (-.22, .22):
                    add(metal, (center+offset, 1.55, face*.125), (.018, 2.76, .016))
            # Two handles frame the middle seam on the player-facing side.
            x = side*.19
            add(metal, (x, 1.45, .17), (.19, .46, .08))
            for y in (1.31, 1.59):
                add(brass, (x, y, .25), (.1, .08, .16))
            add(brass, (x, 1.45, .34), (.08, .36, .08))
            # Rear brackets hold the horizontal wooden locking bar.
            for y in (1.32, 1.68):
                add(metal, (side*.92, y, -.31), (.16, .08, .38))
            add(metal, (side*.92, 1.5, -.49), (.16, .4, .08))
            self.leaves.append((side, group))
        self.bar = Instance(trim, (0, 1.5, -.36), s=(2.45, .22, .22))
        pieces.append(self.bar)
        self.pick = Instance(metal, (0, 1.5, -.4), s=(2.5, .42, .4))
        super().__init__(pieces, (np.array([-1.4, 0., -.2]), np.array([1.4, 3.1, .2])), 0.)

    def reset(self):
        super().reset()
        for piece in self.pieces:
            piece.heading = 0.

    def toggle(self):
        # The removed bar remains on the floor; this door opens only once.
        self.want_open = True

    def update(self, dt):
        if not self.want_open or self.opened:
            return False
        self.progress = min(1., self.progress + dt/self.OPEN_TIME)
        elapsed = self.progress*self.OPEN_TIME
        pull = min(1., elapsed/.2)
        fall = max(0., elapsed-.12)
        self.bar.pos[:] = (0., max(.12, 1.5-4.9*fall*fall), -.36-.5*pull)
        self.bar.heading = .18*min(1., fall/.53)
        opening = np.clip((elapsed-self.DROP_TIME)/(self.OPEN_TIME-self.DROP_TIME), 0., 1.)
        eased = opening*opening*(3-2*opening)
        for side, indices in self.leaves:
            angle = -side*np.radians(100)*eased
            rotation = rotate_y(angle)[:3, :3]
            hinge = np.array([side*1.4, 0., 0.])
            for index in indices:
                self.pieces[index].pos[:] = hinge + rotation @ (self.closed_positions[index]-hinge)
                self.pieces[index].heading = angle
        return self.opened


class FloorLever:
    def __init__(self, x, z, metal):
        grip = BoxModel(srgb_hex_to_linear('#f5a849'))
        self.pivot = np.array([x, .65, z])
        self.base = Instance(metal, (x, .09, z), s=(.9, .18, .8))
        self.arm = LeverArm(metal, s=(.12, .8, .12))
        self.handle = Instance(grip, s=(.65, .2, .24))
        self.parts = [self.base,
                      Instance(metal, (x-.24, .38, z), s=(.12, .58, .3)),
                      Instance(metal, (x+.24, .38, z), s=(.12, .58, .3)),
                      Instance(grip, self.pivot, s=(.64, .18, .18)),
                      self.arm, self.handle]
        # Stable picking area covers both end positions and the swinging handle.
        self.pick = Instance(metal, (x, .8, z+.25), s=(1., 1.6, 1.5))
        self.update(0.)

    def update(self, progress):
        eased = progress*progress*(3-2*progress)
        self.arm.tilt = np.radians(105)*eased
        direction = np.array([0., np.cos(self.arm.tilt), np.sin(self.arm.tilt)])
        self.arm.pos[:] = self.pivot + direction*.4
        self.handle.pos[:] = self.pivot + direction*.8


class Zombie:
    ATTACK_CLIPS = ('attack-melee-right', 'attack-melee-left')
    ATTACK_TIME = .65
    DETECT_RANGE, LOSE_RANGE = 8., 9.5
    PATROL_SPEED, CHASE_SPEED = 2., 7.
    RADIUS = .4

    def __init__(self, spawn, seed):
        self.spawn = np.array(spawn, float)
        self.seed = seed
        self.instance = Instance(load_model('mini-characters/character-zombie.glb'), s=2.2, clip='idle')
        self.reset()

    @property
    def pos(self):
        return self.instance.pos

    def reset(self):
        self.pos[:] = self.spawn
        self.target = None
        self.rng = np.random.default_rng(self.seed)
        self.timer = self.route_timer = 0.
        self.direction = np.zeros(3)
        self.route = []
        self.attack_timer = None
        self.next_attack = 0
        self.instance.animator.speed = 1.
        self.instance.animator.play('idle', fade=0., restart=True)

    def update(self, dt, human, parrot, level):
        candidates = {'human': human + (0, .8, 0), 'parrot': parrot}
        eye = self.pos + (0, 1., 0)
        distances = {k: np.linalg.norm(p-eye) for k, p in candidates.items()}
        visible = {k: level.line_clear(eye, p, level.sight_bounds()) for k, p in candidates.items()}
        attack_targets = [name for name in candidates if distances[name] < 1.1 and visible[name]]
        # Bars do not prevent attempting a swing, but still block actual hits.
        hit_targets = [name for name in attack_targets
                       if level.line_clear(eye, candidates[name], level.blocker_bounds())]
        in_reach = bool(attack_targets)
        if self.attack_timer is not None or in_reach:
            anim = self.instance.animator
            if self.attack_timer is None:
                delta = candidates[attack_targets[0]] - self.pos
                if np.linalg.norm(delta[[0, 2]]) > 1e-6:
                    self.instance.heading = heading_of(delta)
                self.attack_timer = self.ATTACK_TIME
                clip = self.ATTACK_CLIPS[self.next_attack]
                self.next_attack = (self.next_attack + 1) % len(self.ATTACK_CLIPS)
                anim.play(clip, fade=.08, loop=False, restart=True)
                anim.speed = anim.model.clips[clip].duration / self.ATTACK_TIME
            self.attack_timer -= dt
            anim.update(dt)
            if self.attack_timer <= 0:
                level.failed = bool(hit_targets)
                if hit_targets:
                    level.victim = hit_targets[0]
                self.attack_timer = None
            return
        detected = next((k for k in candidates if distances[k] <= self.DETECT_RANGE and visible[k]), None)
        previous = self.target
        if detected == 'human' or self.target is None:
            self.target = detected
        elif distances[self.target] > self.LOSE_RANGE and not visible[self.target]:
            self.target = detected
        self.route_timer -= dt
        before = self.pos.copy()
        if self.target is not None:
            target = candidates[self.target].copy()
            target[1] = 0
            if self.route_timer <= 0 or previous != self.target:
                # Walk directly toward a visible character, including through
                # apparent gaps in bars. Physical collision stops us at the bars.
                self.route = [target] if visible[self.target] else level.route(self.pos, target)
                self.route_timer = .5
            while self.route and np.linalg.norm(self.route[0] - self.pos) < .15:
                self.route.pop(0)
            delta = self.route[0] - self.pos if self.route else np.zeros(3)
            speed = self.CHASE_SPEED
        else:
            self.timer -= dt
            if self.timer <= 0:
                angle = self.rng.uniform(0, np.pi*2)
                self.direction = (np.array([np.sin(angle), 0, np.cos(angle)])
                                  if self.rng.random() > .35 else np.zeros(3))
                self.timer = self.rng.uniform(.6, 1.8)
            delta, speed = self.direction, self.PATROL_SPEED
        length = np.linalg.norm(delta)
        if length > 1e-6:
            level.move_zombie(self, delta / length * min(speed*dt, length))
            self.instance.heading = turn_toward(self.instance.heading, heading_of(delta), 6., dt)
        moved = np.linalg.norm(self.pos-before) > 1e-6
        self.instance.animator.speed = 1.
        self.instance.animator.play('walk' if moved else 'idle', fade=.12)
        self.instance.animator.update(dt)


class LevelTwo:
    REACH = 2.6
    GOAL_CENTER, GOAL_SIZE = (0., -21.), 3.
    ZOMBIE_SPAWNS = ((8, 0, -12), (10, 0, -9), (7, 0, -6), (10, 0, -3),
                     (0, 0, -9), (0, 0, -15), (-3, 0, -21))

    def __init__(self):
        wall = BoxModel(srgb_hex_to_linear('#556d77'))
        metal = BoxModel(srgb_hex_to_linear('#304450'))
        door = BoxModel(srgb_hex_to_linear('#7696a0'))
        locked = SphereModel(.3, srgb_hex_to_linear('#f5a849'))
        used = SphereModel(.3, srgb_hex_to_linear('#69db91'))
        self.fixed, self.solid_bounds, self.opaque_bounds = [], [], []

        def box(model, pos, size):
            return Instance(model, pos, s=size)

        def solid(pos, size, model=wall, opaque=True):
            part = box(model, pos, size)
            self.fixed.append(part)
            self.solid_bounds.append(part.aabb())
            if opaque:
                self.opaque_bounds.append(part.aabb())

        def bars(x1, z1, x2, z2):
            length = np.hypot(x2-x1, z2-z1)
            for t in np.linspace(0, 1, int(length/.45)+1):
                self.fixed.append(box(metal, (x1+(x2-x1)*t, 2.25, z1+(z2-z1)*t), (.1, 4.5, .1)))
            size = (max(.12, abs(x2-x1)), 4.5, max(.12, abs(z2-z1)))
            self.solid_bounds.append(box(metal, ((x1+x2)/2, 2.25, (z1+z2)/2), size).aabb())

        # South starting room, two prisons, central corridor, north exit room.
        solid((0, 2.25, 12), (24.4, 4.5, .4))
        for x in (-12, 12):
            solid((x, 2.25, -2), (.4, 4.5, 28))
        for x in (-8.5, 8.5):
            solid((x, 2.25, -16), (7, 4.5, .4))
        for x in (-5, 5):
            bars(x, -16, x, 0)
        for x in (-6, 6):
            solid((x, 2.25, -20), (.4, 4.5, 8))
        solid((0, 2.25, -24), (12.4, 4.5, .4))
        for x in (-4, 4):
            solid((x, 2.25, -16), (2, 4.5, .4))
        # Two adjoining slabs cover the main hall and narrower exit room.
        solid((0, 4.65, -2), (24.4, .3, 28.4))
        solid((0, 4.65, -20.2), (12.4, .3, 8.))
        self.torches = []
        wood = BoxModel(srgb_hex_to_linear('#764226'))
        ember = SphereModel(1., srgb_hex_to_linear('#ff7820'))
        core = SphereModel(1., srgb_hex_to_linear('#ffe18a'))
        for side in (-1, 1):
            self.fixed.extend([
                box(metal, (0, 3.55, side*.24), (.32, .44, .12)),
                box(metal, (0, 3.51, side*.41), (.13, .12, .4)),
                box(wood, (0, 3.65, side*.58), (.14, .55, .14)),
                box(metal, (0, 3.88, side*.58), (.25, .14, .24)),
            ])
            for model, pos, size in (
                (ember, (0, 4.05, side*.58), (.14, .24, .14)),
                (core, (.025, 4.06, side*.67), (.075, .17, .075)),
            ):
                flame = box(model, pos, size)
                flame.emissive = True
                self.fixed.append(flame)
            self.torches.append((np.array([0., 4.05, side*.78]), np.array([0., -.65, side])))
        # Central facade: window openings at x=+-2.1, y=2.2..3.5.
        for x in (-2.1, 2.1):
            solid((x, 1.1, 0), (1.4, 2.2, .4))
            solid((x, 4., 0), (1.4, 1., .4))
        for x in (-3.9, 3.9):
            solid((x, 2.25, 0), (2.2, 4.5, .4))
        solid((0, 3.8, 0), (2.8, 1.4, .4))
        # Cage doors and the rear-latched central door.
        gates = []
        for x in (-8.5, 0, 8.5):
            if x:
                bars(x-3.5, 0, x-1.4, 0)
                bars(x+1.4, 0, x+3.5, 0)
                pieces = [box(door, (xx, 1.55, 0), (.12, 3.1, .15))
                          for xx in np.linspace(x-1.3, x+1.3, 7)]
                solid((x, 3.8, 0), (2.8, 1.4, .2), model=metal, opaque=False)
            else:
                gates.append(DoubleDoor(metal))
                continue
            bounds = box(door, (x, 1.55, 0), (2.8, 3.1, .3)).aabb()
            gates.append(Gate(pieces, bounds, 3.2))
        self.gates = tuple(gates)
        # Floor-mounted prison levers; the central rear latch stays on the door.
        self.levers = {0: FloorLever(-9.5, 1., metal), 2: FloorLever(9.5, 1., metal)}
        positions = ((-9.5, .8, 1.25), (0, 1.5, -.4), (9.5, .8, 1.25))
        self.buttons = [(box(locked, pos, (1, 1, 1)), box(used, pos, (1, 1, 1))) for pos in positions]
        self.buttons[1] = (self.gates[1].pick, self.gates[1].pick)
        for index, lever in self.levers.items():
            self.buttons[index] = (lever.pick, lever.pick)
            self.solid_bounds.append(lever.base.aabb())
        self.exit_pad = Instance(PlaneModel(self.GOAL_SIZE, srgb_hex_to_linear('#f4bc4c')),
                                 (0, .015, -21))
        self.fixed.append(self.exit_pad)
        self.zombies = [Zombie(p, i) for i, p in enumerate(self.ZOMBIE_SPAWNS)]
        self.nav_nodes = [np.array([x, 0., z]) for x, z in
                          ((-8.5, 2), (0, 2), (8.5, 2), (-8.5, -2), (0, -2),
                           (8.5, -2), (0, -16), (0, -20))]
        self.reset()

    def reset(self):
        self.complete = self.failed = False
        self.victim = None
        self._gate_state = (False, False, False)
        self.elapsed = 0.
        self.switches = 0
        self.message, self.message_time = '', 0.
        for gate in self.gates:
            gate.reset()
        for lever in self.levers.values():
            lever.update(0.)
        for zombie in self.zombies:
            zombie.reset()
        self.refresh_navigation()

    def hint(self, bird):
        if self.failed:
            return '좀비에게 잡혔습니다'
        if self.message_time > 0:
            return self.message
        return ''

    def objects(self):
        yield from self.fixed
        for zombie in self.zombies:
            yield zombie.instance
        for index, (gate, (locked, used)) in enumerate(zip(self.gates, self.buttons)):
            yield from gate.pieces
            if index in self.levers:
                yield from self.levers[index].parts

    def blocker_bounds(self):
        yield from self.solid_bounds
        for gate in self.gates:
            if not gate.opened:
                yield gate.bounds

    def sight_bounds(self):
        yield from self.opaque_bounds
        if not self.gates[1].opened:
            yield self.gates[1].bounds

    def collider_heights(self):
        return [(('box', lo[[0, 2]], hi[[0, 2]], hi[1]-lo[1]), lo[1], hi[1])
                for lo, hi in self.blocker_bounds()]

    @staticmethod
    def line_clear(start, end, bounds):
        delta = end-start
        length = np.linalg.norm(delta)
        if length < 1e-8:
            return True
        for lo, hi in bounds:
            hit = ray_aabb(start, delta/length, lo, hi)
            if hit is not None and 0 <= hit < length:
                return False
        return True

    def move_zombie(self, zombie, movement):
        peers = [other for other in self.zombies if other is not zombie]
        bodies = [('circle', other.pos[[0, 2]].copy(), other.RADIUS, 2.) for other in peers]
        # Short steps prevent fast chasers passing through each other.
        steps = max(1, int(np.ceil(np.linalg.norm(movement)/(zombie.RADIUS*.5))))
        for _ in range(steps):
            before = zombie.pos.copy()
            zombie.pos[:] += movement/steps
            for _ in range(4):
                push_out(zombie.pos, zombie.RADIUS, bodies)
                push_out(zombie.pos, zombie.RADIUS, self.ground_colliders)
            if any(np.linalg.norm(zombie.pos[[0, 2]]-other.pos[[0, 2]]) <
                   zombie.RADIUS+other.RADIUS-1e-6 for other in peers):
                # In a crowd against a wall, wait instead of pushing through it.
                zombie.pos[:] = before
                break

    def refresh_navigation(self):
        self.ground_colliders = [c for c, lo, hi in self.collider_heights() if lo <= .01 < hi]
        self.nav_bounds = [(np.array([c[1][0]-.42, -1, c[1][1]-.42]),
                            np.array([c[2][0]+.42, 2, c[2][1]+.42])) for c in self.ground_colliders]
        self.nav_edges = {i: [] for i in range(len(self.nav_nodes))}
        for i, a in enumerate(self.nav_nodes):
            for j, b in enumerate(self.nav_nodes[:i]):
                if self.line_clear(a, b, self.nav_bounds):
                    cost = np.linalg.norm(a-b)
                    self.nav_edges[i].append((j, cost))
                    self.nav_edges[j].append((i, cost))
        for zombie in self.zombies:
            zombie.route_timer = 0

    def route(self, start, end):
        if self.line_clear(start, end, self.nav_bounds):
            return [end.copy()]
        queue = []
        for i, node in enumerate(self.nav_nodes):
            if self.line_clear(start, node, self.nav_bounds):
                heapq.heappush(queue, (float(np.linalg.norm(start-node)), i, [i]))
        visited = set()
        while queue:
            cost, i, path = heapq.heappop(queue)
            if i in visited:
                continue
            visited.add(i)
            if self.line_clear(self.nav_nodes[i], end, self.nav_bounds):
                return [self.nav_nodes[n].copy() for n in path] + [end.copy()]
            for j, weight in self.nav_edges[i]:
                if j not in visited:
                    heapq.heappush(queue, (cost+weight, j, path+[j]))
        return []

    def interaction_target(self, origin, direction, bird):
        if self.complete or self.failed:
            return None
        hits = []
        for i, (button, _) in enumerate(self.buttons):
            if i == 1 and (not bird or origin[2] >= -.2):
                continue
            if self.gates[i].moving or (i == 1 and self.gates[i].opened):
                continue
            distance = ray_aabb(origin, direction, *button.aabb())
            if distance is not None and 0 < distance <= self.REACH:
                if self.line_clear(origin, origin+direction*max(0, distance-.01), self.blocker_bounds()):
                    hits.append((distance, i))
        return min(hits)[1] if hits else None

    def interact(self, origin, direction, bird):
        index = self.interaction_target(origin, direction, bird)
        if index is not None and (index != 1 or (bird and origin[2] < -.2)):
            self.gates[index].toggle()
            # Closing a gate makes it solid immediately.
            self.refresh_navigation()
            return index
        elif not self.gates[1].opened and origin[2] > 0:
            hit = ray_aabb(origin, direction, *self.gates[1].bounds)
            if hit is not None and hit <= self.REACH:
                self.message, self.message_time = '바깥에서 잠겨있다', 2.

    def advance_gates(self, dt, play_sound=None):
        changed = False
        door = self.gates[1]
        previous_height = door.bar.pos[1]
        previous_elapsed = door.progress * door.OPEN_TIME
        for gate in self.gates:
            changed = gate.update(dt) or changed
        if play_sound:
            if previous_height > door.bar.pos[1] == .12:
                play_sound('bar')
            if previous_elapsed <= door.DROP_TIME < door.progress * door.OPEN_TIME:
                play_sound('door')
        for index, lever in self.levers.items():
            lever.update(self.gates[index].progress)
        # Also publish collisions immediately when a closing gate starts moving.
        state = tuple(g.opened for g in self.gates)
        if state != getattr(self, '_gate_state', None):
            self._gate_state = state
            changed = True
        if changed:
            self.refresh_navigation()
        return changed

    @staticmethod
    def constrain_human(pos):
        pos[0] = np.clip(pos[0], -11.45, 11.45)
        pos[2] = np.clip(pos[2], -23.45, 11.45)

    @staticmethod
    def constrain_parrot(pos):
        pos[0] = np.clip(pos[0], -11.5, 11.5)
        pos[2] = np.clip(pos[2], -23.5, 11.5)

    def on_goal(self, pos):
        x, z = self.GOAL_CENTER
        return abs(pos[0]-x) <= self.GOAL_SIZE/2 and abs(pos[2]-z) <= self.GOAL_SIZE/2

    def update(self, dt, human_pos, human_grounded, parrot_pos, parrot_grounded):
        if self.complete or self.failed:
            return
        self.elapsed += dt
        self.message_time = max(0., self.message_time-dt)
        for zombie in self.zombies:
            zombie.update(dt, human_pos, parrot_pos, self)
            if self.failed:
                return
        self.complete = (self.gates[1].opened and human_grounded and self.on_goal(human_pos)
                         and parrot_grounded and self.on_goal(parrot_pos))
