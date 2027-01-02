import logging
import sys

import numpy as np
from gi.repository import Gst, Gdk, GLib, Gtk

from voctogui.lib.args import Args
from voctogui.lib.config import Config
from voctogui.lib.clock import Clock
from voctogui.lib.loudness import (
    ShortTermLoudness, TruePeakMeter, stream_groups)
from voctogui.lib.goniometer import GonioMeter

from vocto.port import Port
from vocto.debug import gst_generate_dot
from vocto.pretty import pretty
from vocto.video_codecs import construct_video_decoder_pipeline


class _FixedSizeBin(Gtk.Bin):
    """Container that allocates its child at a fixed size and reports that
    size as its preferred size.

    GtkGstWidget (from gtksink) reports the video's natural resolution as its
    preferred size, which makes a GtkBox grow preview thumbnails to fill the
    available height. Wrapping it in this container keeps the size fixed.
    """

    def __init__(self, child: Gtk.Widget, width: int, height: int):
        super().__init__()
        self._width = width
        self._height = height
        self.add(child)
        self.set_size_request(width, height)

    def do_get_preferred_width(self) -> tuple[int, int]:
        return self._width, self._width

    def do_get_preferred_height(self) -> tuple[int, int]:
        return self._height, self._height

    def do_size_allocate(self, allocation: Gdk.Rectangle) -> None:
        self.set_allocation(allocation)
        child = self.get_child()
        if child is not None:
            rect = Gdk.Rectangle()
            rect.x = allocation.x
            rect.y = allocation.y
            rect.width = self._width
            rect.height = self._height
            child.size_allocate(rect)
            child.set_clip(rect)


