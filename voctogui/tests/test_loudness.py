import math

import numpy as np

from types import SimpleNamespace

from voctogui.lib.loudness import (
    ShortTermLoudness, TruePeakMeter, stream_groups)


def _tone(freq, amplitude, seconds, sample_rate, channels=1):
    t = np.arange(int(seconds * sample_rate)) / sample_rate
    tone = amplitude * np.sin(2 * np.pi * freq * t)
    return np.repeat(tone[:, np.newaxis], channels, axis=1).astype(np.float32)


def _feed_in_chunks(meter, frames, chunk=480):
    values = None
    for start in range(0, len(frames), chunk):
        values = meter.process(frames[start:start + chunk])
    return values


def test_short_term_lufs_matches_reference_tone():
    meter = ShortTermLoudness(48000, 1)
    values = _feed_in_chunks(meter, _tone(997, 0.1, 5.0, 48000))
    assert math.isclose(values[0], -23.01, abs_tol=0.1)


def test_high_frequency_tone_is_k_weighted():
    meter = ShortTermLoudness(48000, 1)
    values = _feed_in_chunks(meter, _tone(10000, 0.1, 5.0, 48000))
    assert math.isclose(values[0], -19.66, abs_tol=0.15)


def test_short_term_is_unavailable_before_three_seconds():
    meter = ShortTermLoudness(48000, 1)
    values = _feed_in_chunks(meter, _tone(997, 0.1, 2.0, 48000))
    assert values == [float('-inf')]


def test_silence_reads_minus_infinity():
    meter = ShortTermLoudness(48000, 1)
    values = _feed_in_chunks(
        meter, np.zeros((48000 * 4, 1), dtype=np.float32))
    assert values == [float('-inf')]


def test_channels_are_measured_independently():
    meter = ShortTermLoudness(48000, 2)
    frames = _tone(997, 0.1, 5.0, 48000, channels=2)
    frames[:, 1] = 0.0
    values = _feed_in_chunks(meter, frames)
    assert math.isclose(values[0], -23.01, abs_tol=0.1)
    assert values[1] == float('-inf')


def test_default_groups_measure_channels_independently():
    frames = _tone(997, 0.1, 5.0, 48000, channels=2)
    values = _feed_in_chunks(ShortTermLoudness(48000, 2), frames)
    assert math.isclose(values[0], -23.01, abs_tol=0.1)
    assert math.isclose(values[1], -23.01, abs_tol=0.1)


def test_grouped_stereo_channels_match_program_loudness():
    frames = _tone(997, 0.1, 5.0, 48000, channels=2)
    meter = ShortTermLoudness(48000, 2, groups=[[0, 1]])
    values = _feed_in_chunks(meter, frames)
    assert len(values) == 1
    assert math.isclose(values[0], -20.0, abs_tol=0.1)


def test_group_sums_power_not_average():
    frames = _tone(997, 0.1, 5.0, 48000, channels=2)
    frames[:, 1] = 0.0
    meter = ShortTermLoudness(48000, 2, groups=[[0, 1]])
    values = _feed_in_chunks(meter, frames)
    assert len(values) == 1
    assert math.isclose(values[0], -23.01, abs_tol=0.1)


def test_separate_groups_are_measured_independently():
    frames = _tone(997, 0.1, 5.0, 48000, channels=2)
    meter = ShortTermLoudness(48000, 2, groups=[[0], [1]])
    values = _feed_in_chunks(meter, frames)
    assert len(values) == 2
    assert math.isclose(values[0], -23.01, abs_tol=0.1)
    assert math.isclose(values[1], -23.01, abs_tol=0.1)


def test_supports_44_1_khz():
    meter = ShortTermLoudness(44100, 1)
    values = _feed_in_chunks(meter, _tone(997, 0.1, 5.0, 44100))
    assert math.isclose(values[0], -23.01, abs_tol=0.1)


def test_incremental_and_single_shot_processing_agree():
    frames = _tone(997, 0.1, 4.0, 48000)
    single = ShortTermLoudness(48000, 1).process(frames)
    chunked = _feed_in_chunks(ShortTermLoudness(48000, 1), frames)
    assert math.isclose(single[0], chunked[0], abs_tol=1e-6)


def test_true_peak_detects_intersample_peak():
    # fs/4 sine at 45 degrees: samples are at +-0.707 * 0.95, the real peak
    # is 0.95 (-0.45 dBTP), above the -1 dBTP threshold.
    fs = 48000
    t = np.arange(fs) / fs
    frames = (0.95 * np.sin(2 * np.pi * 12000 * t + np.pi / 4)
              ).astype(np.float32)[:, np.newaxis]
    meter = TruePeakMeter(fs, 1)
    assert meter.process(frames) == [True]


def test_true_peak_quiet_tone_does_not_clip():
    meter = TruePeakMeter(48000, 1)
    assert meter.process(_tone(997, 0.1, 1.0, 48000)) == [False]


def test_true_peak_holds_clip_for_two_seconds():
    meter = TruePeakMeter(48000, 1)
    first = np.zeros((48000, 1), dtype=np.float32)
    first[0, 0] = 1.0
    assert meter.process(first) == [True]
    one_second = np.zeros((48000, 1), dtype=np.float32)
    assert meter.process(one_second) == [True]
    assert meter.process(one_second) == [False]


def test_true_peak_channels_are_independent():
    meter = TruePeakMeter(48000, 2)
    frames = np.zeros((48000, 2), dtype=np.float32)
    frames[:, 0] = 1.0
    assert meter.process(frames) == [True, False]


def _streams(*names):
    return [SimpleNamespace(name=name) for name in names]


def test_stream_groups_group_channels_by_stream_name():
    streams = _streams('cam1', 'cam1', 'cam2', 'cam2')
    assert stream_groups(streams, 4) == [[0, 1], [2, 3]]


def test_stream_groups_ignore_channels_past_meter_count():
    streams = _streams('cam1', 'cam1', 'cam2', 'cam2')
    assert stream_groups(streams, 2) == [[0, 1]]


def test_stream_groups_fall_back_to_singletons_without_streams():
    assert stream_groups([], 2) == [[0], [1]]


def test_stream_groups_join_non_adjacent_channels_of_one_stream():
    streams = _streams('cam1', 'cam2', 'cam1')
    assert stream_groups(streams, 3) == [[0, 2], [1]]
