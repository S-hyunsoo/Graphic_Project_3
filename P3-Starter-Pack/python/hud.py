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

CONTROLS = (
    ('WASD', '이동'),
    ('마우스', '시점 돌리기'),
    ('Alt', '사람 ↔ 앵무새 전환'),
    ('Space', '사람 점프 / 앵무새 상승'),
    ('Ctrl + 이동', '사람 달리기'),
    ('Shift', '앵무새 하강'),
    ('좌클릭', '버튼 사용 (레벨 2)'),
    ('R', '레벨 재시작'),
    ('Esc', '일시 정지 / 계속하기'),
)

MARKER_SIZE = (32, 32)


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
        back_button = {'뒤로': pygame.Rect(104, 570, 140, 54)}
        self.menu_buttons = {
            'home': {
                '시작': pygame.Rect(104, 298, 272, 62),
                '도움': pygame.Rect(104, 374, 272, 62),
                '종료': pygame.Rect(104, 450, 272, 62),
            },
            'levels': {
                '레벨 1': pygame.Rect(104, 310, 272, 62),
                '레벨 2': pygame.Rect(104, 386, 272, 62),
                '뒤로': pygame.Rect(104, 462, 272, 62),
            },
            'help': back_button,
            'pause': {
                '메인 화면으로 돌아가기': pygame.Rect(width // 2 - 170, height // 2 - 29, 340, 62),
                '조작 안내': pygame.Rect(width // 2 - 170, height // 2 + 47, 340, 62),
            },
            'pause_help': back_button,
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

    def draw_menu(self, background, mouse_pos, page):
        hovered = self.menu_action(mouse_pos, page)
        key = 'menu', page, hovered
        if key != self.key:
            self.key = key
            if background is None:
                surface = pygame.Surface(self.size, pygame.SRCALPHA)
                surface.fill((10, 22, 19, 135))
            else:
                surface = background.copy()
            w, h = self.size
            panel_rect = pygame.Rect({
                'home': (72, 178, 336, 366),
                'levels': (72, 204, 336, 352),
                'help': (72, 64, 460, 592),
                'pause': (w // 2 - 202, h // 2 - 140, 404, 314),
                'pause_help': (72, 64, 460, 592),
                'completed_1': (w // 2 - 202, h // 2 - 132, 404, 292),
                'completed_2': (w // 2 - 202, h // 2 - 120, 404, 230),
            }[page])
            panel = pygame.Surface(panel_rect.size, pygame.SRCALPHA)
            pygame.draw.rect(panel, (21, 38, 34, 241), panel.get_rect(), border_radius=19)
            surface.blit(panel, panel_rect)
            if page in ('help', 'pause_help'):
                surface.blit(self.title.render('기본 조작', True, (245, 246, 235)), (104, 99))
                for index, (control, description) in enumerate(CONTROLS):
                    y = 166 + index * 45
                    surface.blit(self.help_text.render(control, True, (248, 215, 139)), (104, y))
                    surface.blit(self.help_text.render(description, True, (245, 246, 235)), (244, y))
            elif page == 'pause':
                title = self.title.render('일시 정지', True, (245, 246, 235))
                surface.blit(title, title.get_rect(center=(w // 2, h // 2 - 79)))
                resume = self.help_text.render('Esc 계속하기', True, (201, 217, 207))
                surface.blit(resume, resume.get_rect(center=(w // 2, h // 2 + 140)))
            elif page in ('completed_1', 'completed_2'):
                title = self.title.render(f'레벨 {page[-1]} 완료!', True, (245, 246, 235))
                title_y = h // 2 - (68 if page == 'completed_1' else 52)
                surface.blit(title, title.get_rect(center=(w // 2, title_y)))
            else:
                title_text, title_y = ('레벨 선택', 258) if page == 'levels' else ('절벽 미로', 234)
                title = self.menu_title.render(title_text, True, (245, 246, 235))
                surface.blit(title, title.get_rect(midleft=(104, title_y)))
            for label, rect in self.menu_buttons[page].items():
                primary = page == 'completed_2' or label in ('시작', '레벨 1', '레벨 2', '레벨 2로 넘어가기')
                fill = (228, 192, 106) if primary else (39, 62, 57)
                if label == hovered:
                    fill = (248, 215, 139) if primary else (61, 91, 81)
                pygame.draw.rect(surface, fill, rect, border_radius=12)
                if not primary:
                    pygame.draw.rect(surface, (102, 128, 116), rect, width=1, border_radius=12)
                ink = (25, 42, 38) if primary else (245, 246, 235)
                caption = self.title.render(label, True, ink)
                surface.blit(caption, caption.get_rect(center=rect.center))
            self._upload(surface)
        self._draw_texture()

    def draw(self, complete, paused, objective=None, can_interact=False):
        if not complete and not paused and objective is None:
            return
        key = 'status', complete, paused, objective, can_interact
        if key != self.key:
            self.key = key
            surface = pygame.Surface(self.size, pygame.SRCALPHA)
            w, h = self.size

            color = (240, 244, 232)
            if complete or paused:
                message = '미로 탈출 성공!' if complete else '일시 정지'
                label = self.title.render(message, True, color)
                box = label.get_rect(center=(w // 2, h // 2)).inflate(36, 20)
                pygame.draw.rect(surface, (19, 32, 29, 225), box, border_radius=10)
                surface.blit(label, label.get_rect(center=box.center))
            else:
                label = self.help_text.render(objective, True, color)
                box = label.get_rect(topleft=(42, 34)).inflate(28, 16)
                pygame.draw.rect(surface, (19, 32, 29, 225), box, border_radius=8)
                surface.blit(label, (42, 34))
                dot = (255, 208, 101) if can_interact else color
                pygame.draw.circle(surface, (14, 24, 23), (w // 2, h // 2), 5)
                pygame.draw.circle(surface, dot, (w // 2, h // 2), 3)
                if can_interact:
                    label = self.help_text.render('좌클릭', True, dot)
                    box = label.get_rect(midtop=(w // 2, h // 2 + 20)).inflate(20, 10)
                    pygame.draw.rect(surface, (19, 32, 29, 225), box, border_radius=8)
                    surface.blit(label, label.get_rect(center=box.center))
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
