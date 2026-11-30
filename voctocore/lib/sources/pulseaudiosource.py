#!/usr/bin/env python3
import logging

from configparser import NoOptionError
from gi.repository import Gst

from voctocore.lib.config import Config
from voctocore.lib.sources.avsource import AVSource


class PulseAudioSource(AVSource):

    def __init__(self, name, has_audio=True, has_video=False,
                 force_num_streams=None):
        super().__init__('PulseAudioSource', name, has_audio, has_video,
                         force_num_streams)
        self.device = Config.getPulseAudioDevice(name)
        self.name = name

        self.build_pipeline()

    def port(self):
        return "PulseAudio {}".format(self.device)

    def num_connections(self):
        return 1

    def __str__(self):
        return 'PulseAudioSource[{name}] ({device})'.format(
            name=self.name,
            device=self.device
        )

    def build_audioport(self):
        # Follow the voctocore clock instead of the PulseAudio clock so this
        # source does not drift against the other mixer inputs. ``resample``
        # makes the source continuously resample to the pipeline clock.
        return """pulsesrc
                    name=pulseaudiosrc-{name}
                    device={device}
                    client-name=voc2mix
                    provide-clock={provide_clock}
                    slave-method={slave_method}
                  ! audioconvert
                  ! audioresample""".format(
            device=self.device,
            name=self.name,
            provide_clock='true' if Config.getAudioProvideClock(self.name) else 'false',
            slave_method=Config.getAudioSlaveMethod(self.name),
        )
