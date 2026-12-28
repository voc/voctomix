import math

import numpy as np


class GonioMeter:
    """Stereo goniometer (Lissajous) measurement.

    Rotates left/right sample pairs by 45 degrees so that a mono signal
    forms a vertical line and an anti-phase signal a horizontal line.
    Also reports the phase correlation coefficient over a sliding window.
    """

    MAX_POINTS = 1024
    WINDOW_SECONDS = 1.0

    def __init__(self, sample_rate, channels=2, window_seconds=None):
        self.sample_rate = sample_rate
        self.channels = channels
        if window_seconds is None:
            window_seconds = self.WINDOW_SECONDS
        self._window_samples = max(
            1, int(round(sample_rate * window_seconds)))
        self._left = np.zeros(0, dtype=np.float64)
        self._right = np.zeros(0, dtype=np.float64)

    def process(self, frames):
        """Feed frames shaped (n, channels) or (n,).

        Returns (points, correlation): points is an (m, 2) array of
        rotated (x, y) coordinates clamped to [-1, 1], correlation is the
        phase correlation coefficient in [-1, 1] (0 when silent).
        """
        frames = np.asarray(frames, dtype=np.float32)
        if frames.ndim == 1:
            frames = frames[:, np.newaxis]
        if frames.shape[1] == 1:
            left = frames[:, 0].astype(np.float64)
            right = left
        else:
            left = frames[:, 0].astype(np.float64)
            right = frames[:, 1].astype(np.float64)

        self._left = np.concatenate([self._left, left])[-self._window_samples:]
        self._right = np.concatenate(
            [self._right, right])[-self._window_samples:]

        energy = math.sqrt(
            float(np.dot(self._left, self._left))
            * float(np.dot(self._right, self._right)))
        if energy > 0:
            correlation = float(np.dot(self._left, self._right)) / energy
            correlation = max(-1.0, min(1.0, correlation))
        else:
            correlation = 0.0

        if len(left) == 0:
            return np.zeros((0, 2), dtype=np.float32), correlation

        if len(left) > self.MAX_POINTS:
            indices = np.linspace(
                0, len(left) - 1, self.MAX_POINTS).astype(np.int64)
            left = left[indices]
            right = right[indices]

        audible = (left != 0) | (right != 0)
        left = left[audible]
        right = right[audible]
        scale = 1.0 / math.sqrt(2.0)
        points = np.stack(
            [(left - right) * scale, (left + right) * scale], axis=1)
        points = np.clip(points, -1.0, 1.0).astype(np.float32)
        return points, correlation


class GonioTrail:
    """Decaying alpha buffer for rasterizing goniometer points.

    The data stays at the same address across fades and plots so that a
    cairo.ImageSurface can wrap it once. Fading is a simple integer decay
    (x7/8 per call) instead of per-point drawing calls.
    """

    FADE_SHIFT = 3

    def __init__(self, size):
        self.size = 0
        self.stride = 0
        self.data = np.zeros((0, 0), dtype=np.uint8)
        self.resize(size)

    def resize(self, size):
        if size != self.size:
            self.size = size
            # cairo requires rows to be 4-byte aligned
            self.stride = (size + 3) & ~3
            self.data = np.zeros((size, self.stride), dtype=np.uint8)

    def fade(self):
        self.data -= self.data >> self.FADE_SHIFT

    def plot(self, points):
        points = np.asarray(points, dtype=np.float32)
        if len(points) == 0 or self.size <= 0:
            return
        half = self.size / 2.0
        px = np.floor(half + points[:, 0] * half).astype(np.int64)
        py = np.floor(half - points[:, 1] * half).astype(np.int64)
        px = np.clip(px, 0, self.size - 1)
        py = np.clip(py, 0, self.size - 1)
        for dy in (0, 1):
            for dx in (0, 1):
                x = px + dx
                y = py + dy
                valid = (x < self.size) & (y < self.size)
                self.data[y[valid], x[valid]] = 255
