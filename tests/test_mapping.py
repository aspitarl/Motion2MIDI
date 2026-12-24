"""The new mapping functions must give the same numbers as the May 2026 code."""
import copy
import random
from types import SimpleNamespace

import pytest

from m2m.core import mapping
from m2m.core.sim import pose_matrix
from tests.legacy import openvr_utils_2026_05 as old


class FakeOVR:
    def __init__(self):
        self.matrix = pose_matrix(0, 1, 0)
        self.velocity = (0.0, 0.0, 0.0)

    def getDeviceToAbsoluteTrackingPose(self, *a):
        p = SimpleNamespace(bPoseIsValid=True, mDeviceToAbsoluteTracking=self.matrix,
                            vVelocity=SimpleNamespace(v=list(self.velocity)))
        return [p] * 8


def random_pose(rng):
    return (pose_matrix(rng.uniform(-2, 2), rng.uniform(0, 2), rng.uniform(-2, 2),
                        rng.uniform(-180, 180), rng.uniform(-180, 180)),
            (rng.uniform(-3, 3), rng.uniform(-3, 3), rng.uniform(-3, 3)))


@pytest.fixture
def dev():
    ovr = FakeOVR()
    d = old.Device(ovr, 1)
    return ovr, d


def test_pose_matches_old(dev):
    ovr, d = dev
    rng = random.Random(1)
    for _ in range(200):
        ovr.matrix, ovr.velocity = random_pose(rng)
        d.roll_x_factor = rng.choice([1, -1])
        d.roll_y_factor = rng.choice([1, -1])
        d.angle_offsets = {k: rng.uniform(-200, 200) for k in ('yaw', 'pitch', 'roll')}
        new = mapping.pose_from_raw(ovr.matrix, ovr.velocity, d.angle_offsets,
                                    d.roll_x_factor, d.roll_y_factor)
        assert new == pytest.approx(d.get_pose_dict())
        assert list(new) == list(d.get_pose_dict())


def test_angle_zeros_match_old(dev):
    ovr, d = dev
    rng = random.Random(2)
    for _ in range(100):
        ovr.matrix, ovr.velocity = random_pose(rng)
        d.set_angle_zeros()
        raw = mapping.pose_from_raw(ovr.matrix, ovr.velocity, {})
        assert mapping.angle_zero_offsets(raw) == pytest.approx(d.angle_offsets)


def test_range_set_matches_old(dev):
    ovr, d = dev
    rng = random.Random(3)
    ovr.matrix, ovr.velocity = random_pose(rng)
    d.initialize_range_dict()
    pose0 = mapping.pose_from_raw(ovr.matrix, ovr.velocity, d.angle_offsets)
    rd = mapping.new_range_dict(pose0)
    assert rd == d.range_dict
    for _ in range(50):
        ovr.matrix, ovr.velocity = random_pose(rng)
        d.update_range_dict()
        mapping.grow_range_dict(rd, mapping.pose_from_raw(ovr.matrix, ovr.velocity, d.angle_offsets))
    assert rd == d.range_dict
    assert rd['trigger'] == {'min': 0, 'max': 1}


def test_mobile_box_matches_old(dev):
    ovr, d = dev
    rng = random.Random(4)
    for _ in range(50):
        d.range_dict = {k: {'min': rng.uniform(-1, 0), 'max': rng.uniform(0.1, 1)}
                        for k in ('x', 'y', 'z', 'roll')}
        rd = copy.deepcopy(d.range_dict)
        ovr.matrix, ovr.velocity = random_pose(rng)
        d.last_pose_dict = mapping.pose_from_raw(*random_pose(rng), {})
        d.update_range_center()
        mapping.recentre_box(rd, mapping.pose_from_raw(ovr.matrix, ovr.velocity, d.angle_offsets),
                             d.last_pose_dict)
        assert rd == d.range_dict


def test_scaling_matches_old(dev):
    _, d = dev
    rng = random.Random(5)
    for _ in range(2000):
        lo = rng.uniform(-2, 2)
        hi = lo + rng.choice([-1, 1]) * rng.uniform(0.01, 3)
        val = rng.uniform(-4, 4)
        half, inv = rng.random() < 0.5, rng.random() < 0.5
        d.range_dict = {'v': {'min': lo, 'max': hi}}
        assert mapping.scale_dim(val, lo, hi, half, inv) == d.get_scaled_data_dim({'v': val}, 'v', half, inv)


def test_scaled_dict_matches_old(dev):
    ovr, d = dev
    rng = random.Random(6)
    d.enable_haptic = False
    for _ in range(300):
        ovr.matrix, ovr.velocity = random_pose(rng)
        pose = d.get_pose_dict()
        d.range_dict = {k: {'min': v - rng.uniform(0.1, 2), 'max': v + rng.uniform(0.1, 2)}
                        for k, v in pose.items()}
        d.range_dict['trigger'] = {'min': 0, 'max': 1}
        d.enable_half_y = rng.random() < 0.5
        d.invert_dict = {k: rng.random() < 0.3 for k in pose}
        trigger = rng.choice([0.0, 0.5, 1.0])
        cc = {k: 20 + i for i, k in enumerate(list(pose) + ['trigger'])}
        want = d.get_scaled_data_dict(cc, trigger, pose)
        got = {k: mapping.scale_value(k, pose, trigger, d.range_dict, d.invert_dict.get(k, False),
                                      d.enable_half_y) for k in cc}
        assert got == want


def test_zero_width_range_gives_zero():
    assert mapping.scale_dim(1.0, 0.5, 0.5) == 0


def test_input_state():
    s = mapping.input_state(0.3, True, 2)
    assert s['button'] == 'b' and s['enable_send'] and s['trigger'] == 0.3
    assert mapping.input_state(0, True, 4)['button'] == 'a'
    assert mapping.input_state(0, False, 0, invert_toggle=True)['enable_send']
    assert not mapping.input_state(0, True, 0, invert_toggle=True)['enable_send']


@pytest.mark.parametrize('at', [(1.5, 1.2, 0.8), (-1.5, -0.6, -1.0), (0.0, 0.0, 0.0)])
def test_moved_is_the_same_everywhere(at):
    rest = pose_matrix(*at, yaw_deg=170, roll_deg=-80)
    assert not mapping.moved(rest, rest, 0.01, 3)
    for axis in range(3):
        for step, expect in ((0.005, False), (-0.005, False), (0.02, True), (-0.02, True)):
            p = list(at)
            p[axis] += step
            assert mapping.moved(pose_matrix(*p, yaw_deg=170, roll_deg=-80), rest, 0.01, 3) is expect
    assert not mapping.moved(pose_matrix(*at, yaw_deg=170, roll_deg=-79), rest, 0.01, 3)
    assert mapping.moved(pose_matrix(*at, yaw_deg=170, roll_deg=-75), rest, 0.01, 3)
    assert mapping.moved(pose_matrix(*at, yaw_deg=-175, roll_deg=-80), rest, 0.01, 3)
