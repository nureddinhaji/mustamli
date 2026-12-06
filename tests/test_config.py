import re

import pytest

from mustamli import config
from mustamli.config import TEMPLATE, Config, ConfigError, load, write_template


def write(tmp_path, text):
    path = tmp_path / 'config.toml'
    path.write_text(text, encoding='utf-8')
    return path


def test_missing_file_gives_defaults(tmp_path):
    assert load(tmp_path / 'config.toml') == Config()


def test_written_template_loads_as_defaults(tmp_path):
    path = tmp_path / 'mustamli' / 'config.toml'
    assert write_template(path)
    assert load(path) == Config()


def test_uncommented_template_matches_the_defaults_plus_the_example(tmp_path):
    uncommented = re.sub(r'^# ', '', TEMPLATE, flags=re.MULTILINE)
    assert load(write(tmp_path, uncommented)) == Config(replacements=(('سطر جديد', '\n'),))


def test_template_is_never_overwritten(tmp_path):
    path = write(tmp_path, '[recording]\nmax_seconds = 60\n')
    assert not write_template(path)
    assert load(path).max_seconds == 60


def test_setting_is_read(tmp_path):
    assert load(write(tmp_path, '[recording]\nmax_seconds = 1200\n')) == Config(max_seconds=1200)


def test_replacement_phrase_spaces_are_normalized(tmp_path):
    path = write(tmp_path, '[text.replacements]\n" سطر  جديد " = "\\n"\n')
    assert load(path).replacements == (('سطر جديد', '\n'),)


def test_recording_settings_are_read(tmp_path):
    path = write(tmp_path, '[recording]\nmicrophone = "alsa_input.usb"\nsounds = true\n')
    assert load(path) == Config(microphone='alsa_input.usb', sounds=True)


def test_output_settings_are_read(tmp_path):
    path = write(tmp_path, '[output]\nmode = "clipboard"\nrestore_clipboard = true\n')
    assert load(path) == Config(mode='clipboard', restore_clipboard=True)


def test_text_settings_are_read_in_order(tmp_path):
    text = '[text]\narabic_digits = true\n[text.replacements]\n"ب" = "ج"\n"أ" = "ب"\n'
    assert load(write(tmp_path, text)) == Config(arabic_digits=True, replacements=(('ب', 'ج'), ('أ', 'ب')))


@pytest.mark.parametrize(
    ('text', 'message'),
    [
        ('[recording]\nmax_seconds = 9\n', r'\[recording\] max_seconds must be from 10 to 1200'),
        ('[recording]\nmax_seconds = 1201\n', 'from 10 to 1200'),
        ('[recording]\nmax_seconds = true\n', 'max_seconds must be a whole number'),
        ('[recording]\nmax_seconds = 60.0\n', 'max_seconds must be a whole number'),
        ('[recording]\nmax_seconds = "60"\n', 'max_seconds must be a whole number'),
        ('[recording]\nmicrophone = 2\n', r'\[recording\] microphone must be text in quotes'),
        ('[recording]\nsounds = "on"\n', r'\[recording\] sounds must be true or false'),
        (
            '[recording]\nmax_second = 60\n',
            r'unknown setting "max_second" in \[recording\]; did you mean "max_seconds"\?',
        ),
        ('[recordings]\n', r'unknown section \[recordings\]; did you mean "recording"\?'),
        ('[colors]\n', r'unknown section \[colors\]$'),
        ('max_seconds = 60\n', r'max_seconds must be under \[recording\]'),
        ('volume = 3\n', 'volume must be inside a section'),
        ('recording = 5\n', r'\[recording\] must be a section header, not a value'),
        ('[[recording]]\n', r'\[recording\] must be a section header, not a value'),
        ('[recording\n', r'config\.toml: .*line 1'),
        ('[output]\nmode = "type"\n', r'\[output\] mode must be "paste" or "clipboard"'),
        ('[output]\nmode = 1\n', r'\[output\] mode must be text in quotes'),
        ('[output]\nrestore_clipboard = "yes"\n', r'restore_clipboard must be true or false'),
        ('[text]\narabic_digits = 1\n', r'\[text\] arabic_digits must be true or false'),
        ('[text]\nreplacements = "x"\n', r'\[text\] replacements must be a table'),
        ('[text.replacements]\n" " = "x"\n', r'\[text.replacements\] has an empty phrase'),
        ('[text.replacements]\n"x" = 1\n', r'\[text.replacements\] "x" must be text in quotes'),
        ('[text.replacements.x]\n', r'\[text.replacements\] "x" must be text in quotes'),
    ],
)
def test_invalid_settings_name_the_problem(tmp_path, text, message):
    with pytest.raises(ConfigError, match=message):
        load(write(tmp_path, text))


def test_invalid_utf8_is_a_config_error(tmp_path):
    path = tmp_path / 'config.toml'
    path.write_bytes(b'[recording]\n# \xff\n')
    with pytest.raises(ConfigError, match='config.toml'):
        load(path)


def test_default_path_follows_xdg_config_home(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    assert config.config_path() == tmp_path / 'mustamli' / 'config.toml'
    (tmp_path / 'mustamli').mkdir()
    write(tmp_path / 'mustamli', '[recording]\nmax_seconds = 42\n')
    assert load() == Config(max_seconds=42)
