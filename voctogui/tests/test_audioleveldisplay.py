import importlib
import os
import sys
from types import MethodType, SimpleNamespace


def _load_audioleveldisplay():
    """Import the module with the real gi package.

    voctocore.tests puts a mocked `gi` package on sys.path when the whole test
    suite is collected, which would replace the Gtk base class of
    AudioLevelDisplay with a mock. Hide the mock while importing this module.
    """
    mock_path = os.path.abspath(os.path.join(
        os.path.dirname(__file__), '..', '..', 'voctocore', 'tests', '__mock__'))
    saved_modules = {
        name: sys.modules.pop(name)
        for name in [m for m in sys.modules if m == 'gi' or m.startswith('gi.')]
    }
    saved_path = list(sys.path)
    sys.path[:] = [p for p in sys.path if os.path.abspath(p or os.getcwd()) != mock_path]
    try:
        sys.modules.pop('voctogui.lib.audioleveldisplay', None)
        return importlib.import_module('voctogui.lib.audioleveldisplay')
    finally:
        sys.path[:] = saved_path
        sys.modules.update(saved_modules)


AudioLevelDisplay = _load_audioleveldisplay().AudioLevelDisplay

YOFF = 3
ALLOCATED_HEIGHT = 100
TEXT_YBEARING = -7.0
TEXT_HEIGHT = 7.2


class FakeContext:
    """Minimal cairo.Context stand-in recording where text and fills are drawn."""

    def __init__(self):
        self.text_positions = {}
        self.text_font_sizes = {}
        self.fills = []
        self._pos = None
        self._rect = None
        self._source = None
        self._font_size = None

    def rectangle(self, x, y, width, height):
        self._rect = (x, y, width, height)

    def set_source(self, source):
        self._source = source

    def set_source_rgb(self, *args):
        self._source = ('rgb',) + args

    def fill(self):
        self.fills.append((*self._rect, self._source))

    def set_font_size(self, size):
        self._font_size = size

    def text_extents(self, text):
        return (0.0, TEXT_YBEARING, 8.0, TEXT_HEIGHT, 8.0, TEXT_HEIGHT)

    def move_to(self, x, y):
        self._pos = (x, y)

    def show_text(self, text):
        self.text_positions[text] = self._pos
        self.text_font_sizes[text] = self._font_size


def make_display():
    display = SimpleNamespace(
        CHANNEL_WIDTH=AudioLevelDisplay.CHANNEL_WIDTH,
        MARGIN=AudioLevelDisplay.MARGIN,
        LABEL_WIDTH=AudioLevelDisplay.LABEL_WIDTH,
        FONT_SIZE=AudioLevelDisplay.FONT_SIZE,
        TARGET_FONT_SIZE=AudioLevelDisplay.TARGET_FONT_SIZE,
        TARGET_COLOR=AudioLevelDisplay.TARGET_COLOR,
        SCALE_MARKERS=AudioLevelDisplay.SCALE_MARKERS,
        target_db=None,
        levelrms=[-20.0],
        levelpeak=[-10.0],
        leveldecay=[-10.0],
        height=-1,
        get_allocated_width=lambda: 40,
        get_allocated_height=lambda: ALLOCATED_HEIGHT,
    )
    display.bg_lg = object()
    display.rms_lg = object()
    display.peak_lg = object()
    display.decay_lg = object()
    display.gradient = lambda brightness, darkness, height: {
        (0.25, 0.0): display.bg_lg,
        (1.0, 0.0): display.rms_lg,
        (0.75, 0.0): display.peak_lg,
        (1.0, 0.5): display.decay_lg,
    }[(brightness, darkness)]
    display.clamp = MethodType(AudioLevelDisplay.clamp, display)
    display.normalize_db = MethodType(AudioLevelDisplay.normalize_db, display)
    display.draw_db_marker = MethodType(AudioLevelDisplay.draw_db_marker, display)
    return display


def test_db_labels_are_centered_on_their_level():
    display = make_display()
    cr = FakeContext()

    AudioLevelDisplay.draw_callback(display, None, cr)

    height = ALLOCATED_HEIGHT - YOFF
    for db in [-40, -30, -20, -10, -5, -4, -3, -2, -1]:
        tick_y = YOFF + height - display.normalize_db(db) * height
        baseline_y = cr.text_positions[str(db)][1]
        glyph_center = baseline_y + TEXT_YBEARING + TEXT_HEIGHT / 2
        offset = glyph_center - tick_y
        assert abs(offset) < 1e-6, (
            f"label {db} dB is drawn {offset:.1f}px off its tick "
            f"(glyph center {glyph_center:.1f}, tick {tick_y:.1f})"
        )


def test_rms_bar_is_bright_from_bottom_to_rms_and_peak_bar_dimmer_above():
    display = make_display()
    cr = FakeContext()

    AudioLevelDisplay.draw_callback(display, None, cr)

    height = ALLOCATED_HEIGHT - YOFF
    rms_px = display.normalize_db(-20.0) * height
    peak_px = display.normalize_db(-10.0) * height

    by_source = {}
    for x, y, width, rect_height, source in cr.fills:
        by_source.setdefault(source, []).append((y, rect_height))

    # bright rms bar spans the full range from the bottom up to the rms level
    assert (YOFF + height - rms_px, rms_px) in by_source[display.rms_lg], (
        f"rms bar region missing; fills={cr.fills}"
    )
    # dimmer peak bar covers only the segment between rms and peak
    assert (YOFF + height - peak_px, peak_px - rms_px) in by_source[display.peak_lg], (
        f"peak bar region missing; fills={cr.fills}"
    )


def test_target_marker_is_larger_and_has_highlight_line():
    display = make_display()
    display.target_db = -16
    cr = FakeContext()

    AudioLevelDisplay.draw_callback(display, None, cr)

    assert "-30" in cr.text_positions
    assert "-16" in cr.text_positions
    assert cr.text_font_sizes["-16"] > cr.text_font_sizes["-30"]

    height = ALLOCATED_HEIGHT - YOFF
    tick_y = YOFF + height - display.normalize_db(-16) * height
    target_fills = [
        fill for fill in cr.fills
        if fill[4] == ('rgb', *display.TARGET_COLOR)
    ]
    assert any(
        abs((y + rect_height / 2) - tick_y) < 1e-6
        for x, y, width, rect_height, source in target_fills
    ), f"no target line at -16 dB; fills={cr.fills}"

    baseline_y = cr.text_positions["-16"][1]
    glyph_center = baseline_y + TEXT_YBEARING + TEXT_HEIGHT / 2
    assert abs(glyph_center - tick_y) < 1e-6
