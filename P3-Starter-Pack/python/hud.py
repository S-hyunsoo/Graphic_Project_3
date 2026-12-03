"""Main menu, controls reference, and level status rendered as an OpenGL texture."""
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
    ('R', '레벨 재시작'),
    ('Esc', '일시 정지 / 계속하기'),
)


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
                '뒤로': pygame.Rect(104, 386, 272, 62),
            },
            'help': back_button,
            'pause': {
                '메인 화면으로 돌아가기': pygame.Rect(width // 2 - 170, height // 2 - 29, 340, 62),
                '조작 안내': pygame.Rect(width // 2 - 170, height // 2 + 47, 340, 62),
            },
            'pause_help': back_button,
        }
        self.program = Program(VS, FS)
        self.vao = glGenVertexArrays(1)
        self.texture = glGenTextures(1)
        self.key = None

    def menu_action(self, pos, page):
        return next((label for label, rect in self.menu_buttons[page].items() if rect.collidepoint(pos)), None)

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
                'levels': (72, 204, 336, 276),
                'help': (72, 64, 460, 592),
                'pause': (w // 2 - 202, h // 2 - 140, 404, 314),
                'pause_help': (72, 64, 460, 592),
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
            else:
                title_text, title_y = ('레벨 선택', 258) if page == 'levels' else ('절벽 미로', 234)
                title = self.menu_title.render(title_text, True, (245, 246, 235))
                surface.blit(title, title.get_rect(midleft=(104, title_y)))
            for label, rect in self.menu_buttons[page].items():
                primary = label in ('시작', '레벨 1')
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

    def draw(self, complete, paused):
        if not complete and not paused:
            return
        key = 'status', complete
        if key != self.key:
            self.key = key
            surface = pygame.Surface(self.size, pygame.SRCALPHA)
            w, h = self.size

            message = '미로 탈출 성공!' if complete else '일시 정지'
            label = self.title.render(message, True, (240, 244, 232))
            box = pygame.Surface((label.get_width() + 36, label.get_height() + 20), pygame.SRCALPHA)
            pygame.draw.rect(box, (19, 32, 29, 225), box.get_rect(), border_radius=10)
            box.blit(label, (18, 10))
            surface.blit(box, box.get_rect(center=(w // 2, h // 2)))
            self._upload(surface)
        self._draw_texture()

    def _upload(self, surface):
        w, h = self.size
        glActiveTexture(GL_TEXTURE0)
        glBindTexture(GL_TEXTURE_2D, self.texture)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE,
                     pygame.image.tobytes(surface, 'RGBA'))
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)

    def _draw_texture(self):
        glDisable(GL_DEPTH_TEST)
        glDisable(GL_CULL_FACE)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glUseProgram(self.program.id)
        self.program.i('overlay', 0)
        glActiveTexture(GL_TEXTURE0)
        glBindTexture(GL_TEXTURE_2D, self.texture)
        glBindVertexArray(self.vao)
        glDrawArrays(GL_TRIANGLES, 0, 3)
        glBindVertexArray(0)
        glDisable(GL_BLEND)
        glEnable(GL_DEPTH_TEST)
        glEnable(GL_CULL_FACE)
