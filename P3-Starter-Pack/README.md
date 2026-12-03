# P3 — Level 1: 절벽 미로

Python + OpenGL 버전의 레벨 1입니다. `Miro.jpg`를 따라 만든 절벽 미로에서 앵무새로 길을 정찰하고, 사람으로 오른쪽 아래 황금빛 출구에 도착하면 완료됩니다.

## 실행

저장소 루트에서 이미 설치된 가상환경을 사용하는 경우:

```powershell
.\.venv\Scripts\python.exe -B .\P3-Starter-Pack\python\main.py
```

새 환경에서는 Python 3.10 이상과 uv를 설치한 뒤:

```powershell
cd P3-Starter-Pack/python
uv sync
uv run main.py
```

`CG_SCENE`을 이전에 설정했다면 `Remove-Item Env:CG_SCENE -ErrorAction SilentlyContinue`로 해제합니다. 레벨 1에는 `maze` 정보가 있는 기본 `scene.json`이 필요합니다.

## 플레이

메인 화면에는 스타터팩의 마을이 배경으로 표시됩니다. **시작**을 누른 뒤 레벨 선택 화면에서 **레벨 1**을 누르면 절벽 미로가 시작됩니다. **도움**에서 기본 조작을 볼 수 있고, **종료**를 누르면 게임 창이 닫힙니다.

| 입력 | 동작 |
| --- | --- |
| WASD / 마우스 | 현재 캐릭터 이동 / 1인칭 시점 회전 |
| Alt | 사람 ↔ 앵무새 전환. 각자의 위치와 시선 유지 |
| Space | 사람 점프 / 앵무새 상승 |
| Ctrl | 사람 달리기 |
| Shift | 앵무새 하강 |
| R | 레벨 재시작 |
| Esc | 일시 정지 / 계속하기 |

사람은 미로 입구와 이어진 8m × 8m 시작 방에서, 앵무새는 같은 위치의 6m 상공에서 시작합니다. 앵무새는 1~20m 고도로 비행하며, 높은 곳에서 절벽 너머를 정찰할 수 있습니다. 낮게 비행하거나 내려갈 때에는 절벽과 충돌합니다. 사람은 시작 방과 미로 외곽을 넘어 우회할 수 없습니다.

사람을 조작하는 동안 앵무새는 중력으로 바닥이나 벽 위에 내려앉습니다. 앵무새로 전환하면 하강이 멈추며, 착지한 상태에서는 Space로 다시 이륙할 수 있습니다.

사람을 조작하는 상태로 출구를 지나 지상에 도착하면 완료됩니다. 완료 시 이동과 시간이 멈추며, R로 위치·시선·시간·전환 횟수를 초기화할 수 있습니다. 창 포커스를 잃으면 일시 정지하고 마우스를 해제합니다.

플레이 중 `Esc`를 누르면 일시 정지 메뉴가 열립니다. **조작 안내**에서 기본 조작을 보거나 **메인 화면으로 돌아가기**를 선택할 수 있습니다. 안내 화면에서는 **뒤로** 또는 `Esc`로 일시 정지 메뉴에 돌아오고, 메뉴에서 `Esc`를 누르면 플레이가 계속됩니다. 메인 화면에서 레벨을 다시 열면 시작 지점부터 플레이합니다.

레벨 1에서는 미니맵, B 충돌 영역 표시, M 음소거 단축키, F 공 던지기, E 손 흔들기, 클릭 선택·이동, 마우스 휠 줌, F12 캡처와 옛 데모 재생을 제거했습니다. 발걸음 소리는 유지합니다.

## 미리보기

- [사람 시점](docs/level1-human.png)
- [앵무새 시점](docs/level1-parrot.png)
- [레벨 완료](docs/level1-complete.png)
- [미로 평면도](docs/maze-plan.svg) / [전체 맵](docs/maze-overview.png)

## 맵과 구현

- `scene.json`: 16×22칸 미로와 시작 방, 절벽 모델 393개. 셀 간격 4m, 벽 높이 3.6m, 벽 두께 1m, 통로 폭 3m.
- `assets/models/nature-kit/cliff_block_white.glb`: 미로와 시작 방의 흰색 벽.
- 미로 바깥 숲에는 풀과 꽃이 무리 지어 자라며, 출구 주변은 작은 공터로 열려 있습니다. 시작 방 옆의 단풍나무는 위에서 입구 방향을 찾을 때 표식이 됩니다.
- `python/main.py`: 캐릭터 전환, 입력, 게임 흐름과 재시작.
- `python/level.py`: 출구 판정, 플레이 영역 제한, 진행 상태.
- `python/hud.py`: 목표·조작·현재 캐릭터·완료 안내.
- `tools/maze-layout.json`: 이미지에서 추출한 벽 배치. `1`은 벽이며 위쪽은 -Z.
- `town.json`: 이전 마을 장면 보관본.

팩 폴더에서 `python tools/build_maze.py`로 맵과 평면도를 재생성합니다. 모델의 `scale`에는 단일 배율 또는 `[x, y, z]`를 사용할 수 있습니다.

## 검증

저장소 루트에서:

```powershell
.\.venv\Scripts\python.exe -B P3-Starter-Pack/tools/check_maze.py
.\.venv\Scripts\python.exe -B P3-Starter-Pack/tools/check_level1.py
```

실제 GLB 벽 범위, 시작 방에서 출구까지 해답 경로의 통과, 사람·앵무새의 충돌 차이, 외곽 우회 차단, 초기화와 완료 조건을 확인합니다. 숨김 렌더링 캡처는 `CG_SHOT`과 `CG_SHOT_SEC` 환경변수로 사용할 수 있습니다.

## 웹 스타터

`web/`은 기존 three.js 비교용 스타터이며 이번 Python 레벨 1의 캐릭터 전환·완료 흐름과 별개입니다. 공통 `scene.json`의 미로 배치는 불러오지만 기존 스타터 조작을 사용합니다.

```powershell
cd P3-Starter-Pack
python -m http.server 8000
```

`http://localhost:8000/web/`에서 실행합니다. 마을은 `?scene=town.json`으로 선택합니다. three.js는 CDN 연결이 필요합니다.

에셋 라이선스는 [ASSETS.md](ASSETS.md)를 참고하세요.
