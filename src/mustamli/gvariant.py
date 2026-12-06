import ast


def parse(value):
    return ast.literal_eval(value.removeprefix('@as '))


def literal(text):
    return "'" + text.replace('\\', '\\\\').replace("'", "\\'") + "'"


def list_literal(items):
    return '[' + ', '.join(map(literal, items)) + ']'
