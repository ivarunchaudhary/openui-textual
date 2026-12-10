from openui_textual.lang.lexer import tokenize


def test_comments_only_apply_outside_strings() -> None:
    tokens = tokenize('root = TextContent("https://example.test/#a", "a\\n") # comment\r\n')
    assert [token.text for token in tokens if token.kind == "string"] == [
        "https://example.test/#a",
        "a\n",
    ]
    assert [token.kind for token in tokens][-2:] == ["newline", "eof"]


def test_minus_and_dangling_exponent() -> None:
    tokens = tokenize("a = [-2 1 -2 3e+]")
    assert [(token.kind, token.text) for token in tokens[3:9]] == [
        ("number", "-2"),
        ("number", "1"),
        ("-", "-"),
        ("number", "2"),
        ("number", "3e+"),
        ("]", "]"),
    ]


def test_partial_string_tracks_closing_quote() -> None:
    token = tokenize(r'"hello\n')[0]
    assert token.text == "hello\n"
    assert not token.closed
