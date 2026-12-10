"""Exercise asynchronous effect ordering independently of the Textual host."""

from openui_textual.lang import Fetch, Runtime, Wake
from openui_textual.lang.editing import merge_statements
from openui_textual.lang.parser import parse


def test_query_dependencies_wait_and_stale_results_are_discarded() -> None:
    source = """
$status = "open"
parent = Query("parent", {status: $status}, {})
child = Query("child", {id: parent.id}, {}, 2)
root = Stack([TextContent(child.message)])
"""
    runtime = Runtime()
    runtime.set_program(parse(source))
    assert runtime.set_state("$status", "open") == ()
    (first,) = runtime.stream_ended()
    assert isinstance(first, Fetch)
    assert first.tool == "parent"
    (second,) = runtime.set_state("$status", "closed")
    assert isinstance(second, Fetch)
    assert second.args == {"status": "closed"}
    assert runtime.complete(first.id, {"id": "stale"}) == ()
    (child,) = runtime.complete(second.id, {"id": "current"})
    assert isinstance(child, Fetch)
    assert child.args == {"id": "current"}
    (timer,) = runtime.complete(child.id, {"message": "Done"})
    assert isinstance(timer, Wake)
    assert timer.after_seconds == 2
    (refresh,) = runtime.wake(timer)
    assert isinstance(refresh, Fetch)
    assert refresh.tool == "child"
    assert runtime.wake(timer) == ()


def test_query_cycles_report_members_without_running_dependents() -> None:
    runtime = Runtime()
    runtime.set_program(
        parse(
            'a = Query("first", {value: b}, {})\n'
            'b = Query("second", {value: a}, {})\n'
            'c = Query("downstream", {value: b}, {})\n'
            "root = Stack([])"
        )
    )
    assert runtime.stream_ended() == ()
    assert {(error.statement_id, error.code) for error in runtime.tree()[1]} == {
        ("a", "query-cycle"),
        ("b", "query-cycle"),
    }


def test_patch_retains_state_after_removing_declaration() -> None:
    source = '$text = "original"\nroot = Stack([TextContent($text)])'
    runtime = Runtime()
    runtime.set_program(parse(source))
    runtime.stream_ended()
    runtime.set_state("$text", "edited")
    runtime.set_program(merge_statements(source, "$text = null"))
    runtime.stream_ended()
    assert runtime.evaluate().state == {"$text": "edited"}


def test_each_action_captures_own_row() -> None:
    source = """
rows = [{id: "a", title: "One"}, {id: "b", title: "Two"}]
root = Stack(@Each(rows, "row", Button(row.title, @ToAssistant(row.title, row.id))))
"""
    runtime = Runtime()
    runtime.set_program(parse(source))
    runtime.stream_ended()
    assert not runtime.evaluate().unresolved
    root, issues = runtime.tree()
    assert root is not None and not issues
    assert len(root.children) == 2
    _, node = root.children[1]
    (event,) = runtime.click(node.key)
    from openui_textual.lang import Event

    assert isinstance(event, Event)
    assert event.params == {"context": "b"}
    assert event.message == "Two"
