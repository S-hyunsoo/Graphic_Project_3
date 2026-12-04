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

from actors import Parrot, Player, body_obstacle, clip_vertical, resolve_horizontal
from camera import FirstPersonCamera, FollowCamera, look_at, perspective
from hud import Hud, QUALITY_SCALES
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
    def __init__(self, hud=None, renderer=None, level_number=1, sound=None):
        self.level_number = level_number
        self.puzzle = LevelTwo() if level_number == 2 else None
        self.scene = Scene(os.path.join(SCENE_ROOT, 'level2.json')) if self.puzzle else Scene()
        if not self.puzzle and 'maze' not in self.scene.data:
            raise ValueError('Level 1 requires the maze scene. Clear CG_SCENE to use scene.json.')
        self.level = self.puzzle if self.puzzle else LevelOne(self.scene.data['maze'])
        self.renderer = renderer if renderer is not None else Renderer(W, H)
        self.renderer.set_environment(self.scene.sun)
        self.sound = sound if sound is not None else Sound()
        self.hud = hud if hud is not None else Hud(W, H)
        self.paused = False
        self.exit_pad = None if self.puzzle else Instance(
            PlaneModel(self.level.GOAL_SIZE, srgb_hex_to_linear('#f4bc4c')), self.level.exit + (0, 0.015, 0))
        self.reset()

    def reset(self):
        self.level.reset()
        self.death_actor = self.death_cam = None
        self.death_elapsed = self.death_velocity = 0.
        self.death_duration = 1.5
        self.death_ready = False
        self.player = Player(self.scene.make(self.scene.data['player']), self.scene.colliders)
        self.sound.stop_steps()
        self.sound.step_index = 0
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
        self.parrot_cam = FollowCamera(yaw=parrot_yaw, pitch=0.3, dist=3.5,
                                      target_height=(lo[1] + hi[1]) / 2 - self.parrot.pos[1] + 0.35)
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
        self.player.colliders = [collider for collider, bottom, top in colliders if bottom <= 0.01 < top]
        self.parrot.set_colliders(colliders)

    @property
    def controlling_parrot(self):
        return self.active_actor is self.parrot

    @property
    def cam(self):
        if self.death_cam is not None:
            return self.death_cam
        return self.parrot_cam if self.controlling_parrot else self.human_cam

    @property
    def dying(self):
        return bool(self.puzzle and self.puzzle.failed)

    def begin_death(self):
        self.death_actor = self.parrot if self.puzzle.victim == 'parrot' else self.player
        actor = self.death_actor
        yaw = self.cam.yaw
        self.death_cam = FollowCamera(yaw=yaw, pitch=.25, dist=4., target_height=.6)
        self.death_cam.follow(actor.pos, 0)
        actor.anim.speed = 1.
        actor.anim.play('static' if actor is self.parrot else 'die', fade=.08, loop=False, restart=True)
        if actor is self.player:
            actor.anim.speed = actor.anim.clip.duration / self.death_duration
        else:
            landing = clip_vertical(actor.pos, actor.RADIUS, actor.ground_altitude,
                                    actor.blocked_altitudes)
            self.death_duration = max(1.5, math.sqrt(2*max(0., actor.pos[1]-landing)/9.8))

    def update_death(self, dt):
        if self.death_actor is None:
            self.begin_death()
        if self.death_ready:
            return
        self.death_elapsed += dt
        actor = self.death_actor
        actor.anim.update(dt)
        landed = True
        if actor is self.parrot:
            drop = self.death_velocity*dt + .5*9.8*dt*dt
            self.death_velocity += 9.8*dt
            actor._move_vertical(-drop, actor.ground_altitude, body_obstacle(actor, self.player))
            landed = actor.is_grounded(body_obstacle(actor, self.player))
        self.death_cam.follow(actor.pos, dt)
        animation_done = actor is self.parrot or actor.anim.finished
        self.death_ready = self.death_elapsed >= self.death_duration and landed and animation_done

    def switch_character(self):
        if self.level.complete or self.paused or self.dying:
            return
        self.active_actor = self.player if self.controlling_parrot else self.parrot
        self.level.switches += 1
        self.cam.follow(self.active_actor.pos, 0)

    def jump(self):
        if self.dying:
            return
        if not self.controlling_parrot and self.player.grounded:
            self.player.jump()

    def interaction_ray(self):
        origin, direction = mouse_ray(W / 2, H / 2, W, H, self.cam.view(), self.cam.proj(W / H))
        if self.controlling_parrot:
            # Keep button reach measured near the bird, despite the camera setback.
            anchor = self.parrot.pos + (0, self.parrot_cam.target_height, 0)
            origin = origin + direction * np.dot(anchor - origin, direction)
        return origin, direction

    def interact(self):
        if self.puzzle and not self.paused:
            index = self.puzzle.interact(*self.interaction_ray(), self.controlling_parrot)
            if index in self.puzzle.levers:
                self.sound.mechanism('lever')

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
        if self.dying:
            self.update_death(dt)
            return
        if self.puzzle and self.puzzle.advance_gates(dt, self.sound.mechanism):
            self.update_puzzle_colliders()
        bird = self.controlling_parrot
        idle = np.zeros(3)
        self.apply_shove(dt, self.player, self.parrot, self.player.colliders)
        self.apply_shove(dt, self.parrot, self.player, self.parrot.horizontal_colliders())
        before_walk = self.player.pos[[0, 2]].copy()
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
        parrot_grounded = (self.parrot.is_grounded() if self.puzzle else
                          self.parrot.pos[1] <= self.parrot.ground_altitude + 1e-6)
        self.level.update(dt, self.player.pos, self.player.grounded, self.parrot.pos, parrot_grounded)
        moving = (not bird and self.player.grounded and np.any(move)
                  and np.linalg.norm(self.player.pos[[0, 2]] - before_walk) > 1e-6)
        self.sound.footsteps(self.level_number, moving and not self.dying and not self.level.complete, sprint)
        if self.dying:
            self.begin_death()

    def overlay_page(self, pause_page):
        if self.dying:
            return 'game_over' if self.death_ready else None
        return f'completed_{self.level_number}' if self.level.complete else pause_page

    def draw(self, pause_page=None):
        objects = [*self.everything, *self.puzzle.objects()] if self.puzzle else self.everything
        view, proj = self.cam.view(), self.cam.proj(W/H)
        cutaway = self.controlling_parrot and not self.dying
        protected = [self.scene.ground, self.player.inst, self.parrot.inst,
                     self.puzzle.exit_pad if self.puzzle else self.exit_pad]
        if self.puzzle:
            protected.extend(zombie.instance for zombie in self.puzzle.zombies)
        self.renderer.render(objects, view, proj,
                             self.cam.eye, self.active_actor.pos, None,
                             hide_from_view=None if self.controlling_parrot or self.dying else self.player.inst,
                             cutaway_target=self.parrot.inst.aabb() if cutaway else None,
                             cutaway_protected=protected, torches=self.puzzle.torches if self.puzzle else ())
        if self.dying:
            self.hud.draw_death(min(1., self.death_elapsed/self.death_duration),
                                self.death_ready, pygame.mouse.get_pos())
            return
        overlay = self.overlay_page(pause_page)
        if overlay:
            draw_menu_page(self.hud, self.renderer, overlay, self.sound)
        else:
            bird = self.controlling_parrot
            if not self.paused:
                partner = self.player if bird else self.parrot
                anchor = partner.pos + (0, partner.height_offsets[1] + 0.35, 0)
                self.hud.draw_partner(view, proj, anchor, not bird)
            if self.puzzle:
                target = self.puzzle.interaction_target(*self.interaction_ray(), bird)
                self.hud.draw(self.level.complete, self.paused, self.puzzle.hint(bird), target is not None,
                              failed=self.puzzle.failed)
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


