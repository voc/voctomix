import threading

import mock

from voctocore.lib.videomix import VideoMix
from voctocore.tests.helper.voctomix_test import VoctomixTest
from voctocore.tests.mocks import args_mock
from voctocore.tests.mocks.config import config_mock


class FakeScene:
    """Stand-in for Scene that records pushes and can pause mid-update."""

    def __init__(self, sources):
        self.frames = {s: None for s in sources}
        self.committed = {}
        self.dirty = False
        self.pushes = []
        self.pause_on_set_source = None
        self.set_started = threading.Event()
        self.set_resume = threading.Event()
        self.pause_source = None
        self.paused = threading.Event()
        self.resume = threading.Event()

    def set(self, source, frame):
        self.frames[source] = [frame]
        self.dirty = True
        if source == self.pause_on_set_source:
            self.set_started.set()
            self.set_resume.wait(5)

    def commit(self, source, frames):
        self.committed[source] = list(frames)
        self.frames[source] = list(frames)
        self.dirty = True

    def push(self, at_time=0):
        pushed = {}
        for source in list(self.frames):
            frames = self.frames[source]
            if source == self.pause_source and frames is None:
                self.paused.set()
                self.resume.wait(5)
            pushed[source] = frames
            self.frames[source] = None
        self.pushes.append(pushed)
        self.dirty = False


@mock.patch("voctocore.lib.videomix.Args", args_mock)
@mock.patch("voctocore.lib.videomix.Config", config_mock)
class BackgroundSceneThreadSafety(VoctomixTest):
    @mock.patch("voctocore.lib.videomix.Args", args_mock)
    @mock.patch("voctocore.lib.videomix.Config", config_mock)
    def setUp(self):
        super().setUp()
        config_mock.resetToDefaults()
        config_mock.given("mix", "backgrounds", "bg_lec,bg_fs")
        config_mock.given("source.bg_lec", "kind", "img")
        config_mock.given("source.bg_lec", "file", "bg_lec.png")
        config_mock.given("source.bg_lec", "composites", "lec")
        config_mock.given("source.bg_fs", "kind", "img")
        config_mock.given("source.bg_fs", "file", "bg_fs.png")
        config_mock.given("source.bg_fs", "composites", "fs")
        self.vmix = VideoMix()
        self.vmix.scene = FakeScene(self.vmix.sources)
        self.vmix.bgScene = FakeScene(self.vmix.bgSources)
        self.vmix.getPlayTime = lambda: 0
        self.vmix.compositeMode = "fs"
        self.vmix.sourceA = "slides"
        self.vmix.sourceB = "cam1"

    def test_handoff_does_not_clobber_background_fade(self):
        bg = self.vmix.bgScene
        # pause setCompositeEx right after the old background was made visible
        bg.pause_on_set_source = "bg_fs"
        # pause the handoff push while the new background has not been committed yet
        bg.pause_source = "bg_lec"

        update = threading.Thread(target=self.vmix.setCompositeEx,
                                  args=("lec", "slides", "cam1", True))
        update.start()
        self.assertTrue(bg.set_started.wait(2),
                        "setCompositeEx did not reach background update")

        handoff = threading.Thread(target=self.vmix.on_handoff, args=(None, None))
        handoff.start()

        raced = bg.paused.wait(0.3)

        bg.set_resume.set()
        update.join(5)
        if raced:
            bg.resume.set()
        handoff.join(5)

        self.assertFalse(update.is_alive(), "setCompositeEx did not finish")
        self.assertFalse(handoff.is_alive(), "handoff did not finish")
        self.assertTrue(bg.pushes, "background scene was never pushed")
        last_push = bg.pushes[-1]
        self.assertIn("bg_lec", bg.committed, "background fade was never committed")
        self.assertEqual(last_push["bg_lec"], bg.committed["bg_lec"],
                         "background fade-in was lost during concurrent push")

    def test_warns_only_when_no_transition_was_found(self):
        with self.assertNoLogs("VideoMix", level="WARNING"):
            self.vmix.setCompositeEx("lec", "slides", "cam1", True)

        self.vmix.compositeMode = "fs"
        self.vmix.sourceA = "slides"
        self.vmix.sourceB = "cam1"
        with mock.patch.object(self.vmix.transitions, "solve",
                               return_value=(None, False)):
            with self.assertLogs("VideoMix", level="WARNING") as logs:
                self.vmix.setCompositeEx("lec", "slides", "cam1", True)

        self.assertTrue(any("No transition found" in line for line in logs.output))
