import importlib
import os
import sys
from types import MethodType, SimpleNamespace


_GI_STATIC_MODULES = ('gobject', 'glib', 'gio', 'gtk', 'gtk.gdk')


def _load_goniodisplay():
    """Import the module with the real gi package.

    voctocore.tests puts a mocked `gi` package on sys.path when the whole test
    suite is collected, which would replace the Gtk base class of
    GonioDisplay with a mock. If the mock is active, replace it with the real
    gi package and keep it loaded: gi registers GTypes on import and cannot be
    imported a second time in the same process.
    """
    mock_path = os.path.abspath(os.path.join(
        os.path.dirname(__file__), '..', '..', 'voctocore', 'tests', '__mock__'))
    gi_module = sys.modules.get('gi')
    gi_file = os.path.abspath(getattr(gi_module, '__file__', '') or '')
    if gi_module is not None and not gi_file.startswith(mock_path):
        # The real gi package is already loaded.
        sys.modules.pop('voctogui.lib.goniodisplay', None)
        return importlib.import_module('voctogui.lib.goniodisplay')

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
        sys.modules.pop('voctogui.lib.goniodisplay', None)
        return importlib.import_module('voctogui.lib.goniodisplay')
    finally:
        sys.path[:] = saved_path


GonioDisplay = _load_goniodisplay().GonioDisplay


def make_display():
    display = SimpleNamespace(
        BAR_HEIGHT=GonioDisplay.BAR_HEIGHT,
        BAR_GAP=GonioDisplay.BAR_GAP,
        MARGIN=GonioDisplay.MARGIN,
        correlation=0.0,
    )
    display.map_point = MethodType(GonioDisplay.map_point, display)
    display.scope_size = MethodType(GonioDisplay.scope_size, display)
    display.correlation_position = MethodType(
        GonioDisplay.correlation_position, display)
    return display


def test_scope_is_square_and_leaves_room_for_the_bar():
    display = make_display()
    size = display.scope_size(220, 200)
    assert size == 200 - GonioDisplay.BAR_HEIGHT - GonioDisplay.BAR_GAP
    assert display.scope_size(100, 200) == 100


def test_mono_point_maps_to_vertical_axis_with_up_as_positive():
    display = make_display()
    assert display.map_point(0.0, 0.0, 100) == (50.0, 50.0)
    x, y = display.map_point(0.0, 1.0, 100)
    assert x == 50.0
    assert y < 50.0
    x, y = display.map_point(1.0, 0.0, 100)
    assert x > 50.0
    assert y == 50.0


def test_correlation_maps_to_bar_extremes():
    display = make_display()
    left = display.correlation_position(-1.0, 200)
    center = display.correlation_position(0.0, 200)
    right = display.correlation_position(1.0, 200)
    assert left < center < right
    assert left == GonioDisplay.MARGIN
    assert right == 200 - GonioDisplay.MARGIN
    assert center == 100.0
