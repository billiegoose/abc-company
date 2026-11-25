# pyright: reportInvalidTypeForm=none
"""One 1024-word font BRAM, with writes on A and one-clock reads on both ports."""
from pypeline import *
from ram import make_ram, RamConfig, ram_vhdl_text, ram_model_class


def make_font_v2_rom(words=None, *, packed=False):
    elem_t = uint36_t if packed else uint32_t
    reference, out_t = make_ram(elem_t, 1024, ports=('rw', 'r'), read_latency=1, init=words)
    cfg = RamConfig('anana_font_v2_rom', elem_t, 1024, ('rw', 'r'), 1, 0, 0, words, False)
    body = ram_vhdl_text(cfg, handshake=False)
    body = body.replace('\nbegin\n', '\nattribute ram_style : string;\n'
                        'attribute ram_style of ram_mem : signal is "block";\nbegin\n', 1)
    input_t, input1_t = reference.p0_in_t, reference.p1_in_t
    model = ram_model_class(cfg, False, reference.out_ts, out_t)
    if packed:
        for port in range(2):
            old = f'ram_p{port}_en <= CLOCK_ENABLE(0);'
            assert body.count(old) == 1
            body = body.replace(old, f'ram_p{port}_en <= CLOCK_ENABLE(0) and p{port}.valid(0);')

        class HeldReadModel(model):
            def __deepcopy__(self, memo):
                clone = super().__deepcopy__(memo)
                clone.__class__ = HeldReadModel
                return clone

            def __call__(self, p0, p1):
                old = [stage[0] for stage in self.stages]
                out = super().__call__(p0, p1)
                for i, req in enumerate((p0, p1)):
                    if not req.valid:
                        self.stages[i][0] = old[i]
                return out

        model = HeldReadModel

    @pipeline_latency(1)
    def font_v2_rom(p0: input_t, p1: input1_t) -> out_t:
        vhdl(body)

    sim_model(font_v2_rom)(model)
    font_v2_rom.p0_in_t = input_t
    font_v2_rom.p1_in_t = input1_t
    return font_v2_rom
