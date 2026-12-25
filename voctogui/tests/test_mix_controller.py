from unittest.mock import Mock, patch

from vocto.composite_commands import CompositeCommand
from voctogui.lib.toolbar import mix
from voctogui.lib.toolbar.mix import MixToolbarController


def make_controller(preview_command, live_output):
    controller = MixToolbarController.__new__(MixToolbarController)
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
