import cairo
import numpy as np

from gi.repository import Gtk, GLib

from voctogui.lib.goniometer import GonioTrail


class GonioDisplay(Gtk.DrawingArea):
    """Draws a stereo goniometer (Lissajous scope) with a correlation bar."""
    __gtype_name__ = 'GonioDisplay'

    BAR_HEIGHT = 10
    BAR_GAP = 8
    MARGIN = 6
    REDRAW_INTERVAL_MS = 40
    MAX_PENDING = 4096
    POINT_COLOR = (0.2, 1.0, 0.3)
    GRID_COLOR = (0.30, 0.30, 0.30)
    AXIS_COLOR = (0.55, 0.55, 0.55)

    def __init__(self):
        self.active = False
        self.correlation = 0.0
        self._pending = np.zeros((0, 2), dtype=np.float32)
        self._trail = GonioTrail(0)
        self._surface = None
        self._surface_size = 0
        self._redraw_scheduled = False

        self.connect('draw', self.draw_callback)
        self.connect('map', self.on_map)
        self.connect('unmap', self.on_unmap)
        self.set_size_request(180, 180)

    def on_map(self, widget):
        self.active = True

    def on_unmap(self, widget):
        self.active = False

    def scope_size(self, width, height):
        return int(min(width, height - self.BAR_HEIGHT - self.BAR_GAP))

    def map_point(self, x, y, size):
        half = size / 2.0
        return (half + x * half, half - y * half)

    def correlation_position(self, correlation, width):
        correlation = max(-1.0, min(1.0, correlation))
        usable = width - 2 * self.MARGIN
        return self.MARGIN + (correlation + 1.0) / 2.0 * usable

    def gonio_callback(self, points, correlation):
        if not self.active:
            return
        points = np.asarray(points, dtype=np.float32)
        if len(points):
            self._pending = np.concatenate(
                [self._pending, points])[-self.MAX_PENDING:]
        self.correlation = correlation
        if not self._redraw_scheduled:
            self._redraw_scheduled = True
            GLib.timeout_add(self.REDRAW_INTERVAL_MS, self._redraw_timeout)

    def _redraw_timeout(self):
        self._redraw_scheduled = False
        self.queue_draw()
        return False

    def _update_trail(self, size):
        if self._surface is None or self._surface_size != size:
            self._trail.resize(size)
            self._surface = cairo.ImageSurface.create_for_data(
                self._trail.data, cairo.FORMAT_A8, size, size,
                self._trail.stride)
            self._surface_size = size

        self._trail.fade()
        if len(self._pending):
            self._trail.plot(self._pending)
            self._pending = np.zeros((0, 2), dtype=np.float32)
        self._surface.mark_dirty()

    def _draw_grid(self, cr, xoff, yoff, size):
        center_x = xoff + size / 2.0
        center_y = yoff + size / 2.0
        radius = size / 2.0 - 1.0

        cr.set_source_rgb(*self.GRID_COLOR)
        cr.set_line_width(1.0)
        cr.arc(center_x, center_y, radius, 0, 2 * np.pi)
        cr.stroke()

        cr.set_source_rgb(*self.AXIS_COLOR)
        cr.move_to(center_x, yoff)
        cr.line_to(center_x, yoff + size)
        cr.stroke()
        cr.move_to(xoff, center_y)
        cr.line_to(xoff + size, center_y)
        cr.stroke()

        cr.set_source_rgb(*self.GRID_COLOR)
        cr.move_to(center_x - radius, center_y - radius)
        cr.line_to(center_x + radius, center_y + radius)
        cr.stroke()
        cr.move_to(center_x - radius, center_y + radius)
        cr.line_to(center_x + radius, center_y - radius)
        cr.stroke()

    def _draw_bar(self, cr, bar_y, width):
        x0 = self.MARGIN
        x1 = width - self.MARGIN
        gradient = cairo.LinearGradient(x0, 0, x1, 0)
        gradient.add_color_stop_rgb(0.0, 0.8, 0.1, 0.1)
        gradient.add_color_stop_rgb(0.5, 0.8, 0.8, 0.1)
        gradient.add_color_stop_rgb(1.0, 0.1, 0.8, 0.1)
        cr.rectangle(x0, bar_y, x1 - x0, self.BAR_HEIGHT)
        cr.set_source(gradient)
        cr.fill()

        center = self.correlation_position(0.0, width)
        cr.set_source_rgb(0.15, 0.15, 0.15)
        cr.rectangle(center - 0.5, bar_y, 1.0, self.BAR_HEIGHT)
        cr.fill()

        marker = self.correlation_position(self.correlation, width)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.rectangle(marker - 1.0, bar_y - 2, 2.0, self.BAR_HEIGHT + 4)
        cr.fill()

    def draw_callback(self, widget, cr):
        width = self.get_allocated_width()
        height = self.get_allocated_height()
        size = self.scope_size(width, height)
        if size <= 0:
            return True

        self._update_trail(size)

        xoff = (width - size) / 2.0
        cr.set_source_rgb(*self.POINT_COLOR)
        cr.mask_surface(self._surface, xoff, 0)

        self._draw_grid(cr, xoff, 0, size)
        self._draw_bar(cr, size + self.BAR_GAP, width)
        return True
