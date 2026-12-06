import pytest

from mustamli.config import Config
from mustamli.text import process


def digits(text):
    return process(text, Config(arabic_digits=True))


def replaced(text, *pairs):
    return process(text, Config(replacements=pairs))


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


def test_replacement_matches_whole_words_only():
    assert replaced('أسطر سطر', ('سطر', 'X')) == 'أسطر X'


def test_replacement_does_not_match_inside_a_word_with_harakat():
    assert replaced('قالَ قال', ('قال', 'X')) == 'قالَ X'


def test_punctuation_phrase_matches_after_a_word():
    assert replaced('كلمة، كلمة', ('،', ' -')) == 'كلمة - كلمة'


def test_latin_phrase_matches_in_any_case():
    assert replaced('Hello hello', ('hello', 'مرحبا')) == 'مرحبا مرحبا'


def test_replacement_text_is_taken_literally():
    assert replaced('مسار', ('مسار', r'C:\new\1')) == r'C:\new\1'


def test_newline_at_the_end_survives():
    assert replaced('كلام سطر جديد', ('سطر جديد', '\n')) == 'كلام\n'


def test_spaces_around_a_new_line_are_dropped():
    assert (
        replaced('كلام سطر جديد ثم فقرة جديدة كلام', ('سطر جديد', '\n'), ('فقرة جديدة', '\n\n')) == 'كلام\nثم\n\nكلام'
    )


def test_replacements_apply_in_order():
    assert replaced('أ', ('أ', 'ب'), ('ب', 'ج')) == 'ج'
    assert replaced('أ', ('ب', 'ج'), ('أ', 'ب')) == 'ب'


def test_replacements_run_after_digits():
    settings = Config(arabic_digits=True, replacements=(('١', 'واحد'),))
    assert process('1', settings) == 'واحد'


def test_replacement_can_empty_the_text():
    assert replaced('ممم', ('ممم', '')) == ''


def test_punctuation_phrase_matches_right_before_a_letter():
    assert replaced('كلمة،كلمة', ('،', '-')) == 'كلمة-كلمة'


def test_phrase_is_matched_literally():
    assert replaced('a.b axb', ('a.b', 'X')) == 'X axb'


def test_deleting_a_word_leaves_single_spaces():
    assert replaced('ممم كلام ممم ثم', ('ممم', '')) == 'كلام ثم'


def test_dots_without_a_digit_before_are_kept():
    assert digits('انتظر...3') == 'انتظر...٣'


def test_dagger_alif_is_part_of_the_word():
    assert replaced('الرحمٰن الرحم', ('الرحم', 'X')) == 'الرحمٰن X'


def test_replacement_value_is_kept_exactly():
    assert replaced('بند أول', ('بند', '\n    - ')) == '\n    - أول'
    assert replaced('توقيع', ('توقيع', 'A  B')) == 'A  B'


@pytest.mark.parametrize(('text', 'expected'), [('ذهبت يعني.', 'ذهبت.'), ('ذهبت يعني، ثم', 'ذهبت، ثم')])
def test_deleting_a_word_before_punctuation_leaves_no_space(text, expected):
    assert replaced(text, ('يعني', '')) == expected


def test_punctuation_replacement_joins_the_word_before():
    assert replaced('كلمة فاصلة كلمة', ('فاصلة', '،')) == 'كلمة، كلمة'


def test_phrase_digits_match_once_the_text_has_arabic_digits():
    settings = Config(arabic_digits=True, replacements=(('الآية 5', '[آية]'),))
    assert process('اقرأ الآية 5 الآن', settings) == 'اقرأ [آية] الآن'


def test_new_line_alone_is_kept():
    assert replaced('سطر جديد', ('سطر جديد', '\n')) == '\n'
