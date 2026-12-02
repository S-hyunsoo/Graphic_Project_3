"""Small Korean objective/control overlay rendered as an OpenGL texture."""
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


class Hud:
    def __init__(self, width, height):
        self.size = width, height
        self.font = pygame.font.SysFont('malgungothic,notosanscjkkr', 20)
        self.title = pygame.font.SysFont('malgungothic,notosanscjkkr', 30, bold=True)
        self.program = Program(VS, FS)
        self.vao = glGenVertexArrays(1)
        self.texture = glGenTextures(1)
        self.key = None

    def draw(self, level, bird, paused):
        key = level.complete, bird, paused, int(level.elapsed), level.switches
        if key != self.key:
            self.key = key
            surface = pygame.Surface(self.size, pygame.SRCALPHA)
            w, h = self.size

            def text(message, x, y, title=False, color=(240, 244, 232)):
                surface.blit((self.title if title else self.font).render(message, True, color), (x, y))

            pygame.draw.rect(surface, (19, 32, 29, 220), (24, 24, 600, 134), border_radius=12)
            text('LEVEL 1  /  절벽 미로', 44, 38, True)
            text('앵무새로 길을 살피고, 사람으로 황금빛 출구에 도착하세요.', 44, 84)
            text('현재: ' + ('앵무새 · 정찰' if bird else '사람 · 탈출') +
                 f'     {int(level.elapsed)//60:02}:{int(level.elapsed)%60:02}', 44, 117,
                 color=(240, 203, 115))
            pygame.draw.rect(surface, (19, 32, 29, 210), (24, h-78, w-48, 54), border_radius=10)
            controls = 'WASD 이동   마우스 시점   Alt 캐릭터 전환   '
            controls += 'Space 상승 / Shift 하강' if bird else 'Space 점프 / Ctrl 달리기'
            text(controls + '   R 재시작   Esc 종료', 42, h-63)
            if level.complete or paused:
                pygame.draw.rect(surface, (12, 23, 22, 235), (w//2-280, h//2-100, 560, 200), border_radius=16)
                text('LEVEL 1 COMPLETE' if level.complete else '일시 정지', w//2-240, h//2-70, True)
                text(f'미로 탈출 성공!  전환 {level.switches}회' if level.complete
                     else '창을 클릭하면 계속합니다.', w//2-240, h//2-12)
                text('R 다시 도전   ·   Esc 종료' if level.complete else '앵무새의 시점으로 길을 확인해 보세요.',
                     w//2-240, h//2+35)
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
