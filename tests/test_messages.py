import json

from openui_textual.lang import Stream
from openui_textual.lang.messages import read_message, write_message
from openui_textual.lang.parser import parse


def test_message_writer_round_trips_content_context_and_library() -> None:
    program = 'root = TextContent("Order")'
    stored = write_message(
        program, library="support@1.2.0", context={"note": "rush order"}, ended=True
    )
    assert stored.startswith("]]>openui:content?library=support%401.2.0\n")
    message = read_message(stored.replace("\n", "\r\n"))
    assert message.content == program
    assert message.attributes == {"library": "support@1.2.0"}
    assert message.context is not None
    assert json.loads(message.context) == {"note": "rush order"}
    assert message.ended
    assert read_message(write_message(program, context=None)).context == "null"


def test_last_content_wins_during_streaming_and_hides_other_sections() -> None:
    source = (
        "]]>openui:content\n"
        'old = TextContent("Failed attempt")\n'
        "]]>openui:end\n"
        "root = Stack([])]]>openui:content?libraryVersion=1.2\n"
        "root = Stack([headline])\n"
        'headline = TextContent("Current")\n'
        "]]>openui:context\n"
        'headline = TextContent("Context must not render")\n'
        "]]>openui:extra\n"
        'headline = TextContent("Unknown content must not render")'
    )
    current = read_message(source)
    assert current.attributes == {"libraryVersion": "1.2"}
    assert not current.ended
    assert current.context == 'headline = TextContent("Context must not render")'
    expected = parse('root = Stack([headline])\nheadline = TextContent("Current")')
    stream = Stream()
    for char in source:
        stream.push(char)
    assert stream.push("", is_last=True) == parse(source) == expected


def test_partial_marker_and_unmarked_content() -> None:
    assert read_message("ordinary\n]]>op", partial=True).content == "ordinary"
    assert read_message("ordinary]]>openui:conte", partial=True).content == "ordinary"
    assert read_message("ordinary]]>openui:context").content == "ordinary]]>openui:context"
    message = read_message("ordinary\n]]>openui:end\nmore")
    assert message.content == "ordinary\nmore"
    assert message.ended
