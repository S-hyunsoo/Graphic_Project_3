"""Movement and animation for the human player and the parrot."""
import math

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


class Player:
    WALK, SPRINT = 2.2, 5.0          # m/s
    TURN = 10.0                      # rad/s
    RADIUS = 0.35                    # m, for collision
    THROW_SPEED = (5.5, 3.5)         # m/s forward, up
    JUMP_SPEED = 4.2                 # m/s
    GRAVITY = 9.8                    # m/s²

    def __init__(self, inst, colliders=()):
        self.inst = inst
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

    def update(self, dt, move, sprint):
        """move: desired direction on the ground (unit or zero vector)."""
        speed = 0.0
        if np.linalg.norm(move) > 1e-6:
            speed = self.SPRINT if sprint else self.WALK
            before = self.inst.pos.copy()
            self.inst.pos += move * speed * dt
            # 기존 XZ 충돌을 공중에서도 적용해 마을의 벽을 통과하지 않게 한다.
            push_out(self.inst.pos, self.RADIUS, self.colliders)
            if self.grounded:
                self._stride += float(np.linalg.norm((self.inst.pos - before)[[0, 2]]))
            if self._stride > (1.25 if sprint else 0.75):        # metres between footsteps
                self._stride = 0.0
                for f in self.on_step:
                    f(self)
            self.inst.heading = turn_toward(self.inst.heading, heading_of(move), self.TURN, dt)
        # 추가: 수직 이동과 착지를 수평 이동과 별도로 처리한다.
        if not self.grounded:
            self.pos[1] += (self.vertical_speed - 0.5 * self.GRAVITY * dt) * dt
            self.vertical_speed -= self.GRAVITY * dt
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


class Parrot:
    SPEED = 5.0
    TURN = 12.0
    RADIUS = 0.6
    CLIMB_SPEED = 3.0
    MIN_ALTITUDE = 1.0
    MAX_ALTITUDE = 30.0

    def __init__(self, inst, collider_heights):
        self.inst = inst
        self.pos[1] = np.clip(self.pos[1], self.MIN_ALTITUDE, self.MAX_ALTITUDE)
        lo, hi = inst.aabb()
        feet_offset, top_offset = lo[1] - self.pos[1], hi[1] - self.pos[1]
        # 앵무새의 몸 전체 높이를 반영해 장애물마다 겹치는 고도 구간을 구한다.
        self.blocked_altitudes = [(collider, bottom - top_offset, top - feet_offset)
                                  for collider, bottom, top in collider_heights]
        self.anim = inst.animator
        if self.anim is not None:
            self._start_flight_animation()

    @property
    def pos(self):
        return self.inst.pos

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

    def _move_vertical(self, dy):
        altitude = self.pos[1]
        target = np.clip(altitude + dy, self.MIN_ALTITUDE, self.MAX_ALTITUDE)
        # 이동 구간에 지붕이나 천장이 있으면 처음 닿는 높이에서 멈춘다.
        for collider, lower, upper in self.blocked_altitudes:
            if altitude <= lower < target:
                boundary = lower
            elif target < upper <= altitude:
                boundary = upper
            else:
                continue
            probe = self.pos.copy()
            push_out(probe, self.RADIUS, (collider,))
            if abs(probe[0] - self.pos[0]) > 1e-9 or abs(probe[2] - self.pos[2]) > 1e-9:
                target = boundary
        self.pos[1] = target

    def update(self, dt, move, vertical=0):
        # 수평 이동은 현재 고도에 걸치는 장애물로만 막는다.
        if move[0] or move[2]:
            self.pos[[0, 2]] += move[[0, 2]] * self.SPEED * dt
            colliders = (collider for collider, lower, upper in self.blocked_altitudes
                         if lower < self.pos[1] < upper)
            push_out(self.pos, self.RADIUS, colliders)
            self.inst.heading = turn_toward(self.inst.heading, heading_of(move), self.TURN, dt)
        if vertical:
            self._move_vertical(vertical * self.CLIMB_SPEED * dt)
        if self.anim is not None:
            self.anim.update(dt)
