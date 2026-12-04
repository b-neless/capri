import pytest

from capri.ui.hotkeys import MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, MOD_SHIFT, parse_hotkey


def test_parse_hotkeys():
    assert parse_hotkey("Ctrl+Alt+O") == (MOD_NOREPEAT | MOD_CONTROL | MOD_ALT, ord("O"))
    assert parse_hotkey("ctrl+alt+shift+x") == (MOD_NOREPEAT | MOD_CONTROL | MOD_ALT | MOD_SHIFT, ord("X"))
    assert parse_hotkey("Ctrl+F12")[1] == 0x7B


@pytest.mark.parametrize("bad", ["O", "Ctrl+", "Ctrl+Banana"])
def test_bad_hotkeys(bad):
    with pytest.raises(ValueError):
        parse_hotkey(bad)
