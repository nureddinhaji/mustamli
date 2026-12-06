import ast

import pytest

from mustamli.gvariant import list_literal, literal, parse


def test_parse_gsettings_values():
    assert parse('@as []') == []
    assert parse("['custom0']") == ['custom0']
    assert parse("'إملاء'") == 'إملاء'
    assert parse('"it\'s"') == "it's"


@pytest.mark.parametrize('text', ["it's", 'back\\slash', 'مُستملي', "/a b/py -m 'x'", '🎙️ "x" %s'])
def test_literal_round_trips(text):
    assert ast.literal_eval(literal(text)) == text
    assert ast.literal_eval(list_literal([text, 'b'])) == [text, 'b']
