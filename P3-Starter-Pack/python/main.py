"""Level 1: scout the cliff maze as a parrot and escape as a human.

WASD move | Mouse look | Alt switch | Space jump/ascend
Ctrl sprint (human) | Shift descend (parrot) | R restart | Esc pause/resume
Left click interact (Level 2)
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

from actors import Parrot, Player, body_obstacle, resolve_horizontal
from camera import FirstPersonCamera, look_at, perspective
from hud import Hud
from level import LevelOne
from level2 import LevelTwo
from physics import mouse_ray
from renderer import Renderer
from scene import ROOT as SCENE_ROOT, Instance, PlaneModel, Scene, srgb_hex_to_linear
from sound import Sound

W, H = 1280, 720
ALT_KEYS = (pygame.K_LALT, pygame.K_RALT)
SHOVE_DAMPING = 12.0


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
    pygame.display.set_caption('Computer Graphics Project 3')


def set_mouse_capture(captured):
    pygame.event.set_grab(captured)
    pygame.mouse.set_visible(not captured)
    pygame.mouse.get_rel()


def frame_surface():
    pixels = glReadPixels(0, 0, W, H, GL_RGB, GL_UNSIGNED_BYTE)
    return pygame.image.frombytes(pixels, (W, H), 'RGB', True)


def screenshot(path):
    pygame.image.save(frame_surface(), path)
    print('saved', path)


class Game:
    def __init__(self, hud=None, renderer=None, level_number=1):
        self.level_number = level_number
        self.puzzle = LevelTwo() if level_number == 2 else None
        self.scene = Scene(os.path.join(SCENE_ROOT, 'level2.json')) if self.puzzle else Scene()
        if not self.puzzle and 'maze' not in self.scene.data:
            raise ValueError('Level 1 requires the maze scene. Clear CG_SCENE to use scene.json.')
        self.level = self.puzzle if self.puzzle else LevelOne(self.scene.data['maze'])
        self.renderer = renderer if renderer is not None else Renderer(W, H)
        self.renderer.set_environment(self.scene.sun)
        self.sound = Sound()
        self.hud = hud if hud is not None else Hud(W, H)
        self.paused = False
        self.exit_pad = None if self.puzzle else Instance(
            PlaneModel(self.level.GOAL_SIZE, srgb_hex_to_linear('#f4bc4c')), self.level.exit + (0, 0.015, 0))
        self.reset()

    def reset(self):
        self.level.reset()
        self.player = Player(self.scene.make(self.scene.data['player']), self.scene.colliders)
        self.player.on_step.append(lambda pl: self.sound.play('step_' + self.scene.surface(pl.pos), pl.pos))
        self.parrot = Parrot(self.scene.make(self.scene.data['parrot']), self.scene.collider_heights)
        if self.puzzle:
            self.update_puzzle_colliders()
        else:
            self.player.pos[:] = self.level.spawn
            self.parrot.pos[:] = self.level.spawn + (0, 6, 0)
        self.active_actor = self.player
        self.shove_velocities = {self.player: np.zeros(3), self.parrot: np.zeros(3)}
        camera = self.scene.data.get('camera', {})
        yaw = math.radians(camera.get('yaw', -90))
        self.human_cam = FirstPersonCamera(yaw=yaw)
        lo, hi = self.parrot.inst.aabb()
        parrot_yaw = math.radians(camera.get('parrotYaw', camera.get('yaw', -90)))
        self.parrot_cam = FirstPersonCamera(yaw=parrot_yaw,
                                            eye_height=lo[1] + .85*(hi[1]-lo[1])-self.parrot.pos[1])
        self.human_cam.follow(self.player.pos, 0)
        self.parrot_cam.follow(self.parrot.pos, 0)
        self.everything = [self.scene.ground, *self.scene.props, self.player.inst, self.parrot.inst]
        if self.exit_pad is not None:
            self.everything.append(self.exit_pad)
        for inst in self.everything:
            self.renderer.upload(inst.model)
        if self.puzzle:
            for inst in self.puzzle.objects():
                self.renderer.upload(inst.model)
            for _, used in self.puzzle.buttons:
                self.renderer.upload(used.model)
        self.paused = False

    def update_puzzle_colliders(self):
        colliders = self.puzzle.collider_heights()
        self.player.colliders = [collider for collider, bottom, _ in colliders if bottom <= 0.01]
        self.parrot.set_colliders(colliders)

    @property
    def controlling_parrot(self):
        return self.active_actor is self.parrot

    @property
    def cam(self):
        return self.parrot_cam if self.controlling_parrot else self.human_cam

    def switch_character(self):
        if self.level.complete or self.paused:
            return
        if self.puzzle and not self.puzzle.can_switch:
            return
        self.active_actor = self.player if self.controlling_parrot else self.parrot
        self.level.switches += 1
        self.cam.follow(self.active_actor.pos, 0)

    def jump(self):
        if not self.controlling_parrot and self.player.grounded:
            self.player.jump()

    def interaction_ray(self):
        return mouse_ray(W / 2, H / 2, W, H, self.cam.view(), self.cam.proj(W / H))

    def interact(self):
        if self.puzzle and not self.paused:
            self.puzzle.interact(*self.interaction_ray(), self.controlling_parrot)

    def move_input(self, keys):
        fwd = self.cam.forward_xz()
        right = np.array([-fwd[2], 0, fwd[0]])
        move = fwd * (int(keys[pygame.K_w])-int(keys[pygame.K_s]))
        move += right * (int(keys[pygame.K_d])-int(keys[pygame.K_a]))
        length = np.linalg.norm(move)
        return move / length if length else move

    def apply_shove(self, dt, actor, other, colliders):
        velocity = self.shove_velocities[actor]
        if np.linalg.norm(velocity) < 0.05:
            return
        before = actor.pos.copy()
        decay = math.exp(-SHOVE_DAMPING * dt)
        actor.pos[:] += velocity * ((1 - decay) / SHOVE_DAMPING)
        resolve_horizontal(actor, before, colliders, body_obstacle(actor, other))
        velocity *= decay

    def update(self, dt, move, sprint=False, *, vertical=0):
        if self.paused or self.level.complete:
            return
        if self.puzzle and self.puzzle.advance_gates(dt):
            self.update_puzzle_colliders()
        bird = self.controlling_parrot
        idle = np.zeros(3)
        self.apply_shove(dt, self.player, self.parrot, self.player.colliders)
        self.apply_shove(dt, self.parrot, self.player, self.parrot.horizontal_colliders())
        human_contact = self.player.update(dt, idle if bird else move, sprint,
                                           body=body_obstacle(self.player, self.parrot))
        self.level.constrain_human(self.player.pos)
        bird_contact = self.parrot.update(dt, move, vertical, controlled=bird,
                                         body=body_obstacle(self.parrot, self.player))
        self.level.constrain_parrot(self.parrot.pos)
        if human_contact is not None:
            self.shove_velocities[self.parrot] = human_contact * self.player.SHOVE_SPEED
        if bird_contact is not None:
            self.shove_velocities[self.player] = bird_contact * self.parrot.SHOVE_SPEED
        self.cam.follow(self.active_actor.pos, dt)
        self.sound.time += dt
        fwd = self.cam.forward_xz()
        self.sound.listener(self.cam.eye, np.array([-fwd[2], 0, fwd[0]]))
        parrot_grounded = self.parrot.pos[1] <= self.parrot.ground_altitude + 1e-6
        self.level.update(dt, self.player.pos, self.player.grounded, self.parrot.pos, parrot_grounded)

    def overlay_page(self, pause_page):
        return f'completed_{self.level_number}' if self.level.complete else pause_page

    def draw(self, pause_page=None):
        objects = [*self.everything, *self.puzzle.objects()] if self.puzzle else self.everything
        view, proj = self.cam.view(), self.cam.proj(W/H)
        self.renderer.render(objects, view, proj,
                             self.cam.eye, self.active_actor.pos, None,
                             hide_from_view=self.active_actor.inst)
        overlay = self.overlay_page(pause_page)
        if overlay:
            self.hud.draw_menu(pygame.mouse.get_pos(), overlay)
        else:
            bird = self.controlling_parrot
            if not self.paused:
                partner = self.player if bird else self.parrot
                anchor = partner.pos + (0, partner.height_offsets[1] + 0.35, 0)
                self.hud.draw_partner(view, proj, anchor, not bird)
            if self.puzzle:
                target = self.puzzle.interaction_target(*self.interaction_ray(), bird)
                self.hud.draw(self.level.complete, self.paused, self.puzzle.hint(bird), target is not None)
            else:
                self.hud.draw(self.level.complete, self.paused)


class TownBackdrop:
    TURN_RATE = math.tau / 64

    def __init__(self, renderer):
        town = Scene(os.path.join(SCENE_ROOT, 'town.json'))
        self.renderer = renderer
        self.sun = town.sun
        self.scenery = [town.ground, *town.props]
        self.center = np.array([0.0, 0.0, 0.0])
        self.eye = self.center + (-2, 0.5, 0)
        self.yaw = math.radians(35)
        self.proj = perspective(64, W / H, 0.1, 300)
        for instance in self.scenery:
            renderer.upload(instance.model)

    def draw(self, dt):
        self.yaw = (self.yaw + dt * self.TURN_RATE) % math.tau
        target = self.center + 20 * np.array([math.cos(self.yaw), 0, math.sin(self.yaw)])
        self.renderer.render(self.scenery, look_at(self.eye, target), self.proj, self.eye, self.center)


def show_main_menu(hud, background):
    set_mouse_capture(False)
    background.renderer.set_environment(background.sun)
    clock = pygame.time.Clock()
    page = 'home'
    destinations = {'시작': 'levels', '도움': 'help', '뒤로': 'home'}
    while True:
        dt = min(clock.tick(60) / 1000, 0.1)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return None
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                if page == 'home':
                    return None
                page = 'home'
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                action = hud.menu_action(event.pos, page)
                if action == '종료':
                    return None
                if action in ('레벨 1', '레벨 2'):
                    return int(action[-1])
                page = destinations.get(action, page)
        background.draw(dt)
        hud.draw_menu(pygame.mouse.get_pos(), page)
        pygame.display.flip()


def run_level(game, shot):
    shot_sec = float(os.environ.get('CG_SHOT_SEC', '1'))
    set_mouse_capture(not shot and pygame.key.get_focused())
    clock = pygame.time.Clock()
    elapsed = 0
    held_alt = set()
    pause_page = None
    focused = True
    print(__doc__)
    while True:
        dt = min(clock.tick(60)/1000, .05) if not shot else 1/60
        elapsed += dt
        for event in pygame.event.get():
            was_paused = game.paused
            if event.type == pygame.QUIT:
                return 'quit'
            elif event.type in (pygame.WINDOWFOCUSLOST, pygame.WINDOWFOCUSGAINED):
                focused = event.type == pygame.WINDOWFOCUSGAINED
                held_alt.clear()
            elif event.type == pygame.KEYUP and event.key in ALT_KEYS:
                held_alt.discard(event.key)
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if not game.level.complete and not getattr(event, 'repeat', False):
                        pause_page = {None: 'pause', 'pause': None, 'pause_help': 'pause'}[pause_page]
                        held_alt.clear()
                elif not game.paused and event.key == pygame.K_r and not getattr(event, 'repeat', False):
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
            elif event.type == pygame.MOUSEBUTTONDOWN:
                overlay = game.overlay_page(pause_page)
                if overlay and event.button == 1:
                    action = game.hud.menu_action(event.pos, overlay)
                    if action in ('메인 화면으로 돌아가기', '레벨 2로 넘어가기'):
                        if pygame.mixer.get_init():
                            pygame.mixer.stop()
                            pygame.mixer.unpause()
                        return 'level2' if action == '레벨 2로 넘어가기' else 'menu'
                    if action in ('조작 안내', '뒤로'):
                        pause_page = 'pause_help' if action == '조작 안내' else 'pause'
                elif focused and not game.paused and not game.level.complete:
                    if event.button == 1:
                        game.interact()
                    set_mouse_capture(not shot)
            game.paused = not focused or pause_page is not None
            if game.paused != was_paused or event.type == pygame.WINDOWFOCUSGAINED:
                set_mouse_capture(not shot and not game.paused and not game.level.complete)
            if game.paused != was_paused and pygame.mixer.get_init():
                if game.paused:
                    pygame.mixer.pause()
                else:
                    pygame.mixer.unpause()
        keys = pygame.key.get_pressed()
        vertical = int(keys[pygame.K_SPACE])-int(keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT])
        game.update(dt, game.move_input(keys), keys[pygame.K_LCTRL] or keys[pygame.K_RCTRL], vertical=vertical)
        if game.level.complete:
            set_mouse_capture(False)
        game.draw(pause_page)
        if shot and elapsed >= shot_sec:
            screenshot(shot)
            return 'quit'
        pygame.display.flip()


def main():
    setup_window()
    try:
        shot = os.environ.get('CG_SHOT')
        hud = Hud(W, H)
        renderer = Renderer(W, H)
        if shot:
            run_level(Game(hud, renderer), shot)
        else:
            background = TownBackdrop(renderer)
            games = {}
            level_number = show_main_menu(hud, background)
            while level_number is not None:
                game = games.get(level_number)
                if game is None:
                    game = games[level_number] = Game(hud, renderer, level_number)
                else:
                    game.reset()
                    renderer.set_environment(game.scene.sun)
                destination = run_level(game, shot)
                if destination == 'quit':
                    break
                level_number = 2 if destination == 'level2' else show_main_menu(hud, background)
    finally:
        pygame.quit()


if __name__ == '__main__':
    main()
