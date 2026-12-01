import pytest

from techo_bot.observability.context import new_context

VALID = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"


def test_a_valid_trace_is_kept_and_children_get_a_new_span():
    context = new_context("abc.DEF_1-2", VALID, ["a=1", " b=2 "])

    assert (context.request_id, context.traceparent) == ("abc.DEF_1-2", VALID)
    assert context.tracestate == "a=1,b=2"
    child = context.child_traceparent()
    assert child[:36] == VALID[:36] and child[36:52] != VALID[36:52]


@pytest.mark.parametrize(
    "traceparent",
    [
        None,
        "basura",
        VALID.upper(),
        "ff" + VALID[2:],
        VALID + "-extra",
        "00-" + "0" * 32 + "-00f067aa0ba902b7-01",
        "00-4bf92f3577b34da6a3ce929d0e0e4736-" + "0" * 16 + "-01",
    ],
)
def test_an_invalid_trace_is_replaced_and_drops_its_state(traceparent):
    context = new_context(None, traceparent, ["a=1"])

    assert len(context.trace_id) == 32 and context.trace_id != VALID[3:35]
    assert context.tracestate is None


@pytest.mark.parametrize("state", [["mal"], ["a=1,a=2"], ["a=" + "x" * 200, "b=" + "y" * 220, "c=" + "z" * 100]])
def test_an_invalid_or_oversized_state_is_discarded(state):
    assert new_context(None, VALID, state).tracestate is None


@pytest.mark.parametrize("request_id", ["", "con espacio", "x" * 129, "á"])
def test_an_invalid_request_id_is_replaced(request_id):
    assert new_context(request_id).request_id != request_id
