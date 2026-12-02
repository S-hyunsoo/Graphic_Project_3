"""Level 1 rules, independent of rendering and input."""
import numpy as np


class LevelOne:
    HINT_HOLD_SECONDS = 2.5
    HINT_FADE_SECONDS = 1.0
    TUTORIAL_FADE_SECONDS = 0.4
    TUTORIAL_ACTIONS = (('move', 'jump', 'sprint'), ('move', 'ascend', 'descend'))

    def __init__(self, maze):
        self.cell = maze['cellSize']
        self.half_x = maze['columns'] * self.cell / 2
        self.half_z = maze['rows'] * self.cell / 2
        self.exit = np.array(maze['exit'], dtype=float)
        self.switch_hint_pos = maze.get('switchHint')
        self.start_room = maze.get('startRoom')
        self.inset = maze['wallThickness'] / 2 + 0.35
        self.reset()

    def reset(self):
        self.complete = False
        self.elapsed = 0.0
        self.switches = 0
        self.switch_hint_started = None
        self.tutorial_step = [0, 0]
        self.tutorial_fade_started = [None, None]

    def tutorial_hint(self, bird):
        if not bird and not self.switches and self.switch_hint_opacity:
            return 'switch', self.switch_hint_opacity
        steps = self.TUTORIAL_ACTIONS[bird]
        step = self.tutorial_step[bird]
        if step == len(steps):
            return None, 0.0
        fade_started = self.tutorial_fade_started[bird]
        opacity = (1.0 if fade_started is None else
                   max(0.0, 1.0 - (self.elapsed - fade_started) / self.TUTORIAL_FADE_SECONDS))
        return steps[step], opacity

    def record_tutorial_action(self, bird, action):
        hint, _ = self.tutorial_hint(bird)
        if hint == action and self.tutorial_fade_started[bird] is None:
            self.tutorial_fade_started[bird] = self.elapsed

    @property
    def switch_hint_opacity(self):
        if self.switch_hint_started is None:
            return 0.0
        fade_elapsed = self.elapsed - self.switch_hint_started - self.HINT_HOLD_SECONDS
        return min(1.0, max(0.0, 1.0 - fade_elapsed / self.HINT_FADE_SECONDS))

    @property
    def spawn(self):
        if self.start_room:
            return (np.array(self.start_room['min']) + self.start_room['max']) / 2
        return np.array([-self.half_x + self.cell / 2, 0,
                         -self.half_z + self.cell / 2])

    def constrain_human(self, pos):
        left = -self.half_x + self.inset
        top, bottom = -self.half_z, self.half_z
        if self.start_room:
            room_left, _, room_top = self.start_room['min']
            _, _, room_bottom = self.start_room['max']
            if pos[0] < -self.half_x:
                top, bottom = room_top, room_bottom
                left = room_left + self.inset
            elif room_top < pos[2] < room_bottom:
                # Let the room and maze walls define the doorway.
                left = -self.half_x
        pos[2] = np.clip(pos[2], top + self.inset, bottom - self.inset)
        exit_lane = abs(pos[2] - self.exit[2]) < self.cell / 2 - self.inset
        right = self.exit[0] + 1 if exit_lane else self.half_x - self.inset
        pos[0] = np.clip(pos[0], left, right)

    def constrain_parrot(self, pos):
        left, top = -self.half_x, -self.half_z
        if self.start_room:
            left, _, top = self.start_room['min']
        pos[0] = np.clip(pos[0], left - 3, self.half_x + 3)
        pos[2] = np.clip(pos[2], top - 3, self.half_z + 3)

    def update(self, dt, human_pos, controlling_parrot, grounded):
        if self.complete:
            return
        self.elapsed += dt
        fade_started = self.tutorial_fade_started[controlling_parrot]
        if fade_started is not None and self.elapsed - fade_started >= self.TUTORIAL_FADE_SECONDS:
            self.tutorial_step[controlling_parrot] += 1
            self.tutorial_fade_started[controlling_parrot] = None
        if controlling_parrot:
            return
        if self.switch_hint_started is None and self.switch_hint_pos is not None:
            x, _, z = self.switch_hint_pos
            if abs(human_pos[0] - x) < self.cell / 2 and abs(human_pos[2] - z) < self.cell / 2:
                self.switch_hint_started = self.elapsed
        if (grounded and human_pos[0] > self.half_x + 0.8
                and abs(human_pos[2] - self.exit[2]) < self.cell / 2 - self.inset):
            self.complete = True
