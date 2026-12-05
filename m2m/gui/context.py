"""App-wide services for the GUI: the engine and the list of MIDI output ports.

init() is called once by app.py (or by tests). Widgets call get().
"""
from m2m.core.engine import Engine
from m2m.core.midi_out import ListSink, MidoSink, PortPool

MIDI_EXCLUDE_PORTS = ['Microsoft GS Wavetable Synth']
FAKE_PORTS = ['Left Controller 3', 'Right Controller 4', 'Contr Distance 4', 'Sim Port 1']


class AppContext:
    def __init__(self, engine, fake_midi=False):
        self.engine = engine
        self.fake_midi = fake_midi

    def output_names(self):
        if self.fake_midi:
            return list(FAKE_PORTS)
        import mido
        return [p for p in mido.get_output_names() if not any(e in p for e in MIDI_EXCLUDE_PORTS)]

    def input_names(self):
        if self.fake_midi:
            return []
        import mido
        return mido.get_input_names()


_ctx = None


def init(sim=False, fake_midi=False, source=None):
    """Create the engine. sim=True uses fake controllers; fake_midi=True uses no real ports."""
    global _ctx
    if source is None:
        if sim:
            from m2m.core.sim import SimSource
            source = SimSource()
        else:
            from m2m.core.tracking import OpenVRSource
            source = OpenVRSource()
    pool = PortPool(opener=ListSink if fake_midi else MidoSink)
    engine = Engine(source, port_pool=pool)
    engine.start()
    _ctx = AppContext(engine, fake_midi=fake_midi)
    return _ctx


def get():
    if _ctx is None:
        raise RuntimeError("m2m.gui.context.init() has not been called")
    return _ctx


def shutdown():
    global _ctx
    if _ctx is not None:
        _ctx.engine.stop()
        _ctx = None
