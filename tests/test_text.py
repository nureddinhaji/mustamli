import pytest

from mustamli.config import Config
from mustamli.text import process


def digits(text):
    return process(text, Config(arabic_digits=True))


def test_text_is_unchanged_by_default():
    assert process('سنة 1452، وقال: نعم.', Config()) == 'سنة 1452، وقال: نعم.'


@pytest.mark.parametrize(
    ('text', 'expected'),
    [
        ('سنة 1452؟', 'سنة ١٤٥٢؟'),
        ('3.5 و1,000', '٣٫٥ و١٬٠٠٠'),
        ('الساعة 10:30', 'الساعة ١٠:٣٠'),
        ('انتهى 3.', 'انتهى ٣.'),
        ('mp3 x86 COVID-19 https://a.org/1', 'mp3 x86 COVID-19 https://a.org/1'),
    ],
)
def test_arabic_digits(text, expected):
    assert digits(text) == expected


def test_dots_without_a_digit_before_are_kept():
    assert digits('انتظر...3') == 'انتظر...٣'
