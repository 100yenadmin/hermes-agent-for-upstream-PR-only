"""Regression for #156465: a keyed injection through the standalone TUI/desktop host."""
import json
import threading
from unittest.mock import Mock

import pytest

from gateway.response_filters import silence_allowed
from hermes_cli import plugins
from persistence.conversation.messages import ConversationRequest, TranscriptView
from tests.fakes.fake_llm_provider import FakeLLMServer, Text, write_hermes_home
from tests.fixtures.storage_read import conversation
from tests.waiting import wait_until
from tui_gateway import server

PLUGIN = "silence-fixture"
SILENT = "[SILENT]"
PROSE = "A streamed reply."
WAKE = "Check the fixture."


@pytest.mark.parametrize("case", ["A-marker-red", "B-transform-red", "C-normal-control"])
def test_keyed_plugin_prompt_silence(case, tmp_path, monkeypatch, record_property):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-fake-e2e")
    monkeypatch.setattr(server, "_sessions", {})
    monkeypatch.setattr(server, "_db", None)
    plugins._reset_plugin_managers_for_tests()
    frames = []
    completed = threading.Event()

    def write(frame):
        if frame.get("method") == "event":
            event = frame["params"]
            frames.append(event)
            if event["type"] == "message.complete":
                completed.set()
        return True

    monkeypatch.setattr(server, "write_json", write)
    answer = SILENT if case.startswith("A-") else PROSE
    with FakeLLMServer([Text(answer, chunk_chars=4)]) as model:
        write_hermes_home(tmp_path, model.base_url, extra_config=(
            "platform_toolsets: {tui: [todo]}\n"
            'tools: {tool_search: {enabled: "off"}}\n'
            "skills: {creation_nudge_interval: 0}\n"
            "memory: {nudge_interval: 0}\n"
            f"plugins: {{entries: {{{PLUGIN}: {{allow_gateway_injection: true}}}}}}\n"
        ))
        server.install_tui_message_injector()
        manager = plugins.get_plugin_manager()
        plugins.discover_plugins()
        fallback = Mock(return_value=True)
        manager.set_gateway_message_injector(object(), fallback)
        ctx = plugins.PluginContext(plugins.PluginManifest(name=PLUGIN, key=PLUGIN, source="user"), manager)
        if case.startswith("B-"):
            ctx.register_hook("transform_llm_output", lambda **_: SILENT)
        create = server.handle_request({"id": "create", "method": "session.create",
                                        "params": {"source": "tui", "cwd": str(tmp_path), "title": "Fixture"}})
        assert "result" in create, create
        sid = create["result"]["session_id"]
        session = server._sessions[sid]
        try:
            assert session["agent_ready"].wait(15)
            assert session["agent"] is not None, session["agent_error"]
            assert ctx.inject_message(WAKE, session_key=session["session_key"]) is True
            assert completed.wait(15), frames
            assert wait_until(lambda: not session.get("running"), timeout=10)
            fallback.assert_not_called()
            complete, = [f["payload"] for f in frames if f["type"] == "message.complete"]
            assert complete["status"] == "complete", complete
            db = server._get_db()
            rows = conversation(db, session["session_key"], ConversationRequest(view=TranscriptView.ALL))
            user = next(r for r in rows if r["role"] == "user" and r["content"] == WAKE)
            final = next(r for r in reversed(rows) if r["role"] == "assistant")
            deltas = [f["payload"].get("text") for f in frames if f["type"] == "message.delta"]
            receipt = {
                "deltas": deltas, "complete_text": complete.get("text"),
                "response_transformed": complete.get("response_transformed", "<absent>"),
                "final": [final["content"], final.get("display_kind")],
                "user": [user["content"], user.get("display_kind")],
                "silence_allowed": silence_allowed(user.get("display_kind"), None),
                "title": session["agent"]._session_title_hint, "status": complete.get("status"),
            }
            record_property("phase0", json.dumps(receipt))
            if case.startswith(("A-", "B-")):
                assert (not any(deltas) and not complete.get("text") and final.get("display_kind") == "hidden"), receipt
            else:
                assert "".join(t for t in deltas if t) == complete["text"] == final["content"] == PROSE, receipt
        finally:
            server.handle_request({"id": "close", "method": "session.close", "params": {"session_id": sid}})
            if server._db is not None:
                server._db.close()
            server.clear_tui_message_injector()
            plugins._reset_plugin_managers_for_tests()
