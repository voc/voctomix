import importlib
import os
import sys
from types import MethodType, SimpleNamespace


_GI_STATIC_MODULES = ('gobject', 'glib', 'gio', 'gtk', 'gtk.gdk')


def _load_audioleveldisplay():
    """Import the module with the real gi package.

    voctocore.tests puts a mocked `gi` package on sys.path when the whole test
    suite is collected, which would replace the Gtk base class of
    AudioLevelDisplay with a mock. If the mock is active, replace it with the
    real gi package and keep it loaded: gi registers GTypes on import and
    cannot be imported a second time in the same process.
    """
    mock_path = os.path.abspath(os.path.join(
        os.path.dirname(__file__), '..', '..', 'voctocore', 'tests', '__mock__'))
    gi_module = sys.modules.get('gi')
    gi_file = os.path.abspath(getattr(gi_module, '__file__', '') or '')
    if gi_module is not None and not gi_file.startswith(mock_path):
        # The real gi package is already loaded.
        sys.modules.pop('voctogui.lib.audioleveldisplay', None)
        return importlib.import_module('voctogui.lib.audioleveldisplay')

    if gi_module is not None:
        for name in [m for m in sys.modules if m == 'gi' or m.startswith('gi.')]:
            sys.modules.pop(name)
        # gi 3.50+ installs dummy modules under these names and refuses to
        # import while they are present.
        for name in _GI_STATIC_MODULES:
            sys.modules.pop(name, None)

    saved_path = list(sys.path)
    sys.path[:] = [p for p in sys.path if os.path.abspath(p or os.getcwd()) != mock_path]
    try:
        sys.modules.pop('voctogui.lib.audioleveldisplay', None)
        return importlib.import_module('voctogui.lib.audioleveldisplay')
    finally:
        sys.path[:] = saved_path


AudioLevelDisplay = _load_audioleveldisplay().AudioLevelDisplay

YOFF = AudioLevelDisplay.YOFF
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
        CLIP_COLOR=AudioLevelDisplay.CLIP_COLOR,
        CLIP_OFF_COLOR=AudioLevelDisplay.CLIP_OFF_COLOR,
        TOP_YOFF=AudioLevelDisplay.TOP_YOFF,
        LED_HEIGHT=AudioLevelDisplay.LED_HEIGHT,
        YOFF=AudioLevelDisplay.YOFF,
        LUFS_MARKERS=AudioLevelDisplay.LUFS_MARKERS,
        LUFS_BOTTOM_MARGIN=AudioLevelDisplay.LUFS_BOTTOM_MARGIN,
        SCALE_MARKERS=AudioLevelDisplay.SCALE_MARKERS,
        SCALE_STOPS=AudioLevelDisplay.SCALE_STOPS,
        target_db=None,
        levelrms=[-20.0],
        levelpeak=[-10.0],
        leveldecay=[-10.0],
        clips=[],
        lufs_scale=False,
        height=-1,
        get_allocated_width=lambda: 40,
        get_allocated_height=lambda: ALLOCATED_HEIGHT,
    )
    display.bg_lg = object()
    display.rms_lg = object()
    display.peak_lg = object()
    display.decay_lg = object()
    display.gradient = lambda brightness, darkness, height, lufs=False: {
        (0.25, 0.0): display.bg_lg,
        (1.0, 0.0): display.rms_lg,
        (0.75, 0.0): display.peak_lg,
        (1.0, 0.5): display.decay_lg,
    }[(brightness, darkness)]
    display.clamp = MethodType(AudioLevelDisplay.clamp, display)
    display.normalize_db = MethodType(AudioLevelDisplay.normalize_db, display)
    display.gradient_stops = MethodType(
        AudioLevelDisplay.gradient_stops, display)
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


def test_lufs_scale_is_linear_in_lufs():
    display = make_display()
    display.lufs_scale = True
    assert display.normalize_db(float('-inf')) == 0.0
    assert display.normalize_db(-40) == 0.0
    assert display.normalize_db(-30) == 0.25
    assert display.normalize_db(-20) == 0.5
    assert display.normalize_db(-10) == 0.75
    assert display.normalize_db(0) == 1.0
    assert display.normalize_db(-16) == 0.6


def test_lufs_scale_has_blue_bottom():
    display = make_display()
    display.lufs_scale = True
    stops = AudioLevelDisplay.gradient_stops(display, lufs=True)
    y25 = 1.0 - display.normalize_db(-25)
    assert stops[0] == (0.0, 'red')
    assert stops[-1] == (1.0, 'blue')
    assert (y25, 'green') in stops
    assert (y25 + 0.10, 'blue') in stops
    assert not any(color == 'red' for position, color in stops
                   if position > 0.5)


def test_dbfs_scale_has_no_red_bottom():
    display = make_display()
    stops = AudioLevelDisplay.gradient_stops(display, lufs=False)
    assert stops[0] == (0.0, 'red')
    assert stops[-1] == (1.0, 'green')


def test_clip_led_is_drawn_above_each_channel():
    display = make_display()
    display.clips = [True]
    cr = FakeContext()

    AudioLevelDisplay.draw_callback(display, None, cr)

    lit = [fill for fill in cr.fills
           if fill[4] == ('rgb', *AudioLevelDisplay.CLIP_COLOR)]
    assert len(lit) == 1, f"no lit clip LED; fills={cr.fills}"
    x, y, width, height, _ = lit[0]
    assert x == AudioLevelDisplay.LABEL_WIDTH
    assert y == AudioLevelDisplay.TOP_YOFF
    assert width == AudioLevelDisplay.CHANNEL_WIDTH
    assert height == AudioLevelDisplay.LED_HEIGHT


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
