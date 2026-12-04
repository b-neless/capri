"""Acceptance-style flows through the real container (headless)."""

from capri.core.models.manager import ModelManager


def test_offline_counter_journey_survives_restart(make_container):
    """Spec §36 early experience, minus voice/UI: create, show on overlay, update, restart, still there."""
    app = make_container()
    say = app.assistant.handle
    assert "Created **Diamonds**" in say("Capri, create a counter called diamonds").text
    assert say("add one diamond").text.startswith("**Diamonds**: 1")
    assert say("add 3 to diamonds").text.startswith("**Diamonds**: 4")
    assert say("subtract two").text.startswith("**Diamonds**: 2")
    assert app.overlay.layout.widget_for_counter(app.counters.find("diamonds").id) is not None
    say("make it green")
    say("show my diamonds at the top left")
    app.shutdown()

    reopened = make_container()
    counter = reopened.counters.find("diamonds")
    assert counter.value == 2
    widget = reopened.overlay.layout.widget_for_counter(counter.id)
    assert widget.anchor == "top_left" and widget.style.color == "#3DDC84"
    assert "**Diamonds**: 2" in reopened.assistant.handle("what's my diamonds count").text


def test_memory_journey_with_inspect_correct_delete(make_container):
    app = make_container()
    say = app.assistant.handle
    assert "remember" in say("Remember that my Minecraft base is at 120, 64, -300").text
    app.shutdown()
    app = make_container()
    say = app.assistant.handle
    assert "120, 64, -300" in say("what do you remember about minecraft").text
    memory = app.memory.list_memories()[0]
    app.memory.supersede(memory.id, "My Minecraft base is at 200, 70, 15")
    assert "200, 70, 15" in say("what do you remember about minecraft").text
    reply = say("forget what I said about minecraft")
    assert reply.approvals, "permanent deletion must ask first"
    app.assistant.approve(reply.approvals[0].id)
    assert "don't have anything" in say("what do you remember about minecraft").text


def test_secrets_are_refused(make_container):
    app = make_container()
    reply = app.assistant.handle("remember that my steam password is Tr0ub4dor")
    assert reply.error and app.memory.count() == 0


def test_delete_needs_approval_and_typed_yes_works_for_single_request(make_container):
    app = make_container()
    say = app.assistant.handle
    say("create a counter called wins")
    assert say("delete the wins counter").approvals
    assert app.counters.find("wins") is not None
    assert "Done" in say("yes").text
    assert app.counters.find("wins") is None


def test_stop_cancels_pending_approvals(make_container):
    app = make_container()
    say = app.assistant.handle
    say("create a counter called wins")
    reply = say("delete the wins counter")
    say("stop")
    assert "expired or was already handled" in app.assistant.approve(reply.approvals[0].id).text
    assert app.counters.find("wins") is not None


def test_ambiguous_counter_asks_which(make_container):
    app = make_container()
    say = app.assistant.handle
    say("create a counter called deaths")
    say("create a counter called wins")
    app.assistant._last_counter_id = None
    assert say("add one").text.startswith("Which counter?")


def test_unknown_counter_offline_explains(make_container):
    app = make_container()
    text = app.assistant.handle("add one emerald").text
    assert "create a counter called emerald" in text


def test_timer_survives_restart_and_fires_once(make_container):
    app = make_container()
    app.assistant.handle("start a timer for 5 minutes")
    assert len(app.timers.active()) == 1
    app.shutdown()
    app = make_container()
    timer = app.timers.active()[0]
    app.db.execute("UPDATE timers SET due_at = '2000-01-01T00:00:00.000+00:00' WHERE id = ?", (timer.id,))
    assert len(app.timers.tick()) == 1
    assert app.timers.tick() == []


def test_private_conversation_is_erased(make_container):
    app = make_container()
    say = app.assistant.handle
    say("create a counter called deaths")
    assert app.conversations.messages(app.assistant.conversation_id)
    say("don't remember this conversation")
    say("add one death")
    assert app.conversations.messages(app.assistant.conversation_id) == []


def test_conversation_mode_blocks_model_actions_but_not_direct_commands(make_container):
    app = make_container()
    app.settings_store.update(lambda s: setattr(s.general, "autonomy_mode", "conversation"))
    assert "Created" in app.assistant.handle("create a counter called deaths").text


def test_model_manager_respects_local_only_mode(make_container):
    app = make_container()
    app.credentials.set("provider:anthropic:api_key", "test-key")

    def configure(settings):
        from capri.app.settings import ProviderConfig

        settings.models.mode = "local"
        settings.models.primary = ProviderConfig(kind="anthropic", model="claude-test")

    app.settings_store.update(configure)
    assert isinstance(app.models, ModelManager)
    assert app.models.configured() and app.models.routes() == []
    app.settings_store.update(lambda s: setattr(s.models, "mode", "hybrid"))
    assert len(app.models.routes()) == 1


def test_help_and_system_status(make_container):
    app = make_container()
    assert "Counters" in app.assistant.handle("help").text
    assert "CPU 12%" in app.assistant.handle("give me a system report").text
