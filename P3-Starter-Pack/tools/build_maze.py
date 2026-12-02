"""Build the shared cliff maze: python tools/build_maze.py (standard library only)."""
import json
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build():
    layout = json.loads((ROOT / 'tools/maze-layout.json').read_text(encoding='utf-8'))
    cols, rows = layout['columns'], layout['rows']
    h, v = layout['horizontal'], layout['vertical']
    cell, thick, height = (layout[k] for k in ('cellSize', 'wallThickness', 'wallHeight'))
    assert len(h) == rows + 1 and all(len(line) == cols for line in h)
    assert len(v) == rows and all(len(line) == cols + 1 for line in v)
    assert all(set(line) <= {'0', '1'} for line in h + v)
    assert h[0] == h[-1] == '1' * cols
    assert [r for r in range(rows) if v[r][0] == '0'] == [0]
    assert [r for r in range(rows) if v[r][-1] == '0'] == [rows - 1]

    # Validate the traced image before writing any scene: all cells must connect.
    start, end = (0, 0), (cols - 1, rows - 1)
    queue, previous = deque([start]), {start: None}
    while queue:
        x, z = queue.popleft()
        for nx, nz, wall in ((x - 1, z, v[z][x]), (x + 1, z, v[z][x + 1]),
                             (x, z - 1, h[z][x]), (x, z + 1, h[z + 1][x])):
            q = (nx, nz)
            if 0 <= nx < cols and 0 <= nz < rows and wall == '0' and q not in previous:
                previous[q] = (x, z)
                queue.append(q)
    assert end in previous, 'The exit is disconnected from the entrance'
    assert len(previous) == cols * rows, f'Only {len(previous)} cells are reachable'
    route, q = [], end
    while q is not None:
        route.append(q)
        q = previous[q]
    route.reverse()

    def point(x, z):
        return [round((x - cols / 2) * cell, 4), 0, round((z - rows / 2) * cell, 4)]

    room_size = layout['startRoomCells']
    room_left, room_top = -room_size, 0.5 - room_size / 2
    room_bottom = room_top + room_size
    spawn = point(room_left / 2, 0.5)
    scene = json.loads((ROOT / 'town.json').read_text(encoding='utf-8'))
    scene['kitScale']['nature-kit'] = 1
    scene['ground'] = {'size': 112, 'color': '#8f9d72'}
    scene['camera'] = {'yaw': -90}
    scene['player']['pos'] = spawn
    scene['player']['rotY'] = 90
    scene['parrot']['pos'] = spawn.copy()
    scene['parrot']['pos'][1] = 6
    scene['parrot']['rotY'] = 90
    props, segments = [], []

    def wall(x1, z1, x2, z2, outer):
        horizontal = z1 == z2
        length = cell * (abs(x2 - x1) if horizontal else abs(z2 - z1))
        pos = point((x1 + x2) / 2, (z1 + z2) / 2)
        pos[1] = round(height * 0.05, 4)  # GLB's base sits at local y=-0.05.
        model = 'cliff_block_stone' if outer else 'cliff_block_rock'
        props.append({'model': f'nature-kit/{model}.glb', 'pos': pos,
                      'rotY': 0 if horizontal else 90,
                      'scale': [length + thick, height, thick]})
        segments.append((x1, z1, x2, z2))

    for z, line in enumerate(h):
        for x, bit in enumerate(line):
            if bit == '1':
                wall(x, z, x + 1, z, z in (0, rows))
    for z, line in enumerate(v):
        for x, bit in enumerate(line):
            if bit == '1':
                wall(x, z, x, z + 1, x in (0, cols))
    wall(room_left, room_top, 0, room_top, True)
    wall(room_left, room_bottom, 0, room_bottom, True)
    wall(room_left, room_top, room_left, room_bottom, True)
    # The existing maze perimeter closes the east side below the doorway.
    wall(0, room_top, 0, 0, True)
    scene['props'] = props
    hint_x, hint_z = layout['switchHintCell']
    scene['maze'] = {'source': 'Miro.jpg', 'columns': cols, 'rows': rows,
                     'cellSize': cell, 'wallHeight': height, 'wallThickness': thick,
                     'entrance': point(-0.7, 0.5), 'exit': point(cols + 0.7, rows - 0.5),
                     'startRoom': {'min': point(room_left, room_top), 'max': point(0, room_bottom)},
                     'switchHint': point(hint_x + 0.5, hint_z + 0.5),
                     'solutionCells': route}
    (ROOT / 'scene.json').write_text(json.dumps(scene, indent=2) + '\n', encoding='utf-8')

    # A north-up plan for comparing the traced topology with the supplied image.
    svg_left = room_left - 1
    svg_width = cols + 1 - svg_left
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{svg_left} -1 {svg_width} {rows + 2}">',
           f'<rect x="{svg_left}" y="-1" width="{svg_width}" height="{rows + 2}" fill="#edf0e4"/>',
           '<g stroke="#315750" stroke-width="0.25" stroke-linecap="square">']
    svg.extend(f'<path d="M {x1} {z1} L {x2} {z2}"/>' for x1, z1, x2, z2 in segments)
    svg += ['</g>', f'<circle cx="{room_left / 2}" cy="0.5" r="0.23" fill="#29a574"/>',
            f'<circle cx="{cols + 0.5}" cy="{rows - 0.5}" r="0.23" fill="#e4a13c"/>', '</svg>']
    (ROOT / 'docs/maze-plan.svg').write_text('\n'.join(svg), encoding='utf-8')
    print(f'{cols} x {rows}: {len(props)} cliff walls, {len(previous)} reachable cells, '
          f'{len(route) - 1} steps to exit; corridor clearance {cell - thick:g} m')


if __name__ == '__main__':
    build()
