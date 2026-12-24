"""Pure mapping maths: raw tracking data to pose values to 0-127 CC values.

No Qt and no openvr here. The formulas are copied from the May 2026
openvr_utils.Device code (tag state-2026-05-before-claude) and pinned by
tests/test_mapping.py, so behaviour stays the same.
"""
import math

from m2m.core.custom_mappings import CUSTOM_EQUATIONS

MIDI_CC_MAX = 127
RANGE_SET_BUTTON = 'b'
SEND_DATA_BUTTON = 'a'
ANGLE_DIMS = ('yaw', 'pitch', 'roll')
POSITION_DIMS = ('x', 'y', 'z')


def convert_to_euler(pose_mat, roll_x_factor=1, roll_y_factor=1):
    """3x4 device-to-absolute matrix to [x, y, z, yaw, pitch, roll] (degrees)."""
    t1 = 180 / math.pi * math.atan2(roll_y_factor * pose_mat[1][0], roll_x_factor * pose_mat[0][0])
    t2 = 180 / math.pi * math.atan2(pose_mat[2][0], pose_mat[0][0])
    t3 = 180 / math.pi * math.atan2(pose_mat[2][1], pose_mat[2][2])
    return [pose_mat[0][3], pose_mat[1][3], pose_mat[2][3], t2, t3, t1]


def pose_from_raw(matrix, velocity, angle_offsets, roll_x_factor=1, roll_y_factor=1,
                  equations=None):
    """Build the pose dict the mappings use (same keys and order as before)."""
    p = convert_to_euler(matrix, roll_x_factor=roll_x_factor, roll_y_factor=roll_y_factor)
    vx, vy, vz = float(velocity[0]), float(velocity[1]), float(velocity[2])
    pose = {
        'x': p[0], 'y': p[1], 'z': p[2],
        'yaw': p[3], 'pitch': p[4], 'roll': p[5],
        'vx': vx, 'vy': vy, 'vz': vz,
        'velocity': math.sqrt(vx * vx + vy * vy + vz * vz),
    }
    for dim in ANGLE_DIMS:
        pose[dim] = (pose[dim] + angle_offsets.get(dim, 0)) % 360
    for key, func in (CUSTOM_EQUATIONS if equations is None else equations).items():
        try:
            pose[key] = func(pose)
        except Exception:
            pose[key] = 0.0
    return pose


def angle_zero_offsets(raw_angles):
    """Offsets computed by range set from the angles read with zero offsets.

    Copied as is from Device.set_angle_zeros. Note: for an angle <= 180 the
    result is not centred on 180 (180 + 2a); kept unchanged on purpose and
    flagged in docs/rework-spec.md.
    """
    offsets = {}
    for dim in ANGLE_DIMS:
        a = raw_angles[dim]
        offsets[dim] = 180 - a if a > 180 else 180 + a
    return offsets


def input_state(trigger, trackpad_touched, buttons_pressed, invert_toggle=False):
    """Raw controller buttons to the simple input dict used by the engine."""
    grip = bool(buttons_pressed >> 2 & 1)
    if buttons_pressed in (2, 6):
        button = 'b'
    elif grip:
        button = 'a'
    else:
        button = None
    return {
        'trigger': trigger,
        'trackpad_touched': bool(trackpad_touched),
        'grip_button': grip,
        'ulButtonPressed': buttons_pressed,
        'button': button,
        'enable_send': (not trackpad_touched) if invert_toggle else bool(trackpad_touched),
    }


def new_range_dict(pose):
    """Start of range set: every dim min = max = current value; trigger 0..1."""
    rd = {dim: {'min': pose[dim], 'max': pose[dim]} for dim in pose}
    rd['trigger'] = {'min': 0, 'max': 1}
    return rd


def grow_range_dict(range_dict, pose):
    for dim in pose:
        if dim not in range_dict:
            range_dict[dim] = {'min': pose[dim], 'max': pose[dim]}
        elif pose[dim] < range_dict[dim]['min']:
            range_dict[dim]['min'] = pose[dim]
        elif pose[dim] > range_dict[dim]['max']:
            range_dict[dim]['max'] = pose[dim]


def recentre_box(range_dict, pose, last_pose):
    """Mobile box mode: move the x/y/z box so the controller keeps its place in it."""
    for dim in POSITION_DIMS:
        if dim not in range_dict:
            continue
        lo, hi = range_dict[dim]['min'], range_dict[dim]['max']
        centre = (hi + lo) / 2
        offset = last_pose[dim] - centre
        new_centre = pose[dim] - offset
        size = hi - lo
        range_dict[dim]['min'] = new_centre - size / 2
        range_dict[dim]['max'] = new_centre + size / 2


def curve_quad(cc_val, curve_amt):
    cc_val = cc_val / 127
    return 127 * (cc_val + curve_amt * (cc_val - cc_val ** 2))


def scale_dim(value, lo, hi, half_mode=False, invert=False):
    """One pose value to 0-127. A zero-width range gives 0 (the old code raised)."""
    length = hi - lo
    if length == 0:
        return 0
    rel = value - lo
    if half_mode:
        half = length / 2
        if rel > half:
            rel = length - rel
        scaled = rel / half * MIDI_CC_MAX
    else:
        scaled = rel / length * MIDI_CC_MAX
    if invert:
        scaled = MIDI_CC_MAX - scaled
    scaled = max(0, min(MIDI_CC_MAX, scaled))
    return int(curve_quad(scaled, 1))


def scale_value(dim, pose, trigger, range_dict, invert=False, enable_half_y=False):
    if dim == 'trigger':
        return int(trigger) * MIDI_CC_MAX
    half_mode = (dim == 'y') and (trigger == 1) if enable_half_y else False
    r = range_dict[dim]
    return scale_dim(pose[dim], r['min'], r['max'], half_mode, invert)


def moved(matrix, rest, min_distance, min_degrees):
    """True if the device is further than min_distance (m) or min_degrees from the rest matrix.

    Works on the raw 3x4 matrices, so it is the same everywhere in the room and in every direction.
    (The old check divided by the position: it never saw motion at negative x/y/z, and ignored turning.)
    """
    if sum((matrix[r][3] - rest[r][3]) ** 2 for r in range(3)) > min_distance ** 2:
        return True
    # trace(R1^T R2) = 1 + 2 cos(angle between them)
    trace = sum(matrix[r][c] * rest[r][c] for r in range(3) for c in range(3))
    return trace < 1 + 2 * math.cos(math.radians(min_degrees))


def distance_cc(pose_a, pose_b, dist_range, invert):
    d = math.sqrt(sum((pose_a[k] - pose_b[k]) ** 2 for k in POSITION_DIMS))
    cc = int(d / dist_range * 127)
    cc = max(0, min(127, cc))
    return d, (127 - cc) if invert else cc
