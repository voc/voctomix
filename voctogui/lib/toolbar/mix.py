#!/usr/bin/env python3
import copy
import os
import logging
import time

from gi.repository import Gtk
import voctogui.lib.connection as Connection

from voctogui.lib.config import Config
from vocto.composite_commands import CompositeCommand
from voctogui.lib.toolbar.buttons import Buttons
from voctogui.lib.uibuilder import UiBuilder


class MixToolbarController(object):
    """Manages Accelerators and Clicks on the Preview Composition Toolbar-Buttons"""

    # ignore repeat clicks on the same button within this many seconds
    DEBOUNCE_SECONDS = 0.2

    def __init__(self, win, uibuilder, preview_controller, overlay_controller):
        self.initialized = False
        self._last_click = {}
        self.preview_controller = preview_controller
        self.overlay_controller = overlay_controller
        self.log = logging.getLogger('PreviewToolbarController')

        accelerators = Gtk.AccelGroup()
        win.add_accel_group(accelerators)

        self.mix = Buttons(Config.getToolbarMix())

        self.toolbar_composites = uibuilder.find_widget_recursive(win, 'toolbar_mix')
        self.toolbar_presets = uibuilder.find_widget_recursive(win, 'toolbar_mix1')

        self.mix.create(self.toolbar_composites, accelerators,
                        self.on_btn_clicked, radio=False)
        self.mix.create(self.toolbar_presets, accelerators,
                        self.on_btn_clicked, radio=False)
        Connection.on('best', self.on_best)

    def on_btn_clicked(self, btn):
        id = btn.get_name()

        now = time.monotonic()
        if id in self._last_click and now - self._last_click[id] < self.DEBOUNCE_SECONDS:
            self.log.info('Ignoring debounced click on %s', id)
            return
        self._last_click[id] = now

        # on transition hide overlay if AUTO-OFF is on
        if self.overlay_controller.isAutoOff() and id != 'retake':
            Connection.send('show_overlay',str(False))

        command = self.preview_controller.command()
        if id == 'cut':
            previous = copy.copy(self.preview_controller.output)
            self.log.info('Sending new composite: %s', command)
            Connection.send('cut', str(command))
            self.preview_controller.set_command(previous, False)
        elif id == 'trans':
            previous = copy.copy(self.preview_controller.output)
            self.log.info(
                'Sending new composite (using transition): %s', command)
            Connection.send('transition', str(command))
            self.preview_controller.set_command(previous, False)
        elif id == 'retake':
            self.preview_controller.set_command(
                copy.copy(self.preview_controller.output), False)
            Connection.send('get_composite')
        else:
            Connection.send('get_composite')
        if "retake" in self.mix: self.mix['retake']['button'].set_sensitive(self.preview_controller.command() != self.preview_controller.output)

    def on_best(self, best, targetA, targetB):
        command = self.preview_controller.command()
        if "retake" in self.mix: self.mix['retake']['button'].set_sensitive(command != self.preview_controller.output)
        if "trans" in self.mix: self.mix['trans']['button'].set_sensitive(best == "transition")
        if "cut" in self.mix: self.mix['cut']['button'].set_sensitive((best == "transition" or best == "cut"))
