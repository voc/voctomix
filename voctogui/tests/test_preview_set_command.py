import unittest
from unittest.mock import MagicMock

from vocto.composite_commands import CompositeCommand
from voctogui.lib.toolbar.preview import PreviewToolbarController


def buttons(*ids):
    return {id: {'button': MagicMock()} for id in ids}


class PreviewSetCommandTest(unittest.TestCase):
    def setUp(self):
        # bypass __init__, which needs a window and a server connection
        self.preview = PreviewToolbarController.__new__(
            PreviewToolbarController)
        self.preview.log = MagicMock()
        self.preview.composites = buttons('fs', 'sbs')
        self.preview.sourcesA = buttons('cam1', 'slides')
        self.preview.sourcesB = buttons('cam1', 'slides')
        self.preview.mods = {}
        self.preview.modstates = {}
        self.preview.composite = 'sbs'
        self.preview.sourceA = 'cam1'
        self.preview.sourceB = 'slides'

    def test_selects_buttons(self):
        self.preview.set_command('fs(slides,cam1)', False)

        self.preview.composites['fs']['button'].set_active.assert_called_with(True)
        self.preview.sourcesA['slides']['button'].set_active.assert_called_with(True)
        self.preview.sourcesB['cam1']['button'].set_active.assert_called_with(True)

    def test_composite_without_button(self):
        self.preview.set_command('pip(slides,cam1)', False)

        for item in self.preview.composites.values():
            item['button'].set_active.assert_not_called()
        self.preview.sourcesA['slides']['button'].set_active.assert_called_with(True)
        self.preview.sourcesB['cam1']['button'].set_active.assert_called_with(True)

    def test_sources_without_button(self):
        self.preview.set_command(CompositeCommand('fs', 'cam2', 'cam3'), False)

        self.preview.composites['fs']['button'].set_active.assert_called_with(True)
        for item in [*self.preview.sourcesA.values(),
                     *self.preview.sourcesB.values()]:
            item['button'].set_active.assert_not_called()
