"""Settings objects and file formats (tracker presets and snapshots, schema 1).

Files keep their current JSON layout. Unknown keys are carried along so a
load followed by a save gives the same data.
"""
import json
from dataclasses import dataclass, field, replace

ROW_KEYS = ('dim', 'CC', 'send', 'solo', 'min_range', 'max_range', 'invert')
SETTINGS_KEYS = ('dataframe', 'half_y_mode', 'roll_x_factor', 'roll_y_factor', 'haptic',
                 'invert_toggle', 'mobile_box_mode', 'message_sleep_time',
                 'timeout_tolerance', 'timeout_time', 'resend_ms')


@dataclass(frozen=True)
class MappingRow:
    dim: str
    cc: int
    send: bool = True
    solo: bool = False
    min_range: float = 0.0
    max_range: float = 1.0
    invert: bool = False

    @classmethod
    def from_dict(cls, d):
        return cls(dim=str(d['dim']), cc=int(d['CC']), send=bool(d.get('send', True)),
                   solo=bool(d.get('solo', False)), min_range=d.get('min_range', 0.0),
                   max_range=d.get('max_range', 1.0), invert=bool(d.get('invert', False)))

    def to_dict(self):
        return {'dim': self.dim, 'CC': self.cc, 'send': self.send, 'solo': self.solo,
                'min_range': self.min_range, 'max_range': self.max_range, 'invert': self.invert}


@dataclass(frozen=True)
class ControllerSettings:
    """One controller's mapping table and options (a tracker preset)."""
    rows: tuple = ()
    half_y_mode: bool = False
    roll_x_flip: bool = False
    roll_y_flip: bool = False
    haptic: bool = False
    invert_toggle: bool = False
    mobile_box_mode: bool = False
    send_interval_ms: int = 20
    timeout_tolerance: float = 0.02
    timeout_s: float = 10
    resend_ms: int = None          # new, optional: resend unchanged values this often
    extra: dict = field(default_factory=dict, compare=False)

    @classmethod
    def from_dict(cls, d):
        d = d or {}
        return cls(
            rows=tuple(MappingRow.from_dict(r) for r in d.get('dataframe', [])),
            half_y_mode=bool(d.get('half_y_mode', False)),
            roll_x_flip=bool(d.get('roll_x_factor', False)),
            roll_y_flip=bool(d.get('roll_y_factor', False)),
            haptic=bool(d.get('haptic', False)),
            invert_toggle=bool(d.get('invert_toggle', False)),
            mobile_box_mode=bool(d.get('mobile_box_mode', False)),
            send_interval_ms=d.get('message_sleep_time', 20),
            timeout_tolerance=d.get('timeout_tolerance', 0.02),
            timeout_s=d.get('timeout_time', 10),
            resend_ms=d.get('resend_ms'),
            extra={k: v for k, v in d.items() if k not in SETTINGS_KEYS},
        )

    def to_dict(self):
        d = {
            'dataframe': [r.to_dict() for r in self.rows],
            'half_y_mode': self.half_y_mode,
            'roll_x_factor': self.roll_x_flip,
            'roll_y_factor': self.roll_y_flip,
            'haptic': self.haptic,
            'invert_toggle': self.invert_toggle,
            'mobile_box_mode': self.mobile_box_mode,
            'message_sleep_time': self.send_interval_ms,
            'timeout_tolerance': self.timeout_tolerance,
            'timeout_time': self.timeout_s,
        }
        if self.resend_ms is not None:
            d['resend_ms'] = self.resend_ms
        d.update(self.extra)
        return d

    def with_(self, **kw):
        return replace(self, **kw)

    def cc_map(self):
        """dim -> CC for rows that send. With a solo row, only that row sends.

        CC 0 is skipped, as in the old code (a CC of 0 meant 'off').
        """
        soloed = [r for r in self.rows if r.solo]
        rows = soloed[:1] if soloed else [r for r in self.rows if r.send]
        return {r.dim: r.cc for r in rows if r.cc}

    def invert_map(self):
        return {r.dim: r.invert for r in self.rows}

    def range_rows(self):
        return {r.dim: {'min': r.min_range, 'max': r.max_range} for r in self.rows}

    def with_ranges(self, range_dict):
        """Copy with min/max of each row taken from range_dict where present."""
        rows = tuple(
            replace(r, min_range=range_dict[r.dim]['min'], max_range=range_dict[r.dim]['max'])
            if r.dim in range_dict else r
            for r in self.rows)
        return replace(self, rows=rows)


@dataclass(frozen=True)
class DistanceConfig:
    controller_a: str = None       # controller slot name, e.g. "Controller 1"
    controller_b: str = None
    require_a: bool = True
    require_b: bool = True
    port: str = None
    cc: int = 30
    channel: int = 3               # 0-based; 3 is MIDI channel 4 (the old fixed value)
    interval_ms: int = 5
    range_m: float = 1.5
    invert: bool = True
    enabled: bool = False


def load_json(path):
    with open(path, 'r', encoding='utf-8') as fh:
        return json.load(fh)


def save_json(path, data):
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, indent=4)


def load_preset(path):
    return ControllerSettings.from_dict(load_json(path))


def save_preset(path, settings):
    save_json(path, settings.to_dict())


def snapshot_settings(snapshot):
    """ControllerSettings for each controller in a snapshot dict, in slot order."""
    return [ControllerSettings.from_dict(c.get('settings_data', {}))
            for c in snapshot.get('controllers', [])]
