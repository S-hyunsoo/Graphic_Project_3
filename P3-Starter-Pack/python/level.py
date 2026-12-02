"""Level 1 rules, independent of rendering and input."""
import numpy as np


class LevelOne:
    def __init__(self, maze):
        self.cell = maze['cellSize']
        self.half_x = maze['columns'] * self.cell / 2
        self.half_z = maze['rows'] * self.cell / 2
        self.exit = np.array(maze['exit'], dtype=float)
        self.inset = maze['wallThickness'] / 2 + 0.35
        self.reset()

    def reset(self):
        self.complete = False
        self.elapsed = 0.0
        self.switches = 0

    @property
    def spawn(self):
        return np.array([-self.half_x + self.cell / 2, 0,
                         -self.half_z + self.cell / 2])

    def constrain_human(self, pos):
        # Seal the entry behind the player; only the last-row exit opens outward.
        pos[2] = np.clip(pos[2], -self.half_z + self.inset, self.half_z - self.inset)
        exit_lane = abs(pos[2] - self.exit[2]) < self.cell / 2 - self.inset
        right = self.exit[0] + 1 if exit_lane else self.half_x - self.inset
        pos[0] = np.clip(pos[0], -self.half_x + self.inset, right)

    def constrain_parrot(self, pos):
        pos[0] = np.clip(pos[0], -self.half_x - 3, self.half_x + 3)
        pos[2] = np.clip(pos[2], -self.half_z - 3, self.half_z + 3)

    def update(self, dt, human_pos, controlling_parrot, grounded):
        if self.complete:
            return
        self.elapsed += dt
        if (not controlling_parrot and grounded
                and human_pos[0] > self.half_x + 0.8
                and abs(human_pos[2] - self.exit[2]) < self.cell / 2 - self.inset):
            self.complete = True
