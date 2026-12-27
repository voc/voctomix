from unittest.mock import Mock, patch

from vocto.composite_commands import CompositeCommand
from voctogui.lib.toolbar import mix
from voctogui.lib.toolbar.mix import MixToolbarController


def make_controller(preview_command, live_output):
    controller = MixToolbarController.__new__(MixToolbarController)
    controller._last_click = {}
    controller.log = Mock()
    controller.overlay_controller = Mock()
    controller.overlay_controller.isAutoOff.return_value = False
    controller.preview_controller = Mock()
    controller.preview_controller.command.return_value = preview_command
    controller.preview_controller.output = live_output
    controller.mix = {}
    return controller


def click(controller, button_id):
    button = Mock()
    button.get_name.return_value = button_id
    with patch.object(mix.Connection, 'send') as send:
        controller.on_btn_clicked(button)
    return send


def test_cut_with_composite_change_restores_previous_preview():
    preview = CompositeCommand('lec', 'slides', 'cam1')
    live = CompositeCommand('fs', 'cam2', 'cam1')
    controller = make_controller(preview, live)

    send = click(controller, 'cut')

    send.assert_called_once_with('cut', 'lec(slides,cam1)')
    controller.preview_controller.set_command.assert_called_once()
    command, do_test = controller.preview_controller.set_command.call_args.args
    assert command == live
    assert command is not live
    assert do_test is False
    assert live == CompositeCommand('fs', 'cam2', 'cam1')


def test_cut_with_source_only_change_restores_previous_preview():
    preview = CompositeCommand('fs', 'cam1', 'slides')
    live = CompositeCommand('fs', 'cam1', 'cam2')
    controller = make_controller(preview, live)

    send = click(controller, 'cut')

    send.assert_called_once_with('cut', 'fs(cam1,slides)')
    controller.preview_controller.set_command.assert_called_once()
    command, do_test = controller.preview_controller.set_command.call_args.args
    assert command == live
    assert command is not live
    assert do_test is False
    assert live == CompositeCommand('fs', 'cam1', 'cam2')


def test_retake_copies_live_output_without_mutating_it():
    preview = CompositeCommand('lec', 'slides', 'cam1')
    live = CompositeCommand('fs', 'cam2', 'cam1')
    controller = make_controller(preview, live)

    click(controller, 'retake')

    controller.preview_controller.set_command.assert_called_once()
    command, do_test = controller.preview_controller.set_command.call_args.args
    assert command == live
    assert command is not live
    assert do_test is False
    assert live == CompositeCommand('fs', 'cam2', 'cam1')


def click_at(controller, button_id, now):
    button = Mock()
    button.get_name.return_value = button_id
    with patch.object(mix.Connection, 'send') as send, \
            patch.object(mix.time, 'monotonic', return_value=now):
        controller.on_btn_clicked(button)
    return send


def test_double_click_on_cut_within_debounce_interval_is_ignored():
    preview = CompositeCommand('lec', 'slides', 'cam1')
    live = CompositeCommand('fs', 'cam2', 'cam1')
    controller = make_controller(preview, live)

    click_at(controller, 'cut', 100.0)
    send = click_at(controller, 'cut', 100.1)

    send.assert_not_called()
    controller.preview_controller.set_command.assert_called_once()


def test_double_click_on_trans_within_debounce_interval_is_ignored():
    preview = CompositeCommand('lec', 'slides', 'cam1')
    live = CompositeCommand('fs', 'cam2', 'cam1')
    controller = make_controller(preview, live)

    click_at(controller, 'trans', 100.0)
    send = click_at(controller, 'trans', 100.1)

    send.assert_not_called()
    controller.preview_controller.set_command.assert_called_once()


def test_cut_can_be_clicked_again_after_debounce_interval():
    preview = CompositeCommand('lec', 'slides', 'cam1')
    live = CompositeCommand('fs', 'cam2', 'cam1')
    controller = make_controller(preview, live)

    click_at(controller, 'cut', 100.0)
    send = click_at(controller, 'cut', 100.2)

    send.assert_called_once_with('cut', 'lec(slides,cam1)')
    assert controller.preview_controller.set_command.call_count == 2


def test_different_buttons_are_not_debounced_against_each_other():
    preview = CompositeCommand('lec', 'slides', 'cam1')
    live = CompositeCommand('fs', 'cam2', 'cam1')
    controller = make_controller(preview, live)

    click_at(controller, 'cut', 100.0)
    send = click_at(controller, 'trans', 100.05)

    send.assert_called_once_with('transition', 'lec(slides,cam1)')
