"""P3 Starter: explore a Kenney town as a human or a parrot.

Controls
  W A S D        move (relative to the camera)      Ctrl    sprint
  Alt            switch between the human and the parrot
  Space          jump / ascend (parrot)            Mouse   look around
  Shift          descend (parrot)
  F              throw the ball                     E       wave
  Left click     select an object or walk toward the centre of the view (human)
  B              show colliders                     F12     screenshot
  M              mute sound
  Esc            quit
"""
import json
import math
import os
import subprocess
import time

import OpenGL
OpenGL.ERROR_CHECKING = False   # PyOpenGL checks glGetError after every call; off = about 2x faster.
                                # Turn it back on (True) while debugging a GL error.
import numpy as np
import pygame
from OpenGL.GL import GL_RGB, GL_UNSIGNED_BYTE, glReadPixels

from actors import Parrot, Player
from camera import FirstPersonCamera, FollowCamera
from minimap import RANGE, Minimap
from minimap import SIZE as MAP_SIZE
from physics import Ball, mouse_ray, ray_aabb, ray_ground
from renderer import Renderer
from scene import Instance, Scene, SphereModel
from sound import Sound

W, H = 1280, 720
CLICK_PIXELS = 5        # a press that moves less than this is a click, not a camera drag
ALT_KEYS = (pygame.K_LALT, pygame.K_RALT)


def setup_window():
    pygame.init()
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 3)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 3)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_FLAGS, pygame.GL_CONTEXT_FORWARD_COMPATIBLE_FLAG)  # macOS
    # 높은 시점에서 2cm 차이의 도로와 잔디가 같은 깊이로 기록되는 현상을 줄인다.
    pygame.display.gl_set_attribute(pygame.GL_DEPTH_SIZE, 24)
    pygame.display.gl_set_attribute(pygame.GL_MULTISAMPLEBUFFERS, 1)
    pygame.display.gl_set_attribute(pygame.GL_MULTISAMPLESAMPLES, 4)
    flags = pygame.OPENGL | pygame.DOUBLEBUF
    if os.environ.get("CG_SHOT") or os.environ.get("CG_REC"):
        flags |= pygame.HIDDEN
    pygame.display.set_mode((W, H), flags, vsync=1)


def set_mouse_capture(captured):
    pygame.event.set_grab(captured)
    pygame.mouse.set_visible(not captured)


def read_frame():
    return glReadPixels(0, 0, W, H, GL_RGB, GL_UNSIGNED_BYTE)


def screenshot(path):
    img = pygame.image.frombytes(read_frame(), (W, H), "RGB", True)   # GL rows start at the bottom
    pygame.image.save(img, path)
    print("saved", path)


def collider_boxes(colliders):
    """Colliders as 3D boxes, for drawing."""
    boxes = []
    for c in colliders:
        h = c[3]
        if c[0] == "box":
            boxes.append((np.array([c[1][0], 0, c[1][1]]), np.array([c[2][0], h, c[2][1]])))
        else:
            (x, z), r = c[1], c[2]
            boxes.append((np.array([x - r, 0, z - r]), np.array([x + r, h, z + r])))
    return boxes


