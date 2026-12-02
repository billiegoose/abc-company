"""Editor preview/inspector for the demand-driven contract, not a cycle model."""
from fpga.demand import GLYPH_HEIGHT, Program, TextRenderer, execute, snapshot, visual_lines
from fpga.font_v2 import load_scene_font
from fpga.image import rgb444


def rasterize(scene):
    font = load_scene_font(scene)
    texts, buffers = [], {}
    for text in scene.get('texts', []):
        pointer = str(text.get('buffer_ptr', ''))
        points = snapshot(scene.get('textBuffers', {}), pointer, text.get('buffer_length'))
        for row, (first, end, width) in enumerate(visual_lines(points, text['w'], font)):
            offset = row*GLYPH_HEIGHT
            height = min(GLYPH_HEIGHT, text['h']-offset)
            if height <= 0:
                break
            if width:
                key = f'{pointer}:{len(texts)}'
                buffers[key] = ''.join(map(chr, points[first:end]))
                texts.append(dict(text, y=text['y']+offset, w=width, h=height,
                                  buffer_ptr=key, buffer_length=None, source_pointer=pointer))
    machine = Program(dict(scene, texts=texts, textBuffers=buffers))
    source_pointers = {text['buffer_ptr']: text['source_pointer'] for text in texts}
    renderer = TextRenderer(machine.buffers, font)
    program = []
    for y, events in sorted(machine.events.items()):
        if y > machine.height:
            continue
        program.append(dict(op='WAIT_Y', y=y))
        for op, n in events:
            if op == 'ENTER':
                body = dict(id=n.key, x=n.left, y=n.top, w=n.width, h=n.height,
                            layer=n.layer, buffer_ptr=source_pointers.get(n.pointer, n.pointer))
                program.append(dict(op='ENTER_TEXT' if n.text else 'ENTER_SOLID',
                                    **({'text': body} if n.text else {'rect': body})))
            else:
                program.append(dict(op=op, id=n.key))
    program.extend([dict(op='WAIT_Y', y=machine.height), dict(op='HALT')])
    palette = []
    for raw in scene['palette']:
        c = rgb444(raw)
        palette.append('#'+''.join(f'{((c >> s) & 15)*17:02x}' for s in (8, 4, 0)))
    pc = 0
    scanlines, logs = [], []
    for y in range(machine.height):
        changes = machine.advance(y)
        executed = []
        while pc < len(program):
            ins = program[pc]
            if ins['op'] == 'HALT' or (ins['op'] == 'WAIT_Y' and ins['y'] > y):
                break
            executed.append(dict(pc=pc, ins=ins))
            pc += 1
        instructions = machine.instructions()
        edges = [dict(key=f'{ins.op}:{ins.left}', op=ins.op, x=ins.left,
                      width=ins.right-ins.left, layer=ins.layer, background=ins.background,
                      delta=0, shape=None if ins.node is None else ins.node.key,
                      buffer_ptr=None if ins.node is None else source_pointers[ins.node.pointer],
                      row=None if ins.node is None else ins.node.row)
                 for ins in instructions]
        row = execute(instructions, renderer)
        renderer.evaluations.clear()
        scanlines.append(dict(y=y, row=row, edges=edges, palette=list(palette),
                              events=len(edges), edits=len(changes), executed=executed,
                              changes=[dict(op=op, key=key) for op, key in changes], pc=pc))
        logs.append(dict(y=y, events=len(edges), edits=len(changes)))
    return dict(program=program, scanlines=scanlines, logs=logs,
                totalEvents=sum(r['events'] for r in logs), totalEdits=sum(r['edits'] for r in logs))
