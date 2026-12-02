"""Korean control hints and level status rendered as an OpenGL texture."""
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

HINT_TEXT = {
    'move': 'WASD로 이동하세요',
    'jump': 'Space를 눌러 점프하세요',
    'sprint': 'Ctrl을 누른 채 이동해 달리세요',
    'switch': 'Alt를 눌러 캐릭터를 전환하세요',
    'ascend': 'Space를 눌러 상승하세요',
    'descend': 'Shift를 눌러 하강하세요',
}


class Hud:
    def __init__(self, width, height):
        self.size = width, height
        self.title = pygame.font.SysFont('malgungothic,notosanscjkkr', 30, bold=True)
        self.program = Program(VS, FS)
        self.vao = glGenVertexArrays(1)
        self.texture = glGenTextures(1)
        self.key = None

    def draw(self, level, bird, paused):
        action, opacity = level.tutorial_hint(bird)
        hint_alpha = round(opacity * 30) * 255 // 30
        key = level.complete, paused, action, hint_alpha
        if key != self.key:
            self.key = key
            surface = pygame.Surface(self.size, pygame.SRCALPHA)
            w, h = self.size

            if level.complete:
                message, alpha = '미로 탈출 성공!', 255
            elif paused:
                message, alpha = '일시 정지', 255
            else:
                message, alpha = HINT_TEXT.get(action), hint_alpha

            if message and alpha:
                label = self.title.render(message, True, (240, 244, 232))
                box = pygame.Surface((label.get_width() + 36, label.get_height() + 20), pygame.SRCALPHA)
                pygame.draw.rect(box, (19, 32, 29, 225), box.get_rect(), border_radius=10)
                box.blit(label, (18, 10))
                box.fill((255, 255, 255, alpha), special_flags=pygame.BLEND_RGBA_MULT)
                surface.blit(box, box.get_rect(center=(w // 2, h // 2)))
            glActiveTexture(GL_TEXTURE0)
            glBindTexture(GL_TEXTURE_2D, self.texture)
            glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE,
                         pygame.image.tobytes(surface, 'RGBA'))
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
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
