import math

import numpy as np

from voctogui.lib.goniometer import GonioMeter, GonioTrail


def _stereo_tone(left, right, seconds=0.5, sample_rate=48000):
    t = np.arange(int(seconds * sample_rate)) / sample_rate
    wave = np.sin(2 * np.pi * 440 * t).astype(np.float32)
    return np.stack([left * wave, right * wave], axis=1)


def test_mono_tone_is_a_vertical_line_with_positive_correlation():
    meter = GonioMeter(48000)
    points, correlation = meter.process(_stereo_tone(0.5, 0.5))
    assert np.allclose(points[:, 0], 0.0, atol=1e-6)
    assert np.max(np.abs(points[:, 1])) > 0.3
    assert math.isclose(correlation, 1.0, abs_tol=1e-6)


def test_antiphase_tone_is_a_horizontal_line_with_negative_correlation():
    meter = GonioMeter(48000)
    points, correlation = meter.process(_stereo_tone(0.5, -0.5))
    assert np.allclose(points[:, 1], 0.0, atol=1e-6)
    assert np.max(np.abs(points[:, 0])) > 0.3
    assert math.isclose(correlation, -1.0, abs_tol=1e-6)


def test_uncorrelated_channels_have_near_zero_correlation():
    rng = np.random.default_rng(1)
    frames = rng.standard_normal((48000, 2)).astype(np.float32) * 0.2
    meter = GonioMeter(48000)
    _, correlation = meter.process(frames)
    assert abs(correlation) < 0.05


def test_silence_has_zero_correlation_and_no_points():
    meter = GonioMeter(48000)
    points, correlation = meter.process(np.zeros((4800, 2), dtype=np.float32))
    assert correlation == 0.0
    assert len(points) == 0


def test_mono_input_is_treated_as_equal_left_and_right():
    frames = np.sin(np.arange(4800) * 0.1).astype(np.float32)[:, np.newaxis]
    meter = GonioMeter(48000, channels=1)
    points, correlation = meter.process(frames)
    assert np.allclose(points[:, 0], 0.0, atol=1e-6)
    assert math.isclose(correlation, 1.0, abs_tol=1e-6)


def test_points_are_bounded_and_decimated():
    frames = np.full((48000, 2), 3.0, dtype=np.float32)
    frames[:, 1] = 0.0
    meter = GonioMeter(48000)
    points, _ = meter.process(frames)
    assert len(points) <= GonioMeter.MAX_POINTS
    assert np.all(points >= -1.0)
    assert np.all(points <= 1.0)


def test_correlation_uses_a_sliding_window():
    meter = GonioMeter(48000, window_seconds=0.25)
    meter.process(_stereo_tone(0.5, 0.5, seconds=0.25))
    _, correlation = meter.process(_stereo_tone(0.5, -0.5, seconds=1.0))
    assert correlation < -0.9


def test_trail_plots_center_as_small_block():
    trail = GonioTrail(100)
    trail.plot(np.array([[0.0, 0.0]], dtype=np.float32))
    assert trail.data[50, 50] == 255
    assert trail.data[51, 51] == 255
    assert trail.data[0, 0] == 0


def test_trail_clips_out_of_range_points_to_the_edge():
    trail = GonioTrail(100)
    trail.plot(np.array([[5.0, 5.0], [-5.0, -5.0]], dtype=np.float32))
    assert trail.data[0, -1] == 255
    assert trail.data[-1, 0] == 255


def test_trail_fades_in_place():
    trail = GonioTrail(100)
    trail.plot(np.array([[0.0, 0.0]], dtype=np.float32))
    before = trail.data
    trail.fade()
    assert trail.data is before
    assert trail.data[50, 50] == 255 - (255 >> GonioTrail.FADE_SHIFT)
    trail.fade()
    assert trail.data[50, 50] < 255 - (255 >> GonioTrail.FADE_SHIFT)


def test_trail_resize_allocates_new_buffer():
    trail = GonioTrail(100)
    trail.plot(np.array([[0.0, 0.0]], dtype=np.float32))
    trail.resize(40)
    assert trail.data.shape == (40, 40)
    assert trail.data.max() == 0


def test_trail_stride_is_four_byte_aligned():
    trail = GonioTrail(101)
    assert trail.stride == 104
    assert trail.data.shape == (101, 104)
    trail.plot(np.array([[0.0, 0.0]], dtype=np.float32))
    assert trail.data[50, 50] == 255
    assert trail.data[:, 101:].max() == 0


def test_trail_ignores_empty_points():
    trail = GonioTrail(100)
    trail.plot(np.zeros((0, 2), dtype=np.float32))
    assert trail.data.max() == 0
