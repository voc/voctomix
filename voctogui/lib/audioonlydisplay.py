import logging
import sys

from gi.repository import Gst, Gdk

from voctogui.lib.args import Args
from voctogui.lib.config import Config
from voctogui.lib.clock import Clock

from vocto.port import Port
from vocto.debug import gst_generate_dot
from vocto.pretty import pretty
from voctogui.lib.streamsource import construct_stream_source
import voctogui.lib.connection as Connection

class AudioOnlyDisplay(object):
    """Displays a Voctomix-AudioOnly-Stream into a GtkWidget"""

    def __init__(self, audio_display, port, name, play_audio=False, use_srt=False):
        self.log = logging.getLogger('AudioOnlyDisplay:%s' % name)
        self.name = name
        self.level_callback = None if audio_display is None else audio_display.callback

        # Setup Server-Connection, Demuxing and Decoding
        host = Connection.ip or Config.getHost()
        pipe = construct_stream_source(
            host, port, name, use_srt,
            Config.getPreviewSRTLatency())

        # add an Audio-Path through a level-Element
        audio_decoder = "! opusdec\n            ! audioconvert\n            " if use_srt else ""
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
            self.log.debug("Generating DOT image of audioonlydisplay pipeline")
            gst_generate_dot(self.pipeline, "gui.audioonlydisplay.{}".format(name), Args.gst_debug_details)

        self.pipeline.use_clock(Clock)

        bus = self.pipeline.get_bus()
        bus.add_signal_watch()

        bus.connect('message::error', self.on_error)
        bus.connect("message::element", self.on_level)
        
        self.log.info("Launching Display-Pipeline")
        self.pipeline.set_state(Gst.State.PLAYING)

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