class Game:
    def __init__(self, *, first_person=True):
        self.scene = scene = Scene()
        self.renderer = Renderer(W, H)
        self.renderer.set_environment(scene.sun)
        d = scene.data
        self.player = Player(scene.make(d["player"]), scene.colliders)
        self.ball = Ball(Instance(SphereModel(Ball.RADIUS, (0.85, 0.08, 0.06))))
        # Sound effects subscribe to player and ball events.
        self.sound = snd = Sound()
        self.player.on_step.append(lambda pl: snd.play("step_" + scene.surface(pl.pos), pl.pos))
        self.player.on_throw.append(lambda pl: snd.play("throw", pl.pos + (0, 1.2, 0)))
        self.ball.on_hit.append(lambda b, kind, v: snd.play("bounce" if kind == "ground" else "wall",
                                                            b.pos, min(1.0, v / 5.0)))

        self.everything = [scene.ground] + scene.props + [self.player.inst, self.ball.inst]
        self.parrot = None
        if first_person:
            # 옛 장면 파일도 실행할 수 있도록 앵무새 설정이 없으면 사람 근처에서 시작한다.
            parrot_desc = d.get("parrot") or {
                "model": "cube-pets/animal-parrot.glb",
                "pos": (self.player.pos[0] + 2, 4, self.player.pos[2] - 5),
                "rotY": 180,
            }
            inst = scene.make(parrot_desc)
            self.parrot = Parrot(inst, scene.collider_heights)
            self.everything.append(inst)
        for inst in self.everything:
            self.renderer.upload(inst.model)

        # 수정: 일반 플레이는 1인칭으로 시작하고 기존 시연에는 추적 카메라를 사용한다.
        self.first_person = first_person
        self.active_actor = self.player
        yaw = math.radians(d.get("camera", {}).get("yaw", 0))
        if first_person:
            self.human_cam = FirstPersonCamera(yaw=yaw)
            self.human_cam.follow(self.player.pos, 0.0)
            # 앵무새 모델의 머리 높이와 시작 방향에 맞춰 수평 시선으로 시작한다.
            bird = self.parrot.inst
            lo, hi = bird.aabb()
            eye_height = lo[1] + 0.85 * (hi[1] - lo[1]) - bird.pos[1]
            self.parrot_cam = FirstPersonCamera(yaw=bird.heading - math.pi, eye_height=eye_height)
            self.parrot_cam.follow(self.parrot.pos, 0.0)
        else:
            self.human_cam = FollowCamera(yaw=yaw)
            self.human_cam.target = self.player.pos + (0, 1.4, 0)
        self.selected = None        # picked Instance
        self.walk_target = None     # click-to-move goal on the ground
        self.stuck = 0.0
        self.show_boxes = False
        self.minimap = Minimap(W, H)

    @property
    def controlling_parrot(self):
        return self.active_actor is self.parrot

    @property
    def cam(self):
        return self.parrot_cam if self.controlling_parrot else self.human_cam

    def switch_character(self):
        # 추가: 위치와 시선은 각 캐릭터에 남겨 두고 조작 대상과 카메라를 함께 전환한다.
        if self.parrot is None:
            return
        self.active_actor = self.player if self.controlling_parrot else self.parrot
        self.walk_target = None
        self.stuck = 0.0
        self.cam.follow(self.active_actor.pos, 0.0)

    # -- input -------------------------------------------------------------
    def click(self, mx, my):
        """Pick the nearest object under the mouse; if it is the ground, walk there."""
        if self.minimap.contains(mx, my):             # a click on the minimap: walk there
            self.walk_target = self.minimap.to_world(mx, my)
            self.stuck = 0.0
            self.sound.play("move")
            return
        o, d = mouse_ray(mx, my, W, H, self.cam.view(), self.cam.proj(W / H))
        best, best_t = None, math.inf
        for inst in self.scene.props:
            t = ray_aabb(o, d, *inst.aabb())
            if t is not None and t < best_t:
                best, best_t = inst, t
        tg = ray_ground(o, d)
        if tg is not None and tg < best_t:
            self.walk_target = o + d * tg
            self.walk_target[1] = 0.0
            self.stuck = 0.0
            self.selected = None
            self.sound.play("move")
        else:
            self.selected = best
            self.sound.play("select")
        if self.selected is not None:
            print("selected", self.selected.name)

    def throw(self):
        self.player.throw(self.ball, self.cam.forward_xz())

    def move_input(self, keys):
        # 기존 WASD 계산은 활성 카메라의 수평 방향을 사용하므로 위아래를 봐도 지상으로 이동한다.
        fwd = self.cam.forward_xz()
        right = np.array([-fwd[2], 0, fwd[0]])
        move = (fwd * (keys[pygame.K_w] - keys[pygame.K_s])
                + right * (keys[pygame.K_d] - keys[pygame.K_a])).astype(float)
        if np.linalg.norm(move) > 0:
            self.walk_target = None                   # keys override click-to-move
        elif self.walk_target is not None:
            move = self.walk_target - self.player.pos
            move[1] = 0
            if np.linalg.norm(move) < 0.2:
                self.walk_target = None
                move[:] = 0
        n = np.linalg.norm(move)
        return move / n if n > 0 else move

    # -- frame -------------------------------------------------------------
    def update(self, dt, move, sprint, *, vertical=0):
        before = self.player.pos.copy()
        # 수정: 비활성 캐릭터는 이동 입력 없이 점프 물리와 애니메이션만 계속 갱신한다.
        idle = np.zeros(3)
        self.player.update(dt, idle if self.controlling_parrot else move, sprint)
        if self.parrot is not None:
            self.parrot.update(dt, move if self.controlling_parrot else idle,
                               vertical if self.controlling_parrot else 0)
        if self.walk_target is not None:              # blocked by a wall for a while: give up
            moved = np.linalg.norm((self.player.pos - before)[[0, 2]])
            self.stuck = self.stuck + dt if moved < 0.3 * Player.WALK * dt else 0.0
            if self.stuck > 0.6:
                self.walk_target = None
        self.ball.update(dt, self.scene.colliders)
        self.cam.follow(self.active_actor.pos, dt)
        # 수정: 1인칭에서는 음향 위치도 카메라와 같은 눈높이를 사용한다.
        f = self.cam.forward_xz()
        ears = self.cam.eye if self.first_person else self.player.pos + (0, 1.4, 0)
        self.sound.listener(ears, np.array([-f[2], 0.0, f[0]]))

    def draw(self):
        view, proj = self.cam.view(), self.cam.proj(W / H)
        hidden = self.active_actor.inst if self.first_person else None
        self.renderer.render(self.everything, view, proj, self.cam.eye, self.active_actor.pos, self.selected,
                             hide_from_view=hidden)
        if self.show_boxes:
            self.renderer.draw_boxes(collider_boxes(self.scene.colliders), view, proj, (1.0, 0.25, 0.2))
        if self.walk_target is not None:
            p = self.walk_target
            self.renderer.draw_boxes([(p - (0.25, 0, 0.25), p + (0.25, 0.05, 0.25))], view, proj, (0.2, 1.0, 0.4))
        self.minimap.draw(self)                       # HUD, drawn last on top


