"""Level 1: scout the cliff maze as a parrot and escape as a human.

WASD move | Mouse look | Alt switch | Space jump/ascend
Ctrl sprint (human) | Shift descend (parrot) | R restart | Esc quit
"""
import math
import os
import sys
sys.dont_write_bytecode = True

import OpenGL
OpenGL.ERROR_CHECKING = False
import numpy as np
import pygame
from OpenGL.GL import GL_RGB, GL_UNSIGNED_BYTE, glReadPixels

from actors import Parrot, Player
from camera import FirstPersonCamera
from hud import Hud
from level import LevelOne
from renderer import Renderer
from scene import Instance, PlaneModel, Scene, srgb_hex_to_linear
from sound import Sound

W, H = 1280, 720
ALT_KEYS = (pygame.K_LALT, pygame.K_RALT)


def setup_window():
    pygame.init()
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 3)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 3)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE)
    pygame.display.gl_set_attribute(pygame.GL_DEPTH_SIZE, 24)
    pygame.display.gl_set_attribute(pygame.GL_MULTISAMPLEBUFFERS, 1)
    pygame.display.gl_set_attribute(pygame.GL_MULTISAMPLESAMPLES, 4)
    flags = pygame.OPENGL | pygame.DOUBLEBUF
    if os.environ.get('CG_SHOT'):
        flags |= pygame.HIDDEN
    pygame.display.set_mode((W, H), flags, vsync=1)
    pygame.display.set_caption('Level 1 | Cliff Maze')


def set_mouse_capture(captured):
    pygame.event.set_grab(captured)
    pygame.mouse.set_visible(not captured)
    pygame.mouse.get_rel()


def screenshot(path):
    pixels = glReadPixels(0, 0, W, H, GL_RGB, GL_UNSIGNED_BYTE)
    pygame.image.save(pygame.image.frombytes(pixels, (W, H), 'RGB', True), path)
    print('saved', path)


class Game:
    def __init__(self):
        self.scene = Scene()
        if 'maze' not in self.scene.data:
            raise ValueError('Level 1 requires the maze scene. Clear CG_SCENE to use scene.json.')
        self.level = LevelOne(self.scene.data['maze'])
        self.renderer = Renderer(W, H)
        self.renderer.set_environment(self.scene.sun)
        self.sound = Sound()
        self.hud = Hud(W, H)
        self.paused = False
        # A gold ground marker remains visible from both eye level and flight.
        self.exit_pad = Instance(PlaneModel(3.0, srgb_hex_to_linear('#f4bc4c')),
                                 self.level.exit + (0, 0.015, 0))
        self.reset()

    def reset(self):
        self.level.reset()
        self.player = Player(self.scene.make(self.scene.data['player']), self.scene.colliders)
        self.player.pos[:] = self.level.spawn
        self.player.on_step.append(lambda pl: self.sound.play('step_' + self.scene.surface(pl.pos), pl.pos))
        self.parrot = Parrot(self.scene.make(self.scene.data['parrot']), self.scene.collider_heights)
        self.parrot.pos[:] = self.level.spawn + (0, 6, 0)
        self.active_actor = self.player
        yaw = math.radians(self.scene.data.get('camera', {}).get('yaw', -90))
        self.human_cam = FirstPersonCamera(yaw=yaw)
        lo, hi = self.parrot.inst.aabb()
        self.parrot_cam = FirstPersonCamera(yaw=yaw, eye_height=lo[1] + .85*(hi[1]-lo[1])-self.parrot.pos[1])
        self.human_cam.follow(self.player.pos, 0)
        self.parrot_cam.follow(self.parrot.pos, 0)
        self.everything = [self.scene.ground, *self.scene.props, self.exit_pad,
                           self.player.inst, self.parrot.inst]
        for inst in self.everything:
            self.renderer.upload(inst.model)
        self.paused = False

    @property
    def controlling_parrot(self):
        return self.active_actor is self.parrot

    @property
    def cam(self):
        return self.parrot_cam if self.controlling_parrot else self.human_cam

    def switch_character(self):
        if self.level.complete or self.paused:
            return
        self.active_actor = self.player if self.controlling_parrot else self.parrot
        self.level.switches += 1
        self.cam.follow(self.active_actor.pos, 0)

    def jump(self):
        if not self.controlling_parrot and self.player.grounded:
            self.player.jump()
            self.level.record_tutorial_action(False, 'jump')

    def move_input(self, keys):
        fwd = self.cam.forward_xz()
        right = np.array([-fwd[2], 0, fwd[0]])
        move = fwd * (int(keys[pygame.K_w])-int(keys[pygame.K_s]))
        move += right * (int(keys[pygame.K_d])-int(keys[pygame.K_a]))
        length = np.linalg.norm(move)
        return move / length if length else move

    def update(self, dt, move, sprint=False, *, vertical=0):
        if self.paused or self.level.complete:
            return
        bird = self.controlling_parrot
        previous_pos = self.active_actor.pos.copy()
        idle = np.zeros(3)
        self.player.update(dt, idle if bird else move, sprint)
        self.parrot.update(dt, move if bird else idle, vertical if bird else 0)
        self.level.constrain_human(self.player.pos)
        self.level.constrain_parrot(self.parrot.pos)
        delta = self.active_actor.pos - previous_pos
        if np.dot(delta, move) > 1e-6:
            self.level.record_tutorial_action(bird, 'move')
            if not bird and sprint:
                self.level.record_tutorial_action(False, 'sprint')
        if bird and vertical * delta[1] > 1e-6:
            self.level.record_tutorial_action(True, 'ascend' if vertical > 0 else 'descend')
        self.cam.follow(self.active_actor.pos, dt)
        self.sound.time += dt
        fwd = self.cam.forward_xz()
        self.sound.listener(self.cam.eye, np.array([-fwd[2], 0, fwd[0]]))
        self.level.update(dt, self.player.pos, bird, self.player.grounded)

    def draw(self):
        self.renderer.render(self.everything, self.cam.view(), self.cam.proj(W/H),
                             self.cam.eye, self.active_actor.pos, None,
                             hide_from_view=self.active_actor.inst)
        self.hud.draw(self.level, self.controlling_parrot, self.paused)