class VideoDisplay(object):
    """Displays a Voctomix-Video-Stream into a GtkWidget"""

    def __init__(self, video_drawing_area, audio_display, port, name, width=None, height=None,
                 has_audio=True, play_audio=False, lufs_channels=0):
        self.log = logging.getLogger('VideoDisplay:%s' % name)
        self.name = name
        self.video_drawing_area = video_drawing_area
        self.level_callback = None if audio_display is None else audio_display.callback
        self.lufs_callback = (None if audio_display is None
                              else getattr(audio_display, 'lufs_callback', None))
        self.clip_callback = (None if audio_display is None
                              else getattr(audio_display, 'clip_callback', None))
        self.gonio_callback = (None if audio_display is None
                               or getattr(audio_display, 'gonio_widget', None) is None
                               else getattr(audio_display, 'gonio_callback', None))
        self.gonio_active = (None if audio_display is None
                             else getattr(audio_display, 'gonio_is_active', None))
        self.lufs_channels = 0
        self.lufs_values = []
        self.uses_lufs = False
        self.lufs_sink = None
        self.lufs_meter = None
        self.true_peak_meter = None
        self.lufs_latest = None
        self.lufs_pending = False
        self.clip_values = []
        self.clip_latest = None
        self.lufs_groups = None
        self.gonio_meter = None
        self.gonio_latest = None
        self.gonio_pending = False
        self.uses_gonio = False
        if has_audio and lufs_channels:
            input_channels = Config.getAudioChannels()
            self.lufs_channels = min(lufs_channels, input_channels)
            self.uses_lufs = self.lufs_channels > 0
            self.uses_gonio = self.lufs_channels > 0 \
                and self.gonio_callback is not None
            self.lufs_groups = stream_groups(
                Config.getAudioStreams(), self.lufs_channels)
            self.lufs_values = [float('-inf')] * len(self.lufs_groups)
            # Seed the widget so it draws the empty bars while the meter is
            # still warming up or the track is silent (all -inf).
            if self.uses_lufs and self.lufs_callback:
                self.lufs_callback(list(self.lufs_values))
            self.clip_values = [False] * len(self.lufs_groups)
            if self.uses_lufs and self.clip_callback:
                self.clip_callback(list(self.clip_values))
        video_decoder = None

        # Setup Server-Connection, Demuxing and Decoding
        pipe = """
            tcpclientsrc
                name=tcpsrc-{name}
                host={host}
                port={port}
                blocksize=1048576
            ! matroskademux
                name=demux-{name}
                """.format(name=name,
                           host=Config.getHost(),
                           port=port)

        if Config.getPreviewsEnabled():
            self.log.info('using encoded previews instead of raw-video')

            pipe += """
                demux-{name}.
                ! queue
                    name=queue-video-{name}
                ! {video_decoder}
                """.format(name=name,
                           video_decoder=construct_video_decoder_pipeline(Config, 'previews'))

        else:
            video_decoder = None
            preview_caps = 'video/x-raw'
            self.log.info('using raw-video instead of encoded-previews')
            pipe += """
                demux-{name}.
                ! queue
                    name=queue-video-{name}
                ! {previewcaps}
                """.format(name=name,
                           previewcaps=preview_caps)

        pipe += """ ! videoconvert
                    ! videoscale
                    """

        if Config.getPreviewNameOverlay() and name:
            pipe += """\
                ! textoverlay
                    name=title-{name}
                    text=\"{name}\"
                    valignment=bottom
                    halignment=center
                    shaded-background=yes
                    font-desc="Roboto, 22"
                """.format(name=name)

        # Video Display
        videosystem = Config.getVideoSystem()
        self.log.debug('Configuring for Video-System %s', videosystem)

        if videosystem == 'gl':
            pipe += """ ! glupload
                        ! glcolorconvert
                        ! glimagesinkelement
                            name=imagesink-{name}
                            """.format(name=name)

        elif videosystem == 'xv':
            pipe += """ ! xvimagesink
                            name=imagesink-{name}
                        """.format(name=name)

        elif videosystem == 'x':
            pipe += """ ! ximagesink
                            name=imagesink-{name}
                        """.format(name=name)

        elif videosystem == 'vaapi':
            pipe += """ ! vaapisink
                            name=imagesink-{name}
                        """.format(name=name)
        elif videosystem == 'gtk':
            pipe += """ ! gtksink
                            name=imagesink-{name}
                            sync=false
                        """.format(name=name)
        else:
            raise Exception(
                'Invalid Videodisplay-System configured: %s' % videosystem
            )

        if has_audio:
            # add an Audio-Path through a level-Element
            audio_pipe = """
                demux-{name}.
                ! queue
                    name=queue-audio-{name}
                ! level
                    name=lvl
                    interval=50000000
                ! audioconvert
                """

            if self.lufs_channels:
                audio_pipe += """
                ! tee
                    name=audio-tee-{name}
                audio-tee-{name}.
                ! queue
                    name=queue-audio-play-{name}
                """
                if play_audio:
                    audio_pipe += """ ! pulsesink
                                    name=audiosink-{name}
                                """
                else:
                    audio_pipe += """ ! fakesink
                                """

                audio_pipe += """
                    audio-tee-{name}.
                    ! queue
                        name=queue-audio-lufs-{name}
                        leaky=downstream
                        max-size-buffers=4
                    ! audioconvert
                    ! audio/x-raw,format=F32LE,layout=interleaved
                    ! appsink
                        name=lufs-sink-{name}
                        emit-signals=true
                        sync=false
                        max-buffers=2
                        drop=true
                    """.format(name=name)
            else:
                # If Playback is requested, push fo pulseaudio
                if play_audio:
                    audio_pipe += """ ! pulsesink
                                    name=audiosink-{name}
                                """
                else:
                    audio_pipe += """ ! fakesink
                                """

            pipe += audio_pipe
            pipe = pipe.format(name=name,
                               acaps=Config.getAudioCaps(),
                               port=port,
                               )

        self.log.info("Creating Display-Pipeline:\n%s",  pretty(pipe))
        try:
            # launch gstreamer pipeline
            self.pipeline = Gst.parse_launch(pipe)
            self.log.info("pipeline launched successfuly")
        except:
            self.log.error("Can not launch pipeline")
            sys.exit(-1)

        if self.uses_lufs:
            self.lufs_sink = self.pipeline.get_by_name(
                'lufs-sink-{name}'.format(name=name))
            self.lufs_sink.connect('new-sample', self.on_lufs_sample)

        if Args.dot:
            self.log.debug("Generating DOT image of videodisplay pipeline")
            gst_generate_dot(self.pipeline, "gui.videodisplay.{}".format(name), Args.gst_debug_details)

        self.pipeline.use_clock(Clock)

        # glvideosink is broken on OSX for many years and many attempts have been tried to fix it.
        # https://discourse.gstreamer.org/t/trying-to-fix-broken-for-4-years-cocoa-implementation-of-glimagesink-on-macos/4600
        #
        # Replacing the video drawing area with a gtk widget, rewiring the properies since they are only set on initialisation.
        # I have not found a better or cleaner way to do this that works on OSX - fspijkerman
        if videosystem == 'gtk':
            imagesink_elem = self.pipeline.get_by_name('imagesink-{name}'.format(name=self.name))
            gtk_widget = imagesink_elem.props.widget

            w, h = self.video_drawing_area.get_size_request()
            if w > 0 and h > 0:
                # Fixed-size thumbnails (source previews): keep the requested
                # size instead of gtksink's natural video size.
                gtk_widget.set_size_request(w, h)
                gtk_widget = _FixedSizeBin(gtk_widget, w, h)
            elif w > 0 or h > 0:
                gtk_widget.set_size_request(w, h)

            parent = self.video_drawing_area.get_parent()
            if isinstance(parent, Gtk.Box):
                children = parent.get_children()
                position = children.index(self.video_drawing_area)
                expand  = parent.child_get_property(self.video_drawing_area, 'expand')
                fill    = parent.child_get_property(self.video_drawing_area, 'fill')
                padding = parent.child_get_property(self.video_drawing_area, 'padding')
                parent.remove(self.video_drawing_area)
                parent.pack_start(gtk_widget, expand=expand, fill=fill, padding=padding)
                parent.reorder_child(gtk_widget, position)
            else:
                parent.remove(self.video_drawing_area)
                parent.add(gtk_widget)

            gtk_widget.set_hexpand(self.video_drawing_area.get_hexpand())
            gtk_widget.set_vexpand(self.video_drawing_area.get_vexpand())
            gtk_widget.show_all()
            self.video_drawing_area = gtk_widget

        self.video_drawing_area.add_events(
            Gdk.EventMask.KEY_PRESS_MASK | Gdk.EventMask.KEY_RELEASE_MASK)
        self.video_drawing_area.connect("realize", self.on_realize)
        bus = self.pipeline.get_bus()
        bus.add_signal_watch()
        bus.enable_sync_message_emission()

        bus.connect('message::error', self.on_error)
        bus.connect('sync-message::element', self.on_syncmsg)
        bus.connect('message::state-changed', self.on_state_changed)
        bus.connect("message::element", self.on_level)

    def on_realize(self, win):
        self.imagesink = self.pipeline.get_by_name(
            'imagesink-{name}'.format(name=self.name))

        if Config.getVideoSystem() == 'gtk':
            self.xid = None
            self.log.debug('Realized gtksink widget (no XID needed)')
        else:
            self.xid = self.video_drawing_area.get_property('window').get_xid()
            self.log.debug('Realized Drawing-Area with xid %u', self.xid)

        self.video_drawing_area.realize()

        self.log.info("Launching Display-Pipeline")
        self.pipeline.set_state(Gst.State.PLAYING)

    def on_syncmsg(self, bus, msg):
        if type(msg) == Gst.Message and self.imagesink:
            if msg.get_structure().get_name() == "prepare-window-handle":
                if self.xid is not None:
                    self.log.info(
                        'Setting imagesink window-handle to 0x%x', self.xid)
                    self.imagesink.set_window_handle(self.xid)

    def on_error(self, bus, message):
        (error, debug) = message.parse_error()
        self.log.error(
            "GStreamer pipeline element '%s' signaled an error #%u: %s" % (message.src.name, error.code, error.message))

    def mute(self, mute):
        self.pipeline.get_by_name("audiosink-{name}".format(name=self.name)).set_property(
            "volume", 1 if mute else 0)

    def on_level(self, bus, msg):
        name = msg.src.name
        if name == 'lvl' and self.level_callback:
            rms = msg.get_structure().get_value('rms')
            peak = msg.get_structure().get_value('peak')
            decay = msg.get_structure().get_value('decay')
            self.level_callback(rms, peak, decay)

    def on_lufs_sample(self, sink):
        # Runs in the streaming thread; only the numpy measurement happens
        # here, UI delivery is marshalled to the main loop.
        sample = sink.emit('pull-sample')
        if sample is None:
            return Gst.FlowReturn.OK
        try:
            buf = sample.get_buffer()
            ok, mapinfo = buf.map(Gst.MapFlags.READ)
            if not ok:
                return Gst.FlowReturn.OK
            try:
                data = np.frombuffer(mapinfo.data, dtype='<f4')
                structure = sample.get_caps().get_structure(0)
                channels = structure.get_value('channels')
                rate = structure.get_value('rate')
                if channels < self.lufs_channels:
                    return Gst.FlowReturn.OK
                frames = data.reshape(-1, channels)[:, :self.lufs_channels]
                if self.lufs_meter is None:
                    self.lufs_meter = ShortTermLoudness(
                        rate, self.lufs_channels, groups=self.lufs_groups)
                    self.true_peak_meter = TruePeakMeter(
                        rate, self.lufs_channels)
                values = self.lufs_meter.process(frames)
                channel_clips = self.true_peak_meter.process(frames)
                clips = [any(channel_clips[channel] for channel in group)
                         for group in self.lufs_groups]
                gonio_active = self.uses_gonio and (
                    self.gonio_active is None or self.gonio_active())
                if gonio_active:
                    if self.gonio_meter is None:
                        self.gonio_meter = GonioMeter(rate, 2)
                    gonio_points, gonio_correlation = \
                        self.gonio_meter.process(frames[:, :2])
            finally:
                buf.unmap(mapinfo)
            if (self.lufs_callback or self.clip_callback) \
                    and (values != self.lufs_values
                         or clips != self.clip_values):
                self.lufs_values = values
                self.clip_values = clips
                self.lufs_latest = values
                self.clip_latest = clips
                if not self.lufs_pending:
                    self.lufs_pending = True
                    GLib.idle_add(self.deliver_lufs)
            if gonio_active:
                self.gonio_latest = (gonio_points, gonio_correlation)
                if not self.gonio_pending:
                    self.gonio_pending = True
                    GLib.idle_add(self.deliver_gonio)
        except Exception:
            self.log.exception('Failed to measure LUFS')
        return Gst.FlowReturn.OK

    def deliver_lufs(self):
        self.lufs_pending = False
        if self.lufs_latest is not None and self.lufs_callback:
            self.lufs_callback(list(self.lufs_latest))
        if self.clip_latest is not None and self.clip_callback:
            self.clip_callback(list(self.clip_latest))
        return False

    def deliver_gonio(self):
        self.gonio_pending = False
        if self.gonio_latest is not None and self.gonio_callback:
            points, correlation = self.gonio_latest
            self.gonio_callback(points, correlation)
        return False

    def on_state_changed(self, bus, message):
        if message.parse_state_changed().newstate == Gst.State.PLAYING:
            self.video_drawing_area.show()