class Demo:
    """CG_DEMO=demo.json plays timed actions (used to record the demo video):
    {"t": 0, "walk": [x, z]}  {"t": 5, "throw": [x, z]}  {"t": 9, "click": [x, y, z]}
    {"t": 12, "cam": [yaw_deg, pitch, dist]}  {"t": 20, "boxes": true}  {"t": 30, "end": true}
    {"t": 25, "mapclick": [x, z]} clicks the minimap where that ground point is drawn"""

    def __init__(self, path, game):
        with open(path, encoding="utf-8") as f:
            self.events = sorted(json.load(f), key=lambda e: e["t"])
        self.game = game
        self.cam_goal = None
        self.done = False

    def step(self, t, dt):
        g = self.game
        while self.events and self.events[0]["t"] <= t:
            e = self.events.pop(0)
            if "walk" in e:
                g.walk_target = np.array([e["walk"][0], 0.0, e["walk"][1]])
                g.stuck = 0.0
            if "throw" in e:
                g.player.throw(g.ball, np.array([e["throw"][0], 0.0, e["throw"][1]]))
            if "click" in e:                           # click where a world point appears on screen
                c = g.cam.proj(W / H) @ g.cam.view() @ np.array([*e["click"], 1.0])
                g.click((c[0] / c[3] + 1) / 2 * W, (1 - c[1] / c[3]) / 2 * H)
            if "mapclick" in e:
                m = g.minimap
                x, z = e["mapclick"]
                c = g.player.pos
                u = (x - c[0] + RANGE) / (2 * RANGE)
                v = (z - c[2] + RANGE) / (2 * RANGE)
                g.click(m.left + u * MAP_SIZE, m.top + v * MAP_SIZE)
            if "cam" in e:
                y, p, r = e["cam"]
                self.cam_goal = (math.radians(y), p, r)
                if e.get("cut"):
                    g.cam.yaw, g.cam.pitch, g.cam.dist = self.cam_goal
            if "boxes" in e:
                g.show_boxes = e["boxes"]
            if e.get("deselect"):
                g.selected = None
            if e.get("end"):
                self.done = True
        if self.cam_goal:                              # ease the camera toward the goal
            k = 1 - math.exp(-2.5 * dt)
            c = g.cam
            c.yaw += ((self.cam_goal[0] - c.yaw + math.pi) % (2 * math.pi) - math.pi) * k
            c.pitch += (self.cam_goal[1] - c.pitch) * k
            c.dist += (self.cam_goal[2] - c.dist) * k


