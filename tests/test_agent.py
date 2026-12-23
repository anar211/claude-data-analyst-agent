from data_agent.agent import DataAnalystAgent
from data_agent.config import Settings
from data_agent.tools import TOOLS

from .conftest import FakeClient, response, text_block, tool_block


def make_settings(demo_db, tmp_path):
    return Settings(model="claude-opus-5-6", db_path=demo_db, output_dir=tmp_path, max_steps=6)


def test_full_tool_loop(demo_db, tmp_path):
    client = FakeClient([
        response([tool_block("t1", "list_tables", {})], "tool_use"),
        response([text_block("Checking revenue."),
                  tool_block("t2", "run_sql", {"sql": "SELECT COUNT(*) AS n FROM orders",
                                               "purpose": "count orders"}),
                  tool_block("t3", "make_chart", {
                      "sql": "SELECT channel, COUNT(*) FROM orders GROUP BY channel",
                      "kind": "bar", "title": "Orders by channel"})], "tool_use"),
        response([text_block("There are 400 orders.")], "end_turn"),
    ])
    agent = DataAnalystAgent(client=client, settings=make_settings(demo_db, tmp_path))
    result = agent.ask("How many orders?")

    assert result.answer == "There are 400 orders."
    assert [s.tool for s in result.steps] == ["list_tables", "run_sql", "make_chart"]
    assert not any(s.is_error for s in result.steps)
    assert "400" in result.steps[1].output
    assert len(result.charts) == 1 and result.charts[0].exists()
    # both tool results from one turn go back in a single user message
    last_user = client.requests[2]["messages"][-1]
    assert last_user["role"] == "user" and len(last_user["content"]) == 2
    assert client.requests[0]["tools"] is TOOLS
    assert client.requests[0]["fallbacks"] == "default"


def test_unsafe_sql_is_returned_as_tool_error(demo_db, tmp_path):
    client = FakeClient([
        response([tool_block("t1", "run_sql", {"sql": "DELETE FROM orders", "purpose": "x"})],
                 "tool_use"),
        response([text_block("I can only read data.")], "end_turn"),
    ])
    result = DataAnalystAgent(client=client, settings=make_settings(demo_db, tmp_path)).ask("wipe")
    assert result.steps[0].is_error
    sent = client.requests[1]["messages"][-1]["content"][0]
    assert sent["is_error"] is True and "rejected" in sent["content"]


def test_refusal_is_reported(demo_db, tmp_path):
    client = FakeClient([response([], "refusal")])
    result = DataAnalystAgent(client=client, settings=make_settings(demo_db, tmp_path)).ask("?")
    assert result.stop_reason == "refusal" and "declined" in result.answer


def test_step_limit(demo_db, tmp_path):
    loop = response([tool_block("t", "list_tables", {})], "tool_use")
    client = FakeClient([loop] * 6)
    result = DataAnalystAgent(client=client, settings=make_settings(demo_db, tmp_path)).ask("?")
    assert "Stopped after 6 steps" in result.answer


def test_tool_schemas_are_strict():
    for tool in TOOLS:
        assert tool["strict"] is True
        assert tool["input_schema"]["additionalProperties"] is False
