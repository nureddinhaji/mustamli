import re

ARABIC_DIGITS = str.maketrans('0123456789', '٠١٢٣٤٥٦٧٨٩')
ARABIC_SEPARATORS = {'.': '٫', ',': '٬'}
# Harakat (U+064B–U+065F, U+0670) are combining marks, which \w does not match.
WORD = r'[\w\u064b-\u065f\u0670]'
CLOSING_PUNCTUATION = '.,،؛:؟?!)»'


def to_arabic_digits(token):
    # Tokens with Latin letters (mp3, x86, COVID-19, links) would be corrupted.
    if re.search('[A-Za-z]', token):
        return token
    token = re.sub(r'(?<=\d)[.,](?=\d)', lambda match: ARABIC_SEPARATORS[match[0]], token)
    return token.translate(ARABIC_DIGITS)


def with_arabic_digits(text):
    return re.sub(r'\S+', lambda match: to_arabic_digits(match[0]), text)


def phrase_pattern(phrase):
    # Only a phrase edge that is a word character needs a boundary; '،' must still match after a word.
    start = f'(?<!{WORD})' if re.match(WORD, phrase) else ''
    end = f'(?!{WORD})' if re.search(rf'{WORD}\Z', phrase) else ''
    return re.compile(f'(?P<before> *){start}{re.escape(phrase)}{end}(?P<after> *)', re.IGNORECASE)


def replace_with(replacement):
    # Only the spaces next to the phrase are adjusted, so the replacement itself is kept exactly as written.
    def replace(match):
        before, after = match['before'], match['after']
        if not replacement:
            return ' ' if before and after else ''
        if replacement[0].isspace() or replacement[0] in CLOSING_PUNCTUATION:
            before = ''
        if replacement[-1].isspace():
            after = ''
        return before + replacement + after

    return replace


def process(text, settings):
    if settings.arabic_digits:
        text = with_arabic_digits(text)
    for phrase, replacement in settings.replacements:
        # Phrases are written as the model writes them, so their digits must be converted along with the text.
        if settings.arabic_digits:
            phrase = with_arabic_digits(phrase)
        text = phrase_pattern(phrase).sub(replace_with(replacement), text)
    return text