def draw_menu_page(hud, renderer, page, sound):
    selected = ()
    if page == 'quality':
        quality = next(label for label, scale in QUALITY_SCALES.items() if scale == renderer.render_scale)
        selected = (quality, '켜기' if renderer.shadows_enabled else '끄기')
    hud.draw_menu(pygame.mouse.get_pos(), page, selected, sound.volume_percent)


def apply_quality_choice(renderer, action):
    if action in QUALITY_SCALES:
        renderer.render_scale = QUALITY_SCALES[action]
    elif action in ('켜기', '끄기'):
        renderer.shadows_enabled = action == '켜기'


def show_main_menu(hud, background, sound):
    set_mouse_capture(False)
    background.renderer.set_environment(background.sun)
    clock = pygame.time.Clock()
    page = 'home'
    destinations = {'레벨 선택': 'levels', '조작': 'controls', '도움말': 'help', '설정': 'quality', '뒤로': 'home'}
    while True:
        dt = min(clock.tick(60) / 1000, 0.1)
        for event in pygame.event.get():
            volume = hud.volume_input(event, page)
            if volume is not None:
                sound.set_volume(volume)
                continue
            if event.type == pygame.QUIT:
                return None
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                if page == 'home':
                    return None
                page = 'home'
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                action = hud.menu_action(event.pos, page)
                if action == '게임 종료':
                    return None
                if action in ('레벨 1', '레벨 2'):
                    return int(action[-1])
                if page == 'quality':
                    apply_quality_choice(background.renderer, action)
                page = destinations.get(action, page)
        background.draw(dt)
        draw_menu_page(hud, background.renderer, page, sound)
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
            volume = game.hud.volume_input(event, pause_page)
            if volume is not None:
                game.sound.set_volume(volume)
                continue
            if event.type == pygame.QUIT:
                return 'quit'
            elif event.type in (pygame.WINDOWFOCUSLOST, pygame.WINDOWFOCUSGAINED):
                focused = event.type == pygame.WINDOWFOCUSGAINED
                held_alt.clear()
            elif event.type == pygame.KEYUP and event.key in ALT_KEYS:
                held_alt.discard(event.key)
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if not game.level.complete and not game.dying and not getattr(event, 'repeat', False):
                        pause_page = {None: 'pause', 'pause': None, 'controls': 'pause', 'quality': 'pause'}[pause_page]
                        held_alt.clear()
                elif not game.paused and not game.dying and event.key == pygame.K_r and not getattr(event, 'repeat', False):
                    game.reset()
                    held_alt.clear()
                    set_mouse_capture(not shot)
                elif not game.paused and not game.level.complete and not game.dying:
                    if event.key in ALT_KEYS:
                        if not held_alt:
                            game.switch_character()
                        held_alt.add(event.key)
                    elif event.key == pygame.K_SPACE:
                        game.jump()
            elif event.type == pygame.MOUSEMOTION and pygame.event.get_grab():
                if not game.paused and not game.level.complete and not game.dying:
                    game.cam.rotate(*event.rel)
            elif event.type == pygame.MOUSEBUTTONDOWN:
                overlay = game.overlay_page(pause_page)
                if overlay and event.button == 1:
                    action = game.hud.menu_action(event.pos, overlay)
                    if action == '게임 재개':
                        pause_page = None
                    elif action == '조작':
                        pause_page = 'controls'
                    elif action == '설정':
                        pause_page = 'quality'
                    elif action == '뒤로':
                        pause_page = 'pause'
                    elif overlay == 'quality':
                        apply_quality_choice(game.renderer, action)
                    elif action == '다시하기':
                        game.reset()
                        pause_page = None
                        held_alt.clear()
                        set_mouse_capture(not shot and focused)
                    elif action in ('메인 메뉴로 돌아가기', '메인 화면으로 돌아가기', '레벨 2로 넘어가기'):
                        if pygame.mixer.get_init():
                            pygame.mixer.stop()
                            pygame.mixer.unpause()
                        return 'level2' if action == '레벨 2로 넘어가기' else 'menu'
                elif focused and not game.paused and not game.level.complete and not game.dying:
                    if event.button == 1:
                        game.interact()
                    set_mouse_capture(not shot)
            game.paused = not focused or pause_page is not None
            if game.paused != was_paused or event.type == pygame.WINDOWFOCUSGAINED:
                set_mouse_capture(not shot and not game.paused and not game.level.complete and not game.dying)
            if game.paused != was_paused and pygame.mixer.get_init():
                if game.paused:
                    pygame.mixer.pause()
                else:
                    pygame.mixer.unpause()
        keys = pygame.key.get_pressed()
        vertical = int(keys[pygame.K_SPACE])-int(keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT])
        game.update(dt, game.move_input(keys), keys[pygame.K_LCTRL] or keys[pygame.K_RCTRL], vertical=vertical)
        if game.level.complete or game.dying:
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
            sound = Sound()
            games = {}
            level_number = show_main_menu(hud, background, sound)
            while level_number is not None:
                game = games.get(level_number)
                if game is None:
                    game = games[level_number] = Game(hud, renderer, level_number, sound)
                else:
                    game.reset()
                    renderer.set_environment(game.scene.sun)
                destination = run_level(game, shot)
                if destination == 'quit':
                    break
                level_number = 2 if destination == 'level2' else show_main_menu(hud, background, sound)
    finally:
        pygame.quit()


if __name__ == '__main__':
    main()
