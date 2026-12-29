import logging
import socket

from gi.repository import Gst

from vocto.video_codecs import construct_video_encoder_pipeline
from voctocore.lib.avnode import AVIONode

from voctocore.lib.config import Config
from voctocore.lib.args import Args

class AVPreviewOutput(AVIONode):
    log: logging.Logger
    source: str
    _port: int
    _connections: int
    bin: str

    def __init__(self, source: str, port: int, use_audio_mix: bool=False, audio_blinded: bool=False):
        # create logging interface
        if not hasattr(self, 'log'):
            self.log = logging.getLogger('AVPreviewOutput[{}]'.format(source))

        # remember things
        self.source = source
        self._port = port
        self._connections = 0

        # open bin
        self.bin = "" if Args.no_bins else """
            bin.(
                name=AVPreviewOutput-{source}
                """.format(source=self.source)

        # video pipeline
        if source in Config.getVideoSources(internal=True):
            self.bin += """
                    video-{source}.
                    ! {vcaps}
                    ! queue
                        leaky=downstream
                        max-size-time=100000000
                        name=queue-preview-video-{source}
                    {vpipeline}
                    ! queue
                        leaky=downstream
                        max-size-time=100000000
                        name=queue-mux-preview-{source}
                    ! mux-preview-{source}.
                    """.format(source=self.source,
                               vpipeline=construct_video_encoder_pipeline(Config, 'previews'),
                               vcaps=Config.getVideoCaps()
                               )

        # audio pipeline
        if use_audio_mix or source in Config.getAudioSources(internal=True):
            self.bin += """
                    {use_audio}audio-{audio_source}{audio_blinded}.
                    ! queue
                        leaky=downstream
                        max-size-time=100000000
                        name=queue-preview-audio-{source}
                    ! audioconvert
                    ! audio/x-raw,channel-mask=(bitmask)0
                    ! opusenc bitrate=128000
                    ! opusparse
                    ! queue
                        leaky=downstream
                        max-size-time=100000000
                        name=queue-mux-preview-audio-{source}
                    ! mux-preview-{source}.
                    """.format(source=self.source,
                               use_audio="" if use_audio_mix else "source-",
                               audio_source="mix" if use_audio_mix else self.source,
                               audio_blinded="-blinded" if audio_blinded else ""
                               )

        # playout pipeline
        self.bin += """
                mpegtsmux
                    name=mux-preview-{source}
                ! queue
                    leaky=downstream
                    max-size-time=100000000
                    name=queue-srt-preview-{source}
                ! srtserversink
                    name=srt-preview-{source}
                    uri=srt://:{port}
                    localaddress=::
                    latency={latency}
                    wait-for-connection=false
                    sync=false
                """.format(source=self.source,
                           port=self._port,
                           latency=Config.getPreviewSRTLatency())

        # close bin
        self.bin += "" if Args.no_bins else "\n)\n"

    def port(self) -> str:
        return "%s:%d" % (socket.gethostname(), self._port)

    def num_connections(self) -> int:
        return self._connections

    def audio_channels(self) -> int:
        return Config.getNumAudioStreams()

    def video_channels(self) -> int:
        return 1

    def is_input(self) -> bool:
        return False

    def __str__(self) -> str:
        return 'AVPreviewOutput[{}]'.format(self.source)

    def attach(self, pipeline: Gst.Pipeline):
        self.pipeline = pipeline
        sink = self.pipeline.get_by_name("srt-preview-{}".format(self.source))
        if sink is None:
            raise Exception("could not find pipeline element for {}".format(self))

        def on_caller_added(srt_sink: Gst.Element, *args):
            self._connections += 1
            self.log.info('SRT caller connected (%u connected)', self._connections)

        def on_caller_removed(srt_sink: Gst.Element, *args):
            self._connections = max(0, self._connections - 1)
            self.log.info('SRT caller disconnected (%u connected)', self._connections)

        sink.connect('caller-added', on_caller_added)
        sink.connect('caller-removed', on_caller_removed)
