#!/usr/bin/env python3
import logging
import os
import json
import math
import time
from configparser import NoOptionError

from gi.repository import Gtk, Gdk, GObject
import voctogui.lib.connection as Connection

from voctogui.lib.config import Config
from vocto.port import Port

class AudioDisplay(object):
    FALLBACK_SMOOTHING_SECONDS = 0.3

    def __init__(self, audio_box, source, uibuilder, has_volume=True,
                 track_level_widget=None):
        self.log = logging.getLogger('VideoPreviewsController')
        self.source = source
        self.panel = None
        self.panels = dict()
        self.audio_streams = None
        self.volume_sliders = {}
        self.track_level_widget = track_level_widget
        self.track_lufs_enabled = False
        self._fallback_state = None
        self._fallback_time = None
        self.track_count = (Config.getNumAudioStreams()
                            if track_level_widget is not None else None)
        if source in Config.getSources():
            self.audio_streams = Config.getAudioStreams().get_source_streams(source)
            for name, stream in self.audio_streams.items():
                self.panels[name] = self.createAudioPanel(
                    name, audio_box, has_volume, uibuilder)
        else:
            self.panel = self.createAudioPanel(source, audio_box, has_volume, uibuilder)

    def createAudioPanel(self, name, audio_box, has_volume, uibuilder):
        audio = uibuilder.load_check_widget('audio',
                                            os.path.dirname(uibuilder.uifile) +
                                            "/audio.ui")
        audio_box.pack_start(audio, fill=False,
                             expand=False, padding=0)
        audio_label = uibuilder.find_widget_recursive(audio, 'audio_label')
        audio_label.set_label(name.upper())

        self.init_volume_slider(name, audio, has_volume, uibuilder)

        return {"level": uibuilder.find_widget_recursive(audio, 'audio_level_display')}

    def callback(self, rms, peak, decay):
        if self.audio_streams:
            for name, streams in self.audio_streams.items():
                _rms = [0] * len(streams)
                _peak = [0] * len(streams)
                _decay = [0] * len(streams)
                for stream in streams:
                    _rms[stream.channel] = rms[stream.source_channel]
                    _peak[stream.channel] = peak[stream.source_channel]
                    _decay[stream.channel] = decay[stream.source_channel]
                self.panels[name]["level"].level_callback(_rms, _peak, _decay)
        elif self.panel:
            self.panel["level"].level_callback(rms, peak, decay)
            if self.track_level_widget is not None \
                    and not self.track_lufs_enabled:
                # Fallback when LUFS measurement is unavailable: limit the
                # graph to configured audio tracks if requested and smooth
                # the dBFS values over roughly 0.3 seconds.
                count = self.track_count
                rms, peak, decay = self._smooth_fallback(
                    rms[:count], peak[:count], decay[:count])
                self.track_level_widget.level_callback(rms, peak, decay)

    def _smooth_fallback(self, rms, peak, decay):
        values = (list(rms), list(peak), list(decay))
        now = time.monotonic()
        if self._fallback_state is None \
                or any(len(state) != len(value)
                       for state, value in zip(self._fallback_state, values)):
            self._fallback_state = values
            self._fallback_time = now
            return rms, peak, decay

        dt = max(now - self._fallback_time, 0.0)
        self._fallback_time = now
        alpha = 1.0 - math.exp(-dt / self.FALLBACK_SMOOTHING_SECONDS)
        for state, new_values in zip(self._fallback_state, values):
            for i, value in enumerate(new_values):
                if not math.isfinite(value) or not math.isfinite(state[i]):
                    state[i] = value
                else:
                    state[i] += alpha * (value - state[i])
        return tuple(list(state) for state in self._fallback_state)

    def get_track_level_channels(self):
        if self.track_level_widget is None:
            return 0
        channels = Config.getAudioChannels()
        if self.track_count is None:
            return channels
        return min(self.track_count, channels)

    def enable_track_lufs(self):
        self.track_lufs_enabled = True

    def lufs_callback(self, lufs):
        if self.track_level_widget is not None:
            self.track_level_widget.level_callback(lufs, lufs, lufs)

    def init_volume_slider(self, name, audio_box, has_volume, uibuilder):
        volume_slider = uibuilder.find_widget_recursive(audio_box,
                                                        'audio_level')

        if has_volume:
            volume_signal = volume_slider.connect('value-changed',
                                                  self.slider_changed)
            volume_slider.set_name(name)
            volume_slider.add_mark(-20.0, Gtk.PositionType.LEFT, "")
            volume_slider.add_mark(0.0, Gtk.PositionType.LEFT, "0")
            volume_slider.add_mark(10.0, Gtk.PositionType.LEFT, "")

            def slider_format(scale, value):
                if value == -20.0:
                    return "-\u221e\u202fdB"
                else:
                    return "{:.{}f}\u202fdB".format(value,
                                                    scale.get_digits())
            volume_slider.connect('format-value', slider_format)
            self.volume_sliders[name] = (volume_slider, volume_signal)
            if not Config.getVolumeControl():
                volume_slider.set_sensitive(False)

            Connection.on('audio_status', self.on_audio_status)
            Connection.send('get_audio')
        else:
            volume_slider.set_no_show_all(True)
            volume_slider.hide()

    def slider_changed(self, slider):
        stream = slider.get_name()
        value = slider.get_value()
        volume = 10 ** (value / 20) if value > -20.0 else 0
        self.log.debug("slider_changed: {}: {:.4f}".format(stream, volume))
        Connection.send('set_audio_volume {} {:.4f}'.format(stream, volume))

    def on_audio_status(self, *volumes):
        volumes_json = "".join(volumes)
        volumes = json.loads(volumes_json)

        for stream, volume in volumes.items():
            if stream in self.volume_sliders:
                volume = 20.0 * math.log10(volume) if volume > 0 else -20.0
                slider, signal = self.volume_sliders[stream]
                # Temporarily block the 'value-changed' signal,
                # so we don't (re)trigger it when receiving (our) changes
                GObject.signal_handler_block(slider, signal)
                slider.set_value(volume)
                GObject.signal_handler_unblock(slider, signal)
