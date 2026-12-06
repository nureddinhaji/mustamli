import re

ARABIC_DIGITS = str.maketrans('0123456789', '٠١٢٣٤٥٦٧٨٩')
ARABIC_SEPARATORS = {'.': '٫', ',': '٬'}


def to_arabic_digits(token):
    # Tokens with Latin letters (mp3, x86, COVID-19, links) would be corrupted.
    if re.search('[A-Za-z]', token):
        return token
    token = re.sub(r'(?<=\d)[.,](?=\d)', lambda match: ARABIC_SEPARATORS[match[0]], token)
    return token.translate(ARABIC_DIGITS)


def process(text, settings):
    if settings.arabic_digits:
        text = re.sub(r'\S+', lambda match: to_arabic_digits(match[0]), text)
    return text
