"""Movement and animation for the human player and the parrot."""
import math
from itertools import chain

import numpy as np

from gltf import Clip
from physics import push_out


def turn_toward(heading, target, rate, dt):
    """Rotate heading (radians) toward target by at most rate*dt, the short way."""
    d = (target - heading + math.pi) % (2 * math.pi) - math.pi
    step = rate * dt
    return target if abs(d) <= step else heading + math.copysign(step, d)


def heading_of(v):
    """Heading whose forward (+Z of the model) points along v on the ground."""
    return math.atan2(v[0], v[2])


def body_obstacle(actor, other):
    """Represent the other character in the moving actor's altitude coordinates."""
    bottom, top = other.pos[1] + other.height_offsets
    feet, head = actor.height_offsets
    collider = ("circle", other.pos[[0, 2]], other.RADIUS, top - bottom)
    return collider, bottom - head, top - feet


def resolve_horizontal(actor, before, colliders, body):
    solid = body is not None and body[1] < actor.pos[1] < body[2]
    shove_direction = None
    if solid:
        desired = actor.pos.copy()
        push_out(actor.pos, actor.RADIUS, (body[0],))
        correction = desired - actor.pos
        length = np.linalg.norm(correction)
        if length > 1e-9 and np.dot(correction, desired - before) > 0:
            shove_direction = correction / length
    push_out(actor.pos, actor.RADIUS, colliders)
    if solid:
        _, center, radius, _ = body[0]
        if np.linalg.norm(actor.pos[[0, 2]] - center) < actor.RADIUS + radius - 1e-9:
            actor.pos[[0, 2]] = before[[0, 2]]
    return shove_direction


def clip_vertical(pos, radius, target, obstacles):
    altitude = pos[1]
    for collider, lower, upper in obstacles:
        if altitude <= lower < target:
            boundary = lower
        elif target < upper <= altitude:
            boundary = upper
        else:
            continue
        probe = push_out(pos.copy(), radius, (collider,))
        if abs(probe[0] - pos[0]) > 1e-9 or abs(probe[2] - pos[2]) > 1e-9:
            target = boundary
    return target


class Player:
    WALK, SPRINT = 2.2, 5.0          # m/s
    TURN = 10.0                      # rad/s
    RADIUS = 0.35                    # m, for collision
    SHOVE_SPEED = 12.0
    THROW_SPEED = (5.5, 3.5)         # m/s forward, up
    JUMP_SPEED = 4.2                 # m/s
    GRAVITY = 9.8                    # m/s²

    def __init__(self, inst, colliders=()):
        self.inst = inst
        self.height_offsets = np.array(inst.aabb())[:, 1] - self.pos[1]
        self.anim = inst.animator
        self.anim.play("idle")
        self.colliders = colliders
        self.emote = 0.0             # seconds left in a one-shot emote
        self.on_throw = []           # observers: f(player)
        self.on_step = []            # observers: f(player), once per footstep
        self._stride = 0.0
        self.vertical_speed = 0.0
        self.grounded = self.pos[1] <= 0.0

    @property
    def pos(self):
        return self.inst.pos

    def _one_shot(self, clip, repeat=1):
        if self.anim.has(clip):
            self.anim.play(clip, fade=0.1, loop=False, restart=True)
            self.emote = self.anim.model.clips[clip].duration * repeat

    def wave(self):
        self._one_shot("emote-yes", 2)

    def throw(self, ball, direction):
        """Turn to `direction` (ground vector) and throw the ball."""
        d = np.array(direction, float)
        d[1] = 0
        d /= np.linalg.norm(d)
        self.inst.heading = heading_of(d)
        self._one_shot("interact-right", 2)
        start = self.pos + d * 0.4 + (0, 1.1, 0)
        ball.throw(start, d * self.THROW_SPEED[0] + (0, self.THROW_SPEED[1], 0))
        for f in self.on_throw:
            f(self)

    def jump(self):
        # 추가: 지면에서만 점프를 시작해 공중에서 다시 뛰는 것을 막는다.
        if self.grounded:
            self.vertical_speed = self.JUMP_SPEED
            self.grounded = False
            self.emote = 0.0
            self._stride = 0.0

    def update(self, dt, move, sprint, *, body=None):
        """move: desired direction on the ground (unit or zero vector)."""
        speed = 0.0
        shove_direction = None
        if np.linalg.norm(move) > 1e-6:
            speed = self.SPRINT if sprint else self.WALK
            before = self.inst.pos.copy()
            self.inst.pos += move * speed * dt
            # 기존 XZ 충돌을 공중에서도 적용해 마을의 벽을 통과하지 않게 한다.
            shove_direction = resolve_horizontal(self, before, self.colliders, body)
            if self.grounded:
                self._stride += float(np.linalg.norm((self.inst.pos - before)[[0, 2]]))
            if self._stride > (1.25 if sprint else 0.75):        # metres between footsteps
                self._stride = 0.0
                for f in self.on_step:
                    f(self)
            self.inst.heading = turn_toward(self.inst.heading, heading_of(move), self.TURN, dt)
        # 추가: 수직 이동과 착지를 수평 이동과 별도로 처리한다.
        if not self.grounded:
            target = self.pos[1] + (self.vertical_speed - 0.5 * self.GRAVITY * dt) * dt
            self.vertical_speed -= self.GRAVITY * dt
            self.pos[1] = target if body is None else clip_vertical(self.pos, self.RADIUS, target, (body,))
            if self.pos[1] != target:
                self.vertical_speed = 0.0
            if self.pos[1] <= 0.0 and self.vertical_speed <= 0.0:
                self.pos[1] = self.vertical_speed = 0.0
                self.grounded = True
        if self.emote > 0:
            self.emote -= dt
            if speed > 0:            # moving cancels the emote
                self.emote = 0
        # 수정: 공중에서는 걷기·달리기 대신 기존 점프 클립을 사용한다.
        if not self.grounded and self.anim.has("jump"):
            self.anim.play("jump", loop=False)
        elif self.emote <= 0:
            self.anim.play("idle" if speed == 0 else "sprint" if sprint else "walk")
        self.anim.update(dt)
        return shove_direction


