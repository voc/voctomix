import logging
import sys

from gi.repository import Gst, Gdk

from voctogui.lib.args import Args
from voctogui.lib.config import Config
from voctogui.lib.clock import Clock

from vocto.port import Port
from vocto.debug import gst_generate_dot
from vocto.pretty import pretty
from vocto.video_codecs import construct_video_decoder_pipeline
from voctogui.lib.streamsource import construct_stream_source
import voctogui.lib.connection as Connection


class VideoDisplay(object):
    """Displays a Voctomix-Video-Stream into a GtkWidget"""

    def __init__(self, video_drawing_area, audio_display, port, name, width=None, height=None,
                 has_audio=True, play_audio=False, use_srt=False):
        self.log = logging.getLogger('VideoDisplay:%s' % name)
        self.name = name
        self.video_drawing_area = video_drawing_area
        self.level_callback = None if audio_display is None else audio_display.callback
        video_decoder = None

        # Setup Server-Connection, Demuxing and Decoding
        host = Connection.ip or Config.getHost()
        pipe = construct_stream_source(
            host, port, name, use_srt,
            Config.getPreviewSRTLatency())

        if Config.getPreviewsEnabled():
            self.log.info('using encoded previews instead of raw-video')

            pipe += """
                demux-{name}.
                ! queue
                    leaky=downstream
                    max-size-time=200000000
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
                    leaky=downstream
                    max-size-time=200000000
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

        else:
            raise Exception(
                'Invalid Videodisplay-System configured: %s' % videosystem
            )

        if use_srt:
            # SRT adds latency, so don't let the sink drop late frames against
            # the core clock (sinks default to max-lateness=5ms).
            pipe += "                sync=false\n"

        if has_audio:
            # add an Audio-Path through a level-Element
            audio_decoder = "! opusdec\n                ! audioconvert\n                " if use_srt else ""
            pipe += """
                demux-{name}.
                ! queue
                    leaky=downstream
                    max-size-time=200000000
                    name=queue-audio-{name}
                {audio_decoder}! level
                    name=lvl
                    interval=50000000
                ! audioconvert
                """.format(name=name,
                           audio_decoder=audio_decoder)

            # If Playback is requested, push fo pulseaudio
            if play_audio:
                pipe += """ ! pulsesink
                                name=audiosink-{name}
                                {audio_sync}
                            """.format(name=name,
                                       audio_sync='sync=false' if use_srt else '')
            else:
                pipe += """ ! fakesink
                            """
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

        if Args.dot:
            self.log.debug("Generating DOT image of videodisplay pipeline")
            gst_generate_dot(self.pipeline, "gui.videodisplay.{}".format(name), Args.gst_debug_details)

        self.pipeline.use_clock(Clock)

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
        self.xid = self.video_drawing_area.get_property('window').get_xid()

        self.log.debug('Realized Drawing-Area with xid %u', self.xid)
        self.video_drawing_area.realize()

        self.log.info("Launching Display-Pipeline")
        self.pipeline.set_state(Gst.State.PLAYING)

    def on_syncmsg(self, bus, msg):
        if type(msg) == Gst.Message and self.imagesink:
            if msg.get_structure().get_name() == "prepare-window-handle":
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
        if self.level_callback and msg.src.name == 'lvl':
            rms = msg.get_structure().get_value('rms')
            peak = msg.get_structure().get_value('peak')
            decay = msg.get_structure().get_value('decay')
            self.level_callback(rms, peak, decay)

    def on_state_changed(self, bus, message):
        if message.parse_state_changed().newstate == Gst.State.PLAYING:
            self.video_drawing_area.show()
