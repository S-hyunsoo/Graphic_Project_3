"""Menu, level status, and partner markers rendered as OpenGL textures."""
import math

import pygame
from OpenGL.GL import *
from renderer import Program

VS = '''#version 330 core
out vec2 uv;
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    uv = vec2(p.x, 1.0-p.y);
    gl_Position = vec4(p*2.0-1.0, 0.0, 1.0);
}'''
FS = '''#version 330 core
in vec2 uv;
uniform sampler2D overlay;
out vec4 frag;
void main() { frag = texture(overlay, uv); }'''

MARKER_SIZE = (32, 32)
QUALITY_SCALES = {'상': 1.0, '중': .8, '하': .6}

CHARACTER_CONTROLS = (
    ('사람', (('WASD', '걷기'), ('마우스 이동', '1인칭 시점 회전'),
             ('Space', '점프'), ('Ctrl + WASD', '달리기'),
             ('좌클릭', '상호작용'), ('Alt', '앵무새로 전환'))),
    ('앵무새', (('WASD', '지상 이동 / 수평 비행'), ('마우스 이동', '3인칭 시점 회전'),
               ('Space', '상승'), ('Shift', '하강 / 착지'),
               ('좌클릭', '상호작용'), ('Alt', '사람으로 전환'))),
)
HELP_MESSAGE = '사람와 앵무새를 번갈아 플레이하면서, 둘 모두를 목표지점에 도달하게끔 하세요!'


def partner_marker_position(view, proj, pos, size):
    """Project the marker or pin it to the edge in the direction of the partner."""
    x, y, _, depth = (proj @ view) @ (*pos, 1.0)
    width, height = size
    limits_x = width / 2 - MARKER_SIZE[0] / 2 - 14
    limit_top, limit_bottom = height / 2 - 76, height / 2 - 32
    dx, dy = x * width / 2, -y * height / 2
    if depth <= 0:
        return (width / 2 + math.copysign(limits_x, dx), height / 2,
                (-1 if dx < 0 else 1, 0))
    dx, dy = dx / depth, dy / depth
    limit_y = limit_top if dy < 0 else limit_bottom
    ratio_x, ratio_y = abs(dx) / limits_x, abs(dy) / limit_y
    if max(ratio_x, ratio_y) <= 1:
        return width / 2 + dx, height / 2 + dy, None
    if ratio_x >= ratio_y:
        return width / 2 + dx / ratio_x, height / 2 + dy / ratio_x, (-1 if dx < 0 else 1, 0)
    return width / 2 + dx / ratio_y, height / 2 + dy / ratio_y, (0, -1 if dy < 0 else 1)


