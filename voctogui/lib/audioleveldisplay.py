import math
import cairo

from gi.repository import Gtk, GLib


class AudioLevelDisplay(Gtk.DrawingArea):
    """Displays a Level-Meter of another VideoDisplay into a GtkWidget"""
    __gtype_name__ = 'AudioLevelDisplay'

    MARGIN = 4
    CHANNEL_WIDTH = 8
    LABEL_WIDTH = 24
    FONT_SIZE = 10
    TARGET_FONT_SIZE = 12
    TARGET_COLOR = (1.0, 1.0, 1.0)
    CLIP_COLOR = (1.0, 0.0, 0.0)
    CLIP_OFF_COLOR = (0.2, 0.0, 0.0)
    TOP_YOFF = 3
    LED_HEIGHT = 6
    LED_GAP = 2
    YOFF = TOP_YOFF + LED_HEIGHT + LED_GAP
    SCALE_MARKERS = [-40, -30, -20, -10, -5, -4, -3, -2, -1]
    LUFS_MARKERS = [-40, -30, -20, -10, 0]
    LUFS_BOTTOM_MARGIN = 8
    SCALE_STOPS = [
        (0.0, 'red'),
        (0.22, 'yellow'),
        (0.25, 'yellow'),
        (0.35, 'green'),
        (1.0, 'green'),
    ]

    def __init__(self):
        self.levelrms = []
        self.levelpeak = []
        self.leveldecay = []
        self.clips = []
        self.lufs_scale = False
        self.target_db = None

        self.height = -1

        # register on_draw handler
        self.connect('draw', self.draw_callback)

    def gradient_stops(self, lufs=False):
        if not lufs:
            return self.SCALE_STOPS
        # Quiet end of the LUFS scale: green down to -25, then fading to
        # blue, using the same fade length as the top end.
        y25 = 1.0 - self.normalize_db(-25)
        return [
            (0.0, 'red'),
            (0.22, 'yellow'),
            (0.25, 'yellow'),
            (0.35, 'green'),
            (y25, 'green'),
            (y25 + 0.10, 'blue'),
            (1.0, 'blue'),
        ]

    # generate gradient from green to yellow to red in logarithmic scale
    def gradient(self, brightness, darkness, height, lufs=False):
        colors = {
            'red': (brightness, darkness, darkness),
            'yellow': (brightness, brightness, darkness),
            'green': (darkness, brightness, darkness),
            'blue': (darkness, darkness, brightness),
        }
        # prepare gradient
        lg = cairo.LinearGradient(0, 0, 0, height)
        # set gradient stops
        for position, color in self.gradient_stops(lufs):
            lg.add_color_stop_rgb(position, *colors[color])
        # return result
        return lg

    def draw_callback(self, widget, cr):
        # number of audio-channels
        channels = len(self.levelrms)

        if channels == 0:
            return False

        yoff = self.YOFF
        width = self.get_allocated_width()
        bottom = self.LUFS_BOTTOM_MARGIN if self.lufs_scale else 0
        height = self.get_allocated_height()-yoff-bottom

        # normalize db-value to 0…1 and multiply with the height
        rms_px = [self.normalize_db(db) * height for db in self.levelrms]
        peak_px = [self.normalize_db(db) * height for db in self.levelpeak]
        decay_px = [self.normalize_db(db) * height for db in self.leveldecay]

        if self.height != height:
            self.height = height
            # setup gradients for all level bars
            self.bg_lg = self.gradient(0.25, 0.0, height, lufs=self.lufs_scale)
            self.rms_lg = self.gradient(1.0, 0.0, height, lufs=self.lufs_scale)
            self.peak_lg = self.gradient(0.75, 0.0, height, lufs=self.lufs_scale)
            self.decay_lg = self.gradient(1.0, 0.5, height, lufs=self.lufs_scale)

        # draw all level bars for all channels
        for channel in range(0, channels):
            # start-coordinate for this channel
            x = (channel * self.CHANNEL_WIDTH) + (channel * self.MARGIN) + self.LABEL_WIDTH

            # draw clip LED above the bar
            lit = channel < len(self.clips) and self.clips[channel]
            cr.rectangle(x, self.TOP_YOFF, self.CHANNEL_WIDTH, self.LED_HEIGHT)
            cr.set_source_rgb(*(self.CLIP_COLOR if lit else self.CLIP_OFF_COLOR))
            cr.fill()

            # draw background
            cr.rectangle(x, yoff, self.CHANNEL_WIDTH, height - peak_px[channel])
            cr.set_source(self.bg_lg)
            cr.fill()

            # draw rms bar (bright, from the bottom up to the rms level)
            cr.rectangle(
                x, yoff + height - rms_px[channel], self.CHANNEL_WIDTH, rms_px[channel])
            cr.set_source(self.rms_lg)
            cr.fill()

            # draw peak bar (dimmer, from the rms level up to the peak level)
            cr.rectangle(
                x, yoff + height - peak_px[channel], self.CHANNEL_WIDTH,
                peak_px[channel] - rms_px[channel])
            cr.set_source(self.peak_lg)
            cr.fill()

            # draw decay bar
            cr.rectangle(x, yoff + height - decay_px[channel], self.CHANNEL_WIDTH, 2)
            cr.set_source(self.decay_lg)
            cr.fill()

        # draw db text-markers
        markers = self.LUFS_MARKERS if self.lufs_scale else self.SCALE_MARKERS
        for db in markers:
            self.draw_db_marker(cr, db, yoff, height)

        if self.target_db is not None:
            y = yoff + height - self.normalize_db(self.target_db) * height
            cr.set_source_rgb(*self.TARGET_COLOR)
            cr.rectangle(self.LABEL_WIDTH, y - 1,
                         width - self.LABEL_WIDTH, 2)
            cr.fill()
            self.draw_db_marker(cr, self.target_db, yoff, height, target=True)

        return True

    def draw_db_marker(self, cr, db, yoff, height, target=False):
        text = str(db)
        cr.set_font_size(self.TARGET_FONT_SIZE if target else self.FONT_SIZE)
        (xbearing, ybearing,
         textwidth, textheight,
         xadvance, yadvance) = cr.text_extents(text)

        y = self.normalize_db(db) * height
        if target:
            cr.set_source_rgb(*self.TARGET_COLOR)
        else:
            cr.set_source_rgb(0.5, 0.5, 0.5)
        # center the label's glyph box vertically on its tick line
        cr.move_to(self.LABEL_WIDTH - textwidth - 4,
                   yoff + height - y - ybearing - textheight / 2)
        cr.show_text(text)

    def set_target_db(self, db):
        self.target_db = db
        self.queue_draw()

    def set_lufs_scale(self, enabled=True):
        self.lufs_scale = enabled
        self.height = -1
        self.queue_draw()

    def normalize_db(self, db):
        if self.lufs_scale:
            # linear from -40 LUFS (bottom) to 0 LUFS (top)
            return self.clamp((db + 40.0) / 40.0)
        # -60db -> 1.00 (very quiet)
        # -30db -> 0.75
        # -15db -> 0.50
        #  -5db -> 0.25
        #  -0db -> 0.00 (very loud)
        logscale = 1 - math.log10(-0.15 * db + 1)
        return self.clamp(logscale)

    def clamp(self, value, min_value=0, max_value=1):
        return max(min(value, max_value), min_value)

    def clip_callback(self, clips):
        if self.clips != clips:
            self.clips = clips
            self.queue_draw()

    def level_callback(self, rms, peak, decay):
        if self.levelrms != rms or self.levelpeak != peak \
                or self.leveldecay != decay:
            self.levelrms = rms
            self.levelpeak = peak
            self.leveldecay = decay

            self.set_size_request(len(self.levelrms) * (self.CHANNEL_WIDTH + self.MARGIN) + self.LABEL_WIDTH, 100)
            self.queue_draw()
