import pytest

from capri.core.intents import commands as c
from capri.core.intents import parse
from capri.core.intents.numbers import parse_number


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("one", 1), ("a", 1), ("twenty five", 25), ("twenty-five", 25), ("a couple", 2), ("3.5", 3.5),
        ("a hundred", 100), ("two hundred", 200), ("seventeen", 17), ("bananas", None),
    ],
)
def test_numbers(text, expected):
    assert parse_number(text) == expected


CASES = [
    ("Capri, create a counter called diamonds", c.CreateCounter("diamonds")),
    ("Hey Capri make a counter named Deaths", c.CreateCounter("Deaths")),
    ("Count how many times I die", c.CreateCounter("deaths")),
    ("Track how many enemies I've defeated", c.CreateCounter("enemies defeated")),
    ("Keep track of my attempts at this boss", c.CreateCounter("attempts")),
    ("track my wins", c.CreateCounter("wins")),
    ("Add one diamond", c.AdjustCounter("diamond", 1)),
    ("add 3 to diamonds", c.AdjustCounter("diamonds", 3)),
    ("Capri, add one to my counter.", c.AdjustCounter(None, 1)),
    ("add one to my death counter", c.AdjustCounter("death", 1)),
    ("Subtract two.", c.AdjustCounter(None, -2)),
    ("subtract 2 from diamonds", c.AdjustCounter("diamonds", -2)),
    ("+1 deaths", c.AdjustCounter("deaths", 1)),
    ("deaths plus one", c.AdjustCounter("deaths", 1)),
    ("another death", c.AdjustCounter("death", 1)),
    ("increase diamonds by 3", c.AdjustCounter("diamonds", 3)),
    ("I died again", c.AdjustCounter("deaths", 1, implicit=True)),
    ("set diamonds to 40", c.SetCounter("diamonds", 40)),
    ("Reset my death counter.", c.ResetCounter("death")),
    ("What's my death count?", c.QueryCounter("death")),
    ("how many diamonds do I have", c.QueryCounter("diamonds")),
    ("Show me that counter again.", c.QueryCounter(None)),
    ("Show me the total and the hourly rate.", c.QueryCounter(None, detailed=True)),
    ("Stop counting but keep the results.", c.PauseCounter(None, True)),
    ("resume counting deaths", c.PauseCounter("deaths", False)),
    ("Start another session.", c.NewSession(None)),
    ("undo that", c.UndoCounter(None)),
    ("delete the diamonds counter", c.DeleteCounter("diamonds")),
    ("list my counters", c.ListCounters()),
    ("Remember that I prefer short answers when gaming.", c.Remember("I prefer short answers when gaming")),
    ("What do you remember about my project?", c.Recall("my project")),
    ("Forget what I said about Minecraft.", c.Forget("Minecraft")),
    ("Don't remember this conversation.", c.PrivateConversation()),
    ("Capri, start a timer for twenty minutes.", c.StartTimer(1200, "")),
    ("Start a 25-minute focus session.", c.StartTimer(1500, "Focus Session")),
    ("how long is left on my timer", c.TimerStatus()),
    ("cancel the timer", c.CancelTimer()),
    ("Show my kills at the top right.", c.OverlayShowCounter("kills", True, "top_right")),
    ("show my deaths on the overlay", c.OverlayShowCounter("deaths", True, None)),
    ("Make it smaller.", c.OverlayStyle(None, scale=0.8)),
    ("Make the counter green.", c.OverlayStyle(None, color="green")),
    ("Actually, make it blue instead.", c.OverlayStyle(None, color="blue")),
    ("Move that to my second monitor.", c.OverlayStyle(None, monitor=1)),
    ("Only show the number.", c.OverlayStyle(None, show_label=False)),
    ("Hide everything except the timer.", c.OverlayFocus("timer")),
    ("hide the overlay", c.OverlayVisibility(False)),
    ("Capri, stop talking.", c.Stop()),
    ("Capri, stop everything you're doing.", c.Stop()),
    ("Wait, cancel that.", c.Stop()),
    ("what time is it", c.TimeNow()),
    ("What's using all my RAM?", c.SystemStatus()),
    ("help", c.Help()),
]


@pytest.mark.parametrize(("text", "expected"), CASES)
def test_parse(text, expected):
    assert parse(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Capri, open Spotify.",
        "What's that thing on my screen?",
        "Do what you did yesterday.",
        "Find a better way to do this.",
        "add a reminder for tomorrow afternoon",
        "Explain this setting",
        "why is my game lagging",
    ],
)
def test_reasoning_requests_fall_through(text):
    assert parse(text) is None


def test_contextual_remember_asks_for_detail():
    assert isinstance(parse("Remember this for later."), c.Clarify)
    assert isinstance(parse("Remember how you fixed this."), c.Clarify)


def test_visual_counting_is_reported_as_not_yet():
    assert isinstance(parse("Start counting every time this message appears"), c.NotYetSupported)


def test_approval_words_only_when_pending():
    assert parse("yes", pending_approval=True) == c.ApprovalAnswer(True)
    assert parse("no", pending_approval=True) == c.ApprovalAnswer(False)
    assert parse("yes") is None
