import collections
import math

import numpy as np
from scipy.signal import firwin, lfilter, sosfilt


def k_weighting_sos(sample_rate):
    """BS.1770 K-weighting filter as second-order sections.

    Coefficients are derived from the analog prototype with the bilinear
    transform, as libebur128 does, so arbitrary sample rates are supported.
    """
    # Stage 1: high-shelf pre-filter.
    f0 = 1681.974450955533
    gain = 3.999843853973347
    q = 0.7071752369554196
    k = math.tan(math.pi * f0 / sample_rate)
    vh = 10.0 ** (gain / 20.0)
    vb = vh ** 0.4996667741545416
    a0 = 1.0 + k / q + k * k
    shelf = [
        (vh + vb * k / q + k * k) / a0,
        2.0 * (k * k - vh) / a0,
        (vh - vb * k / q + k * k) / a0,
        1.0,
        2.0 * (k * k - 1.0) / a0,
        (1.0 - k / q + k * k) / a0,
    ]

    # Stage 2: RLB high-pass.
    f0 = 38.13547087602444
    q = 0.5003270373238773
    k = math.tan(math.pi * f0 / sample_rate)
    a0 = 1.0 + k / q + k * k
    highpass = [
        1.0,
        -2.0,
        1.0,
        1.0,
        2.0 * (k * k - 1.0) / a0,
        (1.0 - k / q + k * k) / a0,
    ]

    return np.array([shelf, highpass])


class ShortTermLoudness:
    """Short-term loudness (EBU R128, ITU-R BS.1770) per channel group.

    Channels in the same group (e.g. the channels of one audio stream) have
    their K-weighted mean squares summed, as BS.1770 loudness is defined for
    the summed channels. With no groups given, each channel is measured
    independently as a mono signal. The short-term value is the K-weighted
    mean square over a sliding 3 s window, updated every 100 ms and not
    gated. `process()` returns one value per group.
    """

    HOP_SECONDS = 0.1
    WINDOW_BLOCKS = 30  # 3 s
    OFFSET = -0.691

    def __init__(self, sample_rate, channels, groups=None):
        self.sample_rate = sample_rate
        self.channels = channels
        if groups is None:
            groups = [[channel] for channel in range(channels)]
        self._groups = [list(group) for group in groups]
        for group in self._groups:
            if not group or any(channel < 0 or channel >= channels
                                for channel in group):
                raise ValueError('invalid channel group: {}'.format(group))
        self._sos = k_weighting_sos(sample_rate)
        self._zi = np.zeros((channels, self._sos.shape[0], 2))
        self._hop = max(1, int(round(sample_rate * self.HOP_SECONDS)))
        self._pending = np.zeros((0, channels), dtype=np.float32)
        self._blocks = collections.deque(maxlen=self.WINDOW_BLOCKS)
        self._blocks_seen = 0
        self._values = [float('-inf')] * len(self._groups)

    def process(self, frames):
        """Feed interleaved-as-rows frames shaped (n, channels)."""
        frames = np.asarray(frames, dtype=np.float32)
        if frames.ndim == 1:
            frames = frames[:, np.newaxis]
        if frames.shape[1] != self.channels:
            raise ValueError(
                'expected {} channels, got {}'.format(
                    self.channels, frames.shape[1]))
        if len(frames) == 0:
            return list(self._values)

        if len(self._pending):
            frames = np.concatenate([self._pending, frames], axis=0)
        pos = 0
        while len(frames) - pos >= self._hop:
            self._process_block(frames[pos:pos + self._hop])
            pos += self._hop
        self._pending = frames[pos:].copy()
        return list(self._values)

    def _process_block(self, block):
        means = np.empty(self.channels)
        for channel in range(self.channels):
            weighted, self._zi[channel] = sosfilt(
                self._sos, block[:, channel], zi=self._zi[channel])
            means[channel] = np.mean(
                weighted.astype(np.float64) ** 2)
        group_means = np.array(
            [np.sum(means[group]) for group in self._groups])
        self._blocks.append(group_means)
        self._blocks_seen += 1
        if self._blocks_seen < self.WINDOW_BLOCKS:
            return
        window = np.mean(np.array(self._blocks), axis=0)
        self._values = [
            self.OFFSET + 10.0 * math.log10(z) if z > 0 else float('-inf')
            for z in window
        ]


def stream_groups(streams, channels):
    """Group mix channel indices by configured audio stream name.

    The order of the entries matches the matrix rows the core uses to build
    each stream's audio. Only the first `channels` entries are relevant to
    the meter.
    """
    groups = []
    by_name = {}
    for index, stream in enumerate(streams):
        if index >= channels:
            break
        group = by_name.get(stream.name)
        if group is None:
            group = []
            by_name[stream.name] = group
            groups.append(group)
        group.append(index)
    return groups or [[channel] for channel in range(channels)]


class TruePeakMeter:
    """Per-channel true-peak detector (ITU-R BS.1770, 4x oversampling).

    Reports whether the true peak exceeded the threshold within the last
    hold period, so short overs remain visible on the meter.
    """

    OVERSAMPLE = 4
    TAPS = 63
    HOLD_SECONDS = 2.0
    THRESHOLD_DBTP = -1.0

    def __init__(self, sample_rate, channels):
        self.sample_rate = sample_rate
        self.channels = channels
        self._threshold = 10.0 ** (self.THRESHOLD_DBTP / 20.0)
        self._hold_samples = int(round(sample_rate * self.HOLD_SECONDS))
        self._hold = np.zeros(channels, dtype=np.int64)
        cutoff = 1.0 / self.OVERSAMPLE
        self._taps = firwin(
            self.TAPS, cutoff, window='blackmanharris') * self.OVERSAMPLE
        self._zi = np.zeros((channels, self.TAPS - 1))
        self._clipping = [False] * channels

    def process(self, frames):
        frames = np.asarray(frames, dtype=np.float32)
        if frames.ndim == 1:
            frames = frames[:, np.newaxis]
        if frames.shape[1] != self.channels:
            raise ValueError(
                'expected {} channels, got {}'.format(
                    self.channels, frames.shape[1]))
        n = len(frames)
        if n == 0:
            return list(self._clipping)
        for channel in range(self.channels):
            samples = frames[:, channel].astype(np.float64)
            upsampled = np.zeros(n * self.OVERSAMPLE)
            upsampled[::self.OVERSAMPLE] = samples
            filtered, self._zi[channel] = lfilter(
                self._taps, [1.0], upsampled, zi=self._zi[channel])
            peak = max(np.max(np.abs(filtered)), np.max(np.abs(samples)))
            if peak > self._threshold:
                self._hold[channel] = self._hold_samples
            else:
                self._hold[channel] = max(0, self._hold[channel] - n)
            self._clipping[channel] = bool(self._hold[channel] > 0)
        return list(self._clipping)