def main():
    setup_window()
    cam_override = os.environ.get("CG_CAM")
    demo_path = os.environ.get("CG_DEMO")
    game = Game(first_person=not (cam_override or demo_path))
    cam = game.human_cam
    if cam_override:
        y, p, r = (float(v) for v in cam_override.split(","))
        cam.yaw, cam.pitch, cam.dist = math.radians(y), p, r
    demo = Demo(demo_path, game) if demo_path else None
    shot = os.environ.get("CG_SHOT")
    shot_sec = float(os.environ.get("CG_SHOT_SEC", "1.0"))
    rec = None
    if os.environ.get("CG_REC"):           # pipe frames to ffmpeg (30 fps H.264)
        rec = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                                "-s", f"{W}x{H}", "-r", "30", "-i", "-", "-vf", "vflip",
                                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "21",
                                "-movflags", "+faststart", os.environ["CG_REC"]],
                               stdin=subprocess.PIPE)
    fixed_step = bool(shot or rec)
    # 추가: 일반 플레이에서 마우스의 상대 이동을 읽고, 창이 포커스를 잃으면 마우스를 놓아준다.
    capture_mouse = game.first_person and not fixed_step
    if capture_mouse and pygame.key.get_focused():
        set_mouse_capture(True)
    if rec:
        game.sound.log = []                 # record sound events, mixed into the video afterwards

    clock = pygame.time.Clock()
    sim_t, fps_t, frame = 0.0, 0.0, 0
    press, dragged = None, 0
    held_alt = set()
    print(__doc__)
    running = True
    while running:
        dt = min(clock.tick(60) / 1000.0, 0.05)
        if fixed_step:
            dt = 1 / 60                     # fixed step so test shots and videos are repeatable
        sim_t += dt
        game.sound.time = sim_t
        for e in pygame.event.get():
            if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                running = False
            elif e.type == pygame.KEYDOWN:
                if e.key in ALT_KEYS:
                    # 왼쪽과 오른쪽 Alt 중 하나를 처음 눌렀을 때만 전환한다.
                    if not held_alt:
                        game.switch_character()
                    held_alt.add(e.key)
                elif e.key == pygame.K_SPACE and not game.controlling_parrot:
                    game.player.jump()
                elif e.key == pygame.K_b:
                    game.show_boxes = not game.show_boxes
                elif e.key == pygame.K_f and not game.controlling_parrot:
                    game.throw()
                elif e.key == pygame.K_e and not game.controlling_parrot:
                    game.player.wave()
                elif e.key == pygame.K_m:
                    game.sound.toggle_mute()
                elif e.key == pygame.K_F12:
                    screenshot(f"shot_{time.strftime('%H%M%S')}.png")
            elif e.type == pygame.KEYUP and e.key in ALT_KEYS:
                held_alt.discard(e.key)
            elif e.type == pygame.WINDOWFOCUSLOST:
                held_alt.clear()
                if capture_mouse:
                    set_mouse_capture(False)
            elif e.type == pygame.WINDOWFOCUSGAINED and capture_mouse:
                set_mouse_capture(True)
            elif game.first_person:
                # 두 캐릭터 모두 마우스 이동으로 현재 1인칭 시점을 돌린다.
                if capture_mouse and pygame.event.get_grab():
                    if e.type == pygame.MOUSEMOTION:
                        game.cam.rotate(*e.rel)
                    elif e.type == pygame.MOUSEBUTTONUP and e.button == 1 and not game.controlling_parrot:
                        game.click(W / 2, H / 2)
            # 기존 드래그·휠·커서 클릭은 추적 카메라 모드에서만 처리한다.
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                press, dragged = e.pos, 0
            elif e.type == pygame.MOUSEMOTION and e.buttons[0]:
                dragged += abs(e.rel[0]) + abs(e.rel[1])
                if dragged >= CLICK_PIXELS:
                    cam.rotate(*e.rel)
            elif e.type == pygame.MOUSEBUTTONUP and e.button == 1:
                if press is not None and dragged < CLICK_PIXELS:
                    game.click(*e.pos)
                press = None
            elif e.type == pygame.MOUSEWHEEL:
                cam.zoom(e.y)

        keys = pygame.key.get_pressed()
        if demo:
            demo.step(sim_t, dt)
            running = running and not demo.done
        sprint = keys[pygame.K_LCTRL] or keys[pygame.K_RCTRL]
        # 누르고 있는 동안만 비행 고도를 바꾸며, 두 키를 같이 누르면 고도를 유지한다.
        descend = keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT]
        vertical = int(keys[pygame.K_SPACE]) - int(descend)
        game.update(dt, game.move_input(keys), sprint, vertical=vertical)
        game.draw()

        if rec and frame % 2 == 0:
            rec.stdin.write(read_frame())
        frame += 1
        if shot and sim_t >= shot_sec:
            screenshot(shot)
            running = False
        pygame.display.flip()

        fps_t += dt
        if fps_t > 0.5:
            fps_t = 0
            sel = f"  |  selected: {game.selected.name}" if game.selected else ""
            actor = "Parrot" if game.controlling_parrot else "Human"
            pygame.display.set_caption(f"P3 Starter  |  {actor}  |  {clock.get_fps():.0f} fps{sel}")
    if rec:
        rec.stdin.close()
        rec.wait()
        # mix the logged sound events and put them into the video
        wav = os.environ["CG_REC"] + ".wav"
        game.sound.write_mix(wav, sim_t)
        tmp = os.environ["CG_REC"] + ".tmp.mp4"
        os.replace(os.environ["CG_REC"], tmp)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp, "-i", wav, "-c:v", "copy",
                        "-af", "loudnorm=I=-20:TP=-1.5:LRA=11", "-ar", "44100", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart",
                        os.environ["CG_REC"]], check=True)
        os.remove(tmp)
    pygame.quit()


if __name__ == "__main__":
    main()
