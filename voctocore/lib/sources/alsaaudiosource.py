#!/usr/bin/env python3
import logging

from configparser import NoOptionError
from gi.repository import Gst

from voctocore.lib.config import Config
from voctocore.lib.sources.avsource import AVSource


class AlsaAudioSource(AVSource):

    def __init__(self, name, has_audio=True, has_video=False,
                 force_num_streams=None):
        super().__init__('AlsaAudioSource', name, has_audio, has_video,
                         force_num_streams)
        self.device = Config.getAlsaAudioDevice(name)
        self.name = name

        self.build_pipeline()

    def port(self):
        return "AlsaAudio {}".format(self.device)

    def num_connections(self):
        return 1

    def __str__(self):
        return 'AlsaAudioSource[{name}] ({device})'.format(
            name=self.name,
            device=self.device
        )

    def build_audioport(self):
        # Follow the voctocore clock instead of the sound-card clock so this
        # source does not drift against the other mixer inputs. ``resample``
        # makes the source continuously resample to the pipeline clock.
        return """alsasrc
                    name=alsaaudiosrc-{name}
                    device={device}
                    provide-clock={provide_clock}
                    slave-method={slave_method}
                  ! audioconvert
                  ! audioresample
                """.format(
            device=self.device,
            name=self.name,
            provide_clock='true' if Config.getAudioProvideClock(self.name) else 'false',
            slave_method=Config.getAudioSlaveMethod(self.name),
        )