def main():
    setup_window()
    game = Game()
    shot = os.environ.get('CG_SHOT')
    shot_sec = float(os.environ.get('CG_SHOT_SEC', '1'))
    set_mouse_capture(not shot and pygame.key.get_focused())
    clock = pygame.time.Clock()
    elapsed = 0
    held_alt = set()
    running = True
    print(__doc__)
    while running:
        dt = min(clock.tick(60)/1000, .05) if not shot else 1/60
        elapsed += dt
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.WINDOWFOCUSLOST:
                game.paused = True
                held_alt.clear()
                set_mouse_capture(False)
            elif event.type == pygame.WINDOWFOCUSGAINED:
                game.paused = False
                set_mouse_capture(not shot and not game.level.complete)
            elif event.type == pygame.KEYUP and event.key in ALT_KEYS:
                held_alt.discard(event.key)
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_r and not getattr(event, 'repeat', False):
                    game.reset()
                    held_alt.clear()
                    set_mouse_capture(not shot)
                elif not game.paused and not game.level.complete:
                    if event.key in ALT_KEYS:
                        if not held_alt:
                            game.switch_character()
                        held_alt.add(event.key)
                    elif event.key == pygame.K_SPACE:
                        game.jump()
            elif event.type == pygame.MOUSEMOTION and pygame.event.get_grab():
                if not game.paused and not game.level.complete:
                    game.cam.rotate(*event.rel)
            elif event.type == pygame.MOUSEBUTTONDOWN and not game.level.complete:
                game.paused = False
                set_mouse_capture(not shot)
        keys = pygame.key.get_pressed()
        vertical = int(keys[pygame.K_SPACE])-int(keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT])
        game.update(dt, game.move_input(keys), keys[pygame.K_LCTRL] or keys[pygame.K_RCTRL], vertical=vertical)
        if game.level.complete:
            set_mouse_capture(False)
        game.draw()
        if shot and elapsed >= shot_sec:
            screenshot(shot)
            running = False
        pygame.display.flip()
    pygame.quit()


if __name__ == '__main__':
    main()
