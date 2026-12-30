"""The Live set name rule, with the same cases as harmkit's presets.rs tests."""
from m2m.core import live_set as ls


def test_set_name_comes_before_the_ableton_suffix():
    assert ls.set_name_from_title("Sands of Meditation - Ableton Live 12 Suite") == "Sands of Meditation"
    assert ls.set_name_from_title("Sands of Meditation* - Ableton Live 12 Suite") == "Sands of Meditation"
    assert ls.set_name_from_title("Sands - v2 - Ableton Live 12 Suite") == "Sands - v2"
    assert ls.set_name_from_title("Warm Glass - Ableton Live 12 Suite [C:\\Music\\Warm Glass]") == "Warm Glass"
    assert ls.set_name_from_title("Ableton Live 12 Suite - Old Order") == "Old Order"
    assert ls.set_name_from_title("Ableton Live 12 Suite") is None
    assert ls.set_name_from_title(" - Ableton Live 12 Suite") is None
    assert ls.set_name_from_title("Notepad - notes.txt") is None


def test_untitled_and_case_insensitive_names():
    assert ls.is_untitled("Untitled") and ls.is_untitled(" untitled ")
    assert not ls.is_untitled("Alias")
    assert ls.find_name("Funky Bass", ["alias", "funky bass"]) == "funky bass"
    assert ls.find_name("Severance", ["alias"]) is None


def test_set_from_window_titles_takes_live_main_windows_only():
    assert ls.set_from_window_titles(["Inbox - Mail", "Severance - Ableton Live 12 Suite"]) == "Severance"
    assert ls.set_from_window_titles(["Docs - Ableton Live 12 Suite - Google Chrome"]) is None
    assert ls.set_from_window_titles(["Sands - v2 - Ableton Live 12 Suite"]) == "Sands - v2"
    assert ls.set_from_window_titles([]) is None


def test_find_name_ignores_case_in_either_direction():
    names = ["Alias", "Mixed CASE Set"]
    assert ls.find_name("mixed case set", names) == "Mixed CASE Set"
    assert ls.find_name("ALIAS", names) == "Alias"