class Hud:
    def __init__(self, width, height):
        self.size = width, height
        self.title = pygame.font.SysFont('malgungothic,notosanscjkkr', 30, bold=True)
        self.menu_title = pygame.font.SysFont('malgungothic,notosanscjkkr', 56, bold=True)
        self.help_text = pygame.font.SysFont('malgungothic,notosanscjkkr', 23)
        self.interact_text = pygame.font.SysFont('malgungothic,notosanscjkkr', 18)
        center_x = width // 2
        self.volume_track = pygame.Rect(center_x - 30, height // 2 - 115, 200, 8)
        self.dragging_volume = False
        button_y = height // 2 - 64
        self.menu_buttons = {
            'game_over': {
                '다시하기': pygame.Rect(width // 2 - 180, height // 2 - 68, 360, 60),
                '메인 화면으로 돌아가기': pygame.Rect(width // 2 - 180, height // 2 + 8, 360, 60),
            },
            'home': {
                label: pygame.Rect(center_x - 136, button_y + index * 72, 272, 58)
                for index, label in enumerate(('레벨 선택', '조작', '도움말', '설정', '게임 종료'))
            },
            'levels': {
                label: pygame.Rect(center_x - 136, button_y + index * 72, 272, 58)
                for index, label in enumerate(('레벨 1', '레벨 2', '뒤로'))
            },
            'controls': {'뒤로': pygame.Rect(center_x - 70, height // 2 + 186, 140, 54)},
            'help': {'뒤로': pygame.Rect(center_x - 70, height // 2 + 42, 140, 54)},
            'pause': {
                label: pygame.Rect(center_x - 170, height // 2 - 104 + index * 70, 340, 56)
                for index, label in enumerate(('게임 재개', '조작', '설정', '메인 메뉴로 돌아가기'))
            },
            'quality': {
                **{label: pygame.Rect(center_x - 30 + i*98, height//2 - 65, 90, 52)
                   for i, label in enumerate(('켜기', '끄기'))},
                **{label: pygame.Rect(center_x - 30 + i*98, height//2 + 7, 90, 52)
                   for i, label in enumerate(QUALITY_SCALES)},
                '뒤로': pygame.Rect(center_x - 70, height//2 + 90, 140, 52),
            },
            'completed_1': {
                '레벨 2로 넘어가기': pygame.Rect(width // 2 - 170, height // 2 - 10, 340, 62),
                '메인 화면으로 돌아가기': pygame.Rect(width // 2 - 170, height // 2 + 66, 340, 62),
            },
            'completed_2': {
                '메인 화면으로 돌아가기': pygame.Rect(width // 2 - 170, height // 2 + 17, 340, 62),
            },
        }
        self.program = Program(VS, FS)
        self.vao = glGenVertexArrays(1)
        self.texture = glGenTextures(1)
        self.partner_textures = {}
        self.key = None

    def menu_action(self, pos, page):
        return next((label for label, rect in self.menu_buttons[page].items() if rect.collidepoint(pos)), None)

    def draw_partner(self, view, proj, pos, is_parrot):
        x, y, direction = partner_marker_position(view, proj, pos, self.size)
        key = is_parrot, direction
        if key not in self.partner_textures:
            surface = pygame.Surface(MARKER_SIZE, pygame.SRCALPHA)
            accent = (252, 207, 109) if is_parrot else (150, 224, 247)
            outline = (17, 30, 34)
            cx, cy = surface.get_rect().center
            if direction is None and not is_parrot:
                pygame.draw.circle(surface, outline, (cx, cy), 9)
                pygame.draw.circle(surface, accent, (cx, cy), 6)
            else:
                if direction is None:
                    points = ((cx, cy - 10), (cx + 10, cy), (cx, cy + 10), (cx - 10, cy))
                else:
                    dx, dy = direction
                    points = ((cx + dx * 11, cy + dy * 11),
                              (cx - dx * 7 - dy * 8, cy - dy * 7 + dx * 8),
                              (cx - dx * 7 + dy * 8, cy - dy * 7 - dx * 8))
                pygame.draw.polygon(surface, accent, points)
                pygame.draw.polygon(surface, outline, points, width=2)
            texture = glGenTextures(1)
            self._upload(surface, texture)
            self.partner_textures[key] = texture

        rect = pygame.Rect((0, 0), MARKER_SIZE)
        rect.center = round(x), round(y)
        glViewport(rect.x, self.size[1] - rect.bottom, *rect.size)
        self._draw_texture(self.partner_textures[key])
        glViewport(0, 0, *self.size)

    def volume_input(self, event, page):
        if page != 'quality' or event.type in (pygame.WINDOWFOCUSLOST, pygame.KEYDOWN):
            self.dragging_volume = False
            return
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.dragging_volume = self.volume_track.inflate(24, 32).collidepoint(event.pos)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1 and self.dragging_volume:
            self.dragging_volume = False
        elif event.type != pygame.MOUSEMOTION or not self.dragging_volume:
            return
        if self.dragging_volume or event.type == pygame.MOUSEBUTTONUP:
            fraction = (event.pos[0] - self.volume_track.left) / self.volume_track.width
            return round(100 * max(0, min(1, fraction)))

    def draw_menu(self, mouse_pos, page, selected=(), volume_percent=100):
        hovered = self.menu_action(mouse_pos, page)
        key = 'menu', page, hovered, selected, volume_percent
        if key != self.key:
            self.key = key
            front_menu = page in ('home', 'levels', 'controls', 'help')
            surface = pygame.Surface(self.size, pygame.SRCALPHA)
            if not front_menu:
                surface.fill((10, 22, 19, 135))
            w, h = self.size
            panel_bounds = {
                'controls': (w // 2 - 480, h // 2 - 268, 960, 536),
                'help': (w // 2 - 480, h // 2 - 125, 960, 250),
                'pause': (w // 2 - 202, h // 2 - 196, 404, 392),
                'quality': (w // 2 - 290, h // 2 - 178, 580, 356),
                'completed_1': (w // 2 - 202, h // 2 - 132, 404, 292),
                'completed_2': (w // 2 - 202, h // 2 - 120, 404, 230),
            }.get(page)
            if panel_bounds:
                panel_rect = pygame.Rect(panel_bounds)
                panel = pygame.Surface(panel_rect.size, pygame.SRCALPHA)
                opacity = 153 if front_menu else 241
                pygame.draw.rect(panel, (21, 38, 34, opacity), panel.get_rect(), border_radius=19)
                surface.blit(panel, panel_rect)
            if page == 'controls':
                for column, (actor, bindings) in enumerate(CHARACTER_CONTROLS):
                    x = panel_rect.left + 42 + column * 480
                    accent = (150, 224, 247) if column == 0 else (252, 207, 109)
                    surface.blit(self.title.render(actor, True, accent), (x, panel_rect.top + 30))
                    for row, (key_name, action) in enumerate(bindings):
                        y = panel_rect.top + 98 + row * 47
                        surface.blit(self.help_text.render(key_name, True, accent), (x, y))
                        surface.blit(self.help_text.render(action, True, (245, 246, 235)), (x + 150, y))
                common = self.help_text.render('R   레벨 재시작     ·     Esc   일시 정지 / 계속하기', True, (245, 246, 235))
                surface.blit(common, common.get_rect(center=(w // 2, h // 2 + 130)))
            elif page == 'help':
                title = self.title.render('도움말', True, (248, 215, 139))
                surface.blit(title, title.get_rect(center=(w // 2, h // 2 - 72)))
                message = self.help_text.render(HELP_MESSAGE, True, (245, 246, 235))
                surface.blit(message, message.get_rect(center=(w // 2, h // 2 - 8)))
            elif page == 'quality':
                track = self.volume_track
                filled = track.copy()
                filled.width = round(track.width * volume_percent / 100)
                pygame.draw.rect(surface, (77, 101, 92), track, border_radius=4)
                pygame.draw.rect(surface, (228, 192, 106), filled, border_radius=4)
                pygame.draw.circle(surface, (248, 215, 139), (filled.right, track.centery), 10)
                value = self.help_text.render(f'{volume_percent}%', True, (245, 246, 235))
                surface.blit(value, value.get_rect(midright=(panel_rect.right - 34, track.centery)))
                for label, y in (('효과음 볼륨', -111), ('그림자', -39), ('그래픽 품질', 33)):
                    caption = self.help_text.render(label, True, (245, 246, 235))
                    surface.blit(caption, caption.get_rect(midleft=(panel_rect.left + 40, h//2 + y)))
            elif page == 'pause':
                title = self.title.render('일시 정지', True, (245, 246, 235))
                surface.blit(title, title.get_rect(center=(w // 2, h // 2 - 150)))
            elif page in ('completed_1', 'completed_2'):
                title = self.title.render(f'레벨 {page[-1]} 완료!', True, (245, 246, 235))
                title_y = h // 2 - (68 if page == 'completed_1' else 52)
                surface.blit(title, title.get_rect(center=(w // 2, title_y)))
            else:
                title_text = '레벨 선택' if page == 'levels' else 'Computer Graphics 3rd Project'
                title = self.menu_title.render(title_text, True, (245, 246, 235))
                title_rect = title.get_rect(center=(w // 2, h // 2 - 124))
                shadow = self.menu_title.render(title_text, True, (20, 34, 30))
                surface.blit(shadow, title_rect.move(1, 2))
                surface.blit(title, title_rect)
            for label, rect in self.menu_buttons[page].items():
                primary = label in selected or page == 'completed_2' or label in ('레벨 선택', '레벨 1', '레벨 2', '레벨 2로 넘어가기')
                if front_menu:
                    fill = (20, 36, 32, 187 if label == hovered else 137)
                    line = (248, 215, 139, 215) if primary else (219, 234, 225, 145)
                    ink = (245, 246, 235)
                else:
                    fill = (228, 192, 106) if primary else (39, 62, 57)
                    if label == hovered:
                        fill = (248, 215, 139) if primary else (61, 91, 81)
                    line = None if primary else (102, 128, 116)
                    ink = (25, 42, 38) if primary else (245, 246, 235)
                pygame.draw.rect(surface, fill, rect, border_radius=12)
                if line:
                    pygame.draw.rect(surface, line, rect, width=1, border_radius=12)
                caption = self.title.render(label, True, ink)
                surface.blit(caption, caption.get_rect(center=rect.center))
            self._upload(surface)
        self._draw_texture()

    def draw_death(self, progress, ready, mouse_pos):
        hovered = self.menu_action(mouse_pos, 'game_over') if ready else None
        alpha = round(175*progress)
        key = 'death', alpha, ready, hovered
        if key != self.key:
            self.key = key
            surface = pygame.Surface(self.size, pygame.SRCALPHA)
            surface.fill((125, 8, 12, alpha))
            if ready:
                for label, rect in self.menu_buttons['game_over'].items():
                    fill = (245, 208, 127) if label == hovered else (35, 29, 30)
                    ink = (35, 29, 30) if label == hovered else (250, 241, 224)
                    pygame.draw.rect(surface, fill, rect, border_radius=12)
                    caption = self.title.render(label, True, ink)
                    surface.blit(caption, caption.get_rect(center=rect.center))
            self._upload(surface)
        self._draw_texture()

    def draw(self, complete, paused, objective=None, can_interact=False, *, failed=False):
        if not complete and not paused and objective is None:
            return
        key = 'status', complete, paused, objective, can_interact, failed
        if key != self.key:
            self.key = key
            surface = pygame.Surface(self.size, pygame.SRCALPHA)
            w, h = self.size
            if failed:
                surface.fill((160, 15, 15, 100))

            color = (240, 244, 232)
            if complete or paused:
                message = '미로 탈출 성공!' if complete else '일시 정지'
                label = self.title.render(message, True, color)
                box = label.get_rect(center=(w // 2, h // 2)).inflate(36, 20)
                pygame.draw.rect(surface, (19, 32, 29, 225), box, border_radius=10)
                surface.blit(label, label.get_rect(center=box.center))
            else:
                if objective:
                    label = self.help_text.render(objective, True, color)
                    rect = (label.get_rect(midtop=(w // 2, h // 2 + 64))
                            if objective == '바깥에서 잠겨있다'
                            else label.get_rect(topleft=(42, 34)))
                    box = rect.inflate(28, 16)
                    pygame.draw.rect(surface, (19, 32, 29, 225), box, border_radius=8)
                    surface.blit(label, rect)
                dot = (255, 208, 101) if can_interact else color
                pygame.draw.circle(surface, (14, 24, 23), (w // 2, h // 2), 5)
                pygame.draw.circle(surface, dot, (w // 2, h // 2), 3)
                if can_interact and not failed:
                    label = self.interact_text.render('Click to Interact', True, color)
                    rect = label.get_rect(midtop=(w // 2, h // 2 + 22))
                    shadow = self.interact_text.render('Click to Interact', True, (14, 24, 23))
                    surface.blit(shadow, rect.move(1, 1))
                    surface.blit(label, rect)
            self._upload(surface)
        self._draw_texture()

    def _upload(self, surface, texture=None):
        w, h = surface.get_size()
        glActiveTexture(GL_TEXTURE0)
        glBindTexture(GL_TEXTURE_2D, self.texture if texture is None else texture)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE,
                     pygame.image.tobytes(surface, 'RGBA'))
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)

    def _draw_texture(self, texture=None):
        glDisable(GL_DEPTH_TEST)
        glDisable(GL_CULL_FACE)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glUseProgram(self.program.id)
        self.program.i('overlay', 0)
        glActiveTexture(GL_TEXTURE0)
        glBindTexture(GL_TEXTURE_2D, self.texture if texture is None else texture)
        glBindVertexArray(self.vao)
        glDrawArrays(GL_TRIANGLES, 0, 3)
        glBindVertexArray(0)
        glDisable(GL_BLEND)
        glEnable(GL_DEPTH_TEST)
        glEnable(GL_CULL_FACE)
