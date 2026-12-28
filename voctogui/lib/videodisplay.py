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
        self.lufs_channels = 0
        self.lufs_values = []
        self.lufs_elements = {}
        self.uses_lufs = False
        if has_audio and lufs_channels:
            if Gst.ElementFactory.find('ebur128level') is None:
                self.log.warning(
                    'GStreamer element ebur128level is not available; '
                    'falling back to dBFS for the track level graph')
            else:
                input_channels = Config.getAudioChannels()
                self.lufs_channels = min(lufs_channels, input_channels)
                self.lufs_values = [float('-inf')] * self.lufs_channels
                self.lufs_elements = {
                    'lufs-{}'.format(i): i
                    for i in range(self.lufs_channels)
                }
                self.uses_lufs = self.lufs_channels > 0
                if self.uses_lufs and audio_display is not None \
                        and hasattr(audio_display, 'enable_track_lufs'):
                    audio_display.enable_track_lufs()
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

                input_channels = Config.getAudioChannels()
                for idx in range(self.lufs_channels):
                    row = [1.0 if ch == idx else 0.0
                           for ch in range(input_channels)]
                    matrix = str([row]).replace('[', '<').replace(']', '>')
                    audio_pipe += """
                    audio-tee-{name}.
                    ! queue
                        name=queue-audio-lufs-{idx}-{name}
                    ! audiomixmatrix
                        in-channels={input_channels}
                        out-channels=1
                        matrix="{matrix}"
                    ! ebur128level
                        name=lufs-{idx}
                        interval=50000000
                        mode=short-term
                    ! fakesink
                    """.format(name=name, idx=idx,
                               input_channels=input_channels,
                               matrix=matrix)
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
        name = msg.src.name
        if name == 'lvl' and self.level_callback:
            rms = msg.get_structure().get_value('rms')
            peak = msg.get_structure().get_value('peak')
            decay = msg.get_structure().get_value('decay')
            self.level_callback(rms, peak, decay)
        elif name in self.lufs_elements and self.lufs_callback:
            structure = msg.get_structure()
            if structure.get_name() == 'ebur128-level' \
                    and structure.has_field('shortterm-loudness'):
                self.lufs_values[self.lufs_elements[name]] = \
                    structure.get_value('shortterm-loudness')
                self.lufs_callback(list(self.lufs_values))

    def on_state_changed(self, bus, message):
        if message.parse_state_changed().newstate == Gst.State.PLAYING:
            self.video_drawing_area.show()