class Parrot:
    SIZE_SCALE = 0.5
    SPEED = 5.0
    TURN = 12.0
    RADIUS = 0.6 * SIZE_SCALE
    SHOVE_SPEED = 2.4
    CLIMB_SPEED = 3.0
    MIN_ALTITUDE = 1.0
    MAX_ALTITUDE = 20.0

    def __init__(self, inst, collider_heights):
        self.inst = inst
        self.inst.scale = (inst.scale * self.SIZE_SCALE if np.isscalar(inst.scale)
                           else tuple(axis * self.SIZE_SCALE for axis in inst.scale))
        self.pos[1] = np.clip(self.pos[1], self.MIN_ALTITUDE, self.MAX_ALTITUDE)
        self.height_offsets = np.array(inst.aabb())[:, 1] - self.pos[1]
        self.ground_altitude = -self.height_offsets[0]
        self.set_colliders(collider_heights)
        self.anim = inst.animator
        if self.anim is not None:
            self._start_flight_animation()

    @property
    def pos(self):
        return self.inst.pos

    def set_colliders(self, collider_heights):
        feet, head = self.height_offsets
        self.blocked_altitudes = [(collider, bottom - head, top - feet)
                                  for collider, bottom, top in collider_heights]

    def _start_flight_animation(self):
        # 추가: 전용 비행 클립이 없는 GLB의 좌우 날개 관절만 반복 회전시킨다.
        name = "parrot-flight"
        clips = self.inst.model.clips
        if name not in clips:
            clip = Clip(name)
            clip.duration = 0.28
            times = np.array([0.0, clip.duration / 2, clip.duration])
            for index, node in enumerate(self.inst.model.nodes):
                if node["name"] not in ("wing-right", "wing-left"):
                    continue
                sign = 1 if node["name"] == "wing-right" else -1
                angles = np.radians([-60, 30, -60]) * (sign / 2)
                rotations = np.column_stack((np.zeros((3, 2)), np.sin(angles), np.cos(angles)))
                clip.channels.append((index, "r", times, rotations, "LINEAR"))
            clips[name] = clip
        self.anim.play(name, fade=0.0)

    def _move_vertical(self, dy, min_altitude, body):
        altitude = self.pos[1]
        target = np.clip(altitude + dy, min_altitude, self.MAX_ALTITUDE)
        if target == altitude:
            return
        obstacles = self.blocked_altitudes if body is None else chain(self.blocked_altitudes, (body,))
        self.pos[1] = clip_vertical(self.pos, self.RADIUS, target, obstacles)

    def update(self, dt, move, vertical=0, *, controlled=True, body=None):
        shove_direction = None
        moving = controlled and bool(move[0] or move[2])
        # 수평 이동은 현재 고도에 걸치는 장애물로만 막는다.
        if moving:
            before = self.pos.copy()
            self.pos[[0, 2]] += move[[0, 2]] * self.SPEED * dt
            shove_direction = resolve_horizontal(self, before, self.horizontal_colliders(), body)
            self.inst.heading = turn_toward(self.inst.heading, heading_of(move), self.TURN, dt)
        if controlled:
            if vertical:
                self._move_vertical(vertical * self.CLIMB_SPEED * dt, self.ground_altitude, body)
        if self.anim is not None:
            clip = ("walk" if moving else "idle") if self.is_grounded(body) else "parrot-flight"
            self.anim.play(clip)
            self.anim.update(dt)
        return shove_direction

    def is_grounded(self, body=None):
        if self.pos[1] <= self.ground_altitude + 1e-6:
            return True
        # A tiny downward probe also detects landing on walls or another actor.
        obstacles = self.blocked_altitudes if body is None else chain(self.blocked_altitudes, (body,))
        below = clip_vertical(self.pos, self.RADIUS, self.pos[1] - 1e-4, obstacles)
        return abs(below - self.pos[1]) <= 1e-6

    def horizontal_colliders(self):
        altitude = self.pos[1]
        return (collider for collider, lower, upper in self.blocked_altitudes if lower < altitude < upper)
