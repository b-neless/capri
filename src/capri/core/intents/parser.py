"""Deterministic fast-path command parser.

Handles the high-frequency, latency-sensitive requests (counters, overlay,
timers, memory) without calling a language model, so they work instantly,
offline and with zero cost. Anything it does not confidently recognise returns
``None`` and is handed to the reasoning engine (or to offline help).
"""

from __future__ import annotations

import re
from collections.abc import Callable

from capri.core.intents import commands as c
from capri.core.intents.numbers import NUMBER_PATTERN, parse_number

NUM = NUMBER_PATTERN
_ANCHOR = (
    r"top[\s-]?left|top[\s-]?right|bottom[\s-]?left|bottom[\s-]?right|top[\s-]?(?:centre|center|middle)|"
    r"bottom[\s-]?(?:centre|center|middle)|top|bottom|left|right"
)
_COLORS = (
    r"cyan|blue|green|lime|teal|red|orange|yellow|gold|purple|violet|magenta|pink|white|grey|gray|black"
)
_UNIT_SECONDS = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600}
_VERB_TO_NAME = {
    "die": "deaths", "died": "deaths", "win": "wins", "won": "wins", "lose": "losses", "lost": "losses",
    "kill": "kills", "killed": "kills", "crash": "crashes", "crashed": "crashes", "fail": "fails",
    "failed": "fails", "respawn": "respawns", "respawned": "respawns", "wipe": "wipes", "wiped": "wipes",
    "fall": "falls", "fell": "falls", "score": "goals", "scored": "goals",
}
_VISUAL_HINTS = re.compile(
    r"\b(?:every time|each time|whenever|appears?|shows? up|pops? up|on (?:my |the )?screen|this (?:icon|message|"
    r"notification|popup|image)|when (?:it|this|that) (?:changes|appears))\b",
    re.IGNORECASE,
)
_CONTEXTUAL = re.compile(r"^(?:this|that|these|those|it|them|here)(?:\s+(?:for later|please|one))?$", re.I)

_LEADING = re.compile(
    r"^(?:(?:hey|ok|okay|hi|yo)\s+)?capri\b[\s,!:.]*|^(?:please|can you|could you|would you|will you|"
    r"actually|ok|okay|alright|right|so|and|also|now|then|wait|hey)[\s,]+",
    re.IGNORECASE,
)
_TRAILING = re.compile(r"[\s,]+(?:please|thanks|thank you|for me|instead|now|again please)$", re.IGNORECASE)


def normalise(text: str) -> str:
    text = text.strip().strip("\"'“”")
    previous = None
    while previous != text:
        previous = text
        text = _LEADING.sub("", text).strip()
        text = text.rstrip(" .!?")
        text = _TRAILING.sub("", text).strip()
    return re.sub(r"\s+", " ", text)


def _name(raw: str | None) -> str | None:
    if raw is None:
        return None
    name = re.sub(r"^(?:my|the|our|that|this)\s+", "", raw.strip(" .,!?'\""), flags=re.I)
    name = re.sub(r"\s+(?:counter|counters|count|tracker|total)$", "", name, flags=re.I).strip()
    if not name or name.lower() in {"counter", "it", "that", "this", "one", "count", "tracker"}:
        return None
    return name


def _num(raw: str | None, default: float | None = None) -> float | None:
    value = parse_number(raw)
    return default if value is None else value


def _anchor(raw: str | None) -> str | None:
    if not raw:
        return None
    raw = re.sub(r"[\s-]+", " ", raw.lower()).replace("middle", "center").replace("centre", "center")
    return {
        "top": "top_center", "bottom": "bottom_center", "left": "center_left", "right": "center_right",
    }.get(raw, raw.replace(" ", "_"))


Handler = Callable[[re.Match[str], str], c.Command | None]
_RULES: list[tuple[re.Pattern[str], Handler]] = []


def rule(pattern: str) -> Callable[[Handler], Handler]:
    compiled = re.compile(rf"^(?:{pattern})$", re.IGNORECASE)

    def register(handler: Handler) -> Handler:
        _RULES.append((compiled, handler))
        return handler

    return register


# --- general ------------------------------------------------------------------------
@rule(r"stop|cancel|abort|stop (?:it|that|everything(?: you'?re doing)?|talking|all tasks)|never ?mind|"
      r"forget it|cancel (?:that|it|everything)|hold on|shut up|be quiet")
def _stop(_m: re.Match[str], _t: str) -> c.Command:
    return c.Stop()


@rule(r"help|what can you do|what can i (?:say|ask)|commands|what do you do")
def _help(_m: re.Match[str], _t: str) -> c.Command:
    return c.Help()


@rule(r"what(?:'s| is) the time|what time is it|what(?:'s| is) the date|what(?:'s| is) today'?s date|"
      r"what day is it")
def _time(_m: re.Match[str], _t: str) -> c.Command:
    return c.TimeNow()


@rule(r"(?:give me )?(?:a )?(?:system|pc|computer) (?:status|report|stats)|how(?:'s| is) my (?:pc|computer) doing|"
      r"what(?:'s| is) using (?:all )?my (?:ram|memory|cpu)|how much (?:ram|memory|storage|disk space) "
      r"(?:do i have|is left|have i got)(?: left)?")
def _system(_m: re.Match[str], _t: str) -> c.Command:
    return c.SystemStatus()


# --- sessions & timers (before generic "start …" / "another …" rules) ---------------------
@rule(r"(?:start|begin) (?:a new|another|new|a fresh|fresh) session(?: for (?P<name>.+))?|new session"
      r"(?: for (?P<name2>.+))?")
def _new_session(m: re.Match[str], _t: str) -> c.Command:
    return c.NewSession(_name(m.group("name") or m.group("name2")))


@rule(rf"(?:start|set|begin|make)(?: me)? (?:a |an )?(?P<n>{NUM})[\s-](?P<u>second|sec|minute|min|hour|hr)s?"
      rf" (?P<kind>timer|countdown|focus session|focus timer|break|pomodoro)(?: (?:called|named|for) (?P<label>.+))?")
def _timer_prefixed(m: re.Match[str], _t: str) -> c.Command | None:
    amount = _num(m.group("n"))
    if amount is None:
        return None
    kind = m.group("kind").lower()
    label = m.group("label") or ("" if kind in ("timer", "countdown") else kind.replace(" timer", " session").title())
    return c.StartTimer(amount * _UNIT_SECONDS[m.group("u").lower()], label.strip())


@rule(rf"(?:start|set|begin|make)(?: me)? (?:a |an )?(?:timer|countdown|reminder timer)(?: for| of)? "
      rf"(?P<n>{NUM}) (?P<u>second|sec|minute|min|hour|hr)s?(?: (?:called|named|for|to) (?P<label>.+))?|"
      rf"timer (?:for )?(?P<n2>{NUM}) (?P<u2>second|sec|minute|min|hour|hr)s?")
def _timer(m: re.Match[str], _t: str) -> c.Command | None:
    amount = _num(m.group("n") or m.group("n2"))
    unit = (m.group("u") or m.group("u2") or "").lower()
    if amount is None or unit not in _UNIT_SECONDS:
        return None
    return c.StartTimer(amount * _UNIT_SECONDS[unit], (m.group("label") or "").strip())


@rule(r"how (?:long|much time) (?:is )?(?:left|remaining)(?: on (?:my |the )?timer)?|timer status|"
      r"(?:show|list) (?:my |the )?timers")
def _timer_status(_m: re.Match[str], _t: str) -> c.Command:
    return c.TimerStatus()


@rule(r"(?:cancel|stop|end|kill) (?:the |my |all )?(?:timers?|countdowns?|focus session)")
def _timer_cancel(_m: re.Match[str], _t: str) -> c.Command:
    return c.CancelTimer()


# --- overlay ------------------------------------------------------------------------
@rule(r"(?:show|open|display|bring up|turn on|enable) (?:the |my )?(?:overlay|hud)")
def _overlay_show(_m: re.Match[str], _t: str) -> c.Command:
    return c.OverlayVisibility(True)


@rule(r"(?:hide|close|turn off|disable|remove) (?:the |my )?(?:overlay|hud)")
def _overlay_hide(_m: re.Match[str], _t: str) -> c.Command:
    return c.OverlayVisibility(False)


@rule(r"toggle (?:the |my )?(?:overlay|hud)")
def _overlay_toggle(_m: re.Match[str], _t: str) -> c.Command:
    return c.OverlayVisibility(None)


@rule(rf"(?:show|put|display|place|pin) (?P<name>.+?) (?:on|onto) (?:the |my )?(?:overlay|screen|hud)"
      rf"(?: (?:at|in|on) (?:the )?(?P<anchor>{_ANCHOR}))?")
def _overlay_show_counter(m: re.Match[str], _t: str) -> c.Command:
    return c.OverlayShowCounter(_name(m.group("name")), True, _anchor(m.group("anchor")))


@rule(rf"(?:show|put|display|place|pin) (?P<name>.+?) (?:at|in|on) (?:the )?(?P<anchor>{_ANCHOR})"
      rf"(?: (?:of|corner of) (?:the |my )?screen| corner)?")
def _overlay_show_at(m: re.Match[str], _t: str) -> c.Command:
    return c.OverlayShowCounter(_name(m.group("name")), True, _anchor(m.group("anchor")))


@rule(r"(?:hide|remove|take) (?P<name>.+?) (?:from|off) (?:the |my )?(?:overlay|screen|hud)")
def _overlay_hide_counter(m: re.Match[str], _t: str) -> c.Command:
    return c.OverlayShowCounter(_name(m.group("name")), False)


@rule(r"(?:hide|remove) everything (?:except|but) (?P<name>.+)|only show (?:my |the )?(?P<name2>.+?)"
      r"(?: on (?:the )?(?:overlay|screen))?")
def _overlay_focus(m: re.Match[str], _t: str) -> c.Command | None:
    raw = m.group("name") or m.group("name2") or ""
    if re.fullmatch(r"(?:the )?(?:number|numbers|value|values)", raw.strip(), re.I):
        return c.OverlayStyle(None, show_label=False)
    return c.OverlayFocus(_name(raw))


@rule(rf"(?:move|put|place) (?P<name>.+?) to (?:the |my )?(?P<anchor>{_ANCHOR})(?: (?:corner|side))?"
      rf"(?: of (?:the |my )?screen)?")
def _overlay_move(m: re.Match[str], _t: str) -> c.Command:
    return c.OverlayStyle(_name(m.group("name")), anchor=_anchor(m.group("anchor")))


@rule(r"(?:move|put|send) (?P<name>.+?) to (?:my |the )?(?P<which>second|2nd|other|primary|main|first|1st|third|3rd)"
      r" (?:monitor|screen|display)")
def _overlay_monitor(m: re.Match[str], _t: str) -> c.Command:
    which = m.group("which").lower()
    index = {"second": 1, "2nd": 1, "other": 1, "third": 2, "3rd": 2}.get(which, 0)
    return c.OverlayStyle(_name(m.group("name")), monitor=index)


@rule(r"make (?P<name>.+?) (?P<adj>(?:a (?:bit|little|lot) )?(?:smaller|bigger|larger|tiny|huge))")
def _overlay_size(m: re.Match[str], _t: str) -> c.Command:
    adj = m.group("adj").lower()
    scale = 0.8 if ("smaller" in adj or "tiny" in adj) else 1.25
    if "lot" in adj or adj in ("tiny", "huge"):
        scale = 0.6 if scale < 1 else 1.6
    elif "bit" in adj or "little" in adj:
        scale = 0.9 if scale < 1 else 1.1
    return c.OverlayStyle(_name(m.group("name")), scale=scale)


@rule(rf"(?:make|turn|colou?r) (?P<name>.+?) (?P<color>{_COLORS})")
def _overlay_color(m: re.Match[str], _t: str) -> c.Command:
    return c.OverlayStyle(_name(m.group("name")), color=m.group("color").lower())


@rule(r"(?:only show|just show|show only) the (?:number|numbers|value)|hide (?:the )?(?:labels?|names?)")
def _overlay_number_only(_m: re.Match[str], _t: str) -> c.Command:
    return c.OverlayStyle(None, show_label=False)


# --- memory -------------------------------------------------------------------------
@rule(r"(?:don'?t|do not) (?:remember|save|store|keep) (?:this|our|the) conversation|"
      r"(?:go )?(?:private|incognito) mode|(?:this|our) conversation is private")
def _private(_m: re.Match[str], _t: str) -> c.Command:
    return c.PrivateConversation()


@rule(r"(?:what do you|do you) (?:remember|know) about (?P<q>.+)|"
      r"(?:what|anything) (?:have i|did i) (?:told|tell|said|say) (?:you )?about (?P<q2>.+)")
def _recall(m: re.Match[str], _t: str) -> c.Command:
    return c.Recall((m.group("q") or m.group("q2")).strip())


@rule(r"what do you (?:remember|know)(?: about me)?|(?:show|list) (?:my |your )?memories")
def _recall_all(_m: re.Match[str], _t: str) -> c.Command:
    return c.Recall(None)


@rule(r"forget (?:what i (?:said|told you) )?about (?P<q>.+)|forget (?:that )?(?P<q2>(?:i|my) .+)|"
      r"delete (?:the |my )?memor(?:y|ies) (?:about|of) (?P<q3>.+)")
def _forget(m: re.Match[str], _t: str) -> c.Command:
    return c.Forget((m.group("q") or m.group("q2") or m.group("q3")).strip())


@rule(r"remember (?:that |this: |this - )?(?P<content>.+)|note (?:that|this down:?) (?P<content2>.+)|"
      r"make a note (?:that )?(?P<content3>.+)")
def _remember(m: re.Match[str], original: str) -> c.Command | None:
    content = m.group("content") or m.group("content2") or m.group("content3") or ""
    content = content.strip()
    if _CONTEXTUAL.match(content) or re.match(r"^(?:how you|what you|where (?:i|you)|these|this \w+$)", content, re.I):
        return c.Clarify(
            "What should I remember? Tell me the detail, for example "
            "“remember that my base is at 120, 64, -300”. Remembering what's on screen arrives with the Vision update."
        )
    # Recover original capitalisation from the user's text.
    index = original.lower().rfind(content.lower())
    if index >= 0:
        content = original[index:index + len(content)]
    return c.Remember(content)


# --- counters -----------------------------------------------------------------------
@rule(r"(?:create|make|add|set up|setup|start|begin|new)(?: me)? (?:a |an |another )?(?:new )?(?:counter|tracker)"
      r"(?: (?:called|named|for))?(?: (?P<name>.+))?|(?:new )?(?:counter|tracker) (?:called|named|for) (?P<name2>.+)")
def _create(m: re.Match[str], _t: str) -> c.Command:
    raw = m.group("name") or m.group("name2")
    name = _name(raw)
    if name is None:
        return c.Clarify("What should the counter be called? For example “create a counter called deaths”.")
    return c.CreateCounter(name)


@rule(r"(?:count|track|keep (?:a )?(?:count|track) of) how many (?P<rest>.+)")
def _count_how_many(m: re.Match[str], text: str) -> c.Command | None:
    if _VISUAL_HINTS.search(text):
        return _visual_not_yet()
    rest = m.group("rest").strip()
    verb = re.match(r"^(?:times? )?(?:i(?:'ve| have)? |we(?:'ve| have)? )(?P<verb>\w+)", rest, re.I)
    if verb:
        word = verb.group("verb").lower()
        return c.CreateCounter(_VERB_TO_NAME.get(word, word if word.endswith("s") else word + "s"))
    noun = re.match(r"^(?P<noun>[\w ]+?)(?: (?:that )?(?:i|we)(?:'ve| have)? (?P<verb>\w+)| (?:at|on|in|for|this|today)\b.*)?$",
                    rest, re.I)
    if not noun:
        return None
    name = noun.group("noun").strip()
    if noun.group("verb"):
        name = f"{name} {noun.group('verb')}"
    if len(name.split()) > 4:
        return None
    return c.CreateCounter(name)


@rule(r"keep (?:a )?(?:track|count|tally) of (?:my |the |our )?(?P<name>[\w' ]+?)(?: (?:at|on|in|for|against|with|during) .+)?")
def _keep_track(m: re.Match[str], text: str) -> c.Command | None:
    if _VISUAL_HINTS.search(text):
        return _visual_not_yet()
    name = _name(m.group("name"))
    if name is None or len(name.split()) > 4:
        return None
    return c.CreateCounter(name)


@rule(r"i (?:just )?(?P<verb>died|lost|won|crashed|failed|wiped|fell|respawned)(?: again)?(?: lol| lmao| ugh)?")
def _event_happened(m: re.Match[str], _t: str) -> c.Command:
    return c.AdjustCounter(_VERB_TO_NAME[m.group("verb").lower()], 1, implicit=True)


@rule(r"(?:start |begin )?(?:counting|tracking|track|count) (?P<name>.+)")
def _start_counting(m: re.Match[str], text: str) -> c.Command | None:
    if _VISUAL_HINTS.search(text):
        return _visual_not_yet()
    name = _name(m.group("name"))
    if name is None or len(name.split()) > 4 or re.search(r"\b(?:until|while|when|this|that|it)\b", name, re.I):
        return None
    return c.CreateCounter(name)


@rule(rf"(?:add|plus|increase|increment|up|bump) (?P<n>{NUM})(?: more)? (?:to|on|onto) (?P<name>.+)")
def _add_to(m: re.Match[str], _t: str) -> c.Command | None:
    amount = _num(m.group("n"))
    return None if amount is None else c.AdjustCounter(_name(m.group("name")), amount)


@rule(rf"(?:add|plus|log|record) (?P<n>{NUM})(?: more)?(?: (?P<name>.+))?|\+ ?(?P<n2>\d+(?:\.\d+)?)(?: (?P<name2>.+))?")
def _add(m: re.Match[str], _t: str) -> c.Command | None:
    amount = _num(m.group("n") or m.group("n2"))
    name = m.group("name") or m.group("name2")
    if amount is None or (name and len(name.split()) > 3):
        return None
    return c.AdjustCounter(_name(name), amount)


@rule(rf"(?:subtract|minus|remove|take away|take off|deduct) (?P<n>{NUM})(?: (?:from|off) (?P<name>.+)| (?P<name2>.+))?|"
      rf"- ?(?P<n2>\d+(?:\.\d+)?)(?: (?P<name3>.+))?")
def _subtract(m: re.Match[str], _t: str) -> c.Command | None:
    amount = _num(m.group("n") or m.group("n2"))
    name = m.group("name") or m.group("name2") or m.group("name3")
    if amount is None or (name and len(name.split()) > 4):
        return None
    return c.AdjustCounter(_name(name), -amount)


@rule(rf"(?:increase|increment|bump|raise) (?P<name>.+?)(?: by (?P<n>{NUM}))?")
def _increase(m: re.Match[str], _t: str) -> c.Command | None:
    amount = _num(m.group("n"), None) if m.group("n") else None
    if m.group("n") and amount is None:
        return None
    return c.AdjustCounter(_name(m.group("name")), amount)


@rule(rf"(?:decrease|decrement|reduce|lower) (?P<name>.+?)(?: by (?P<n>{NUM}))?")
def _decrease(m: re.Match[str], _t: str) -> c.Command | None:
    amount = _num(m.group("n"), 1.0)
    return None if amount is None else c.AdjustCounter(_name(m.group("name")), -amount)


@rule(rf"(?P<name>[\w' ]+?) ?(?P<sign>\+|plus|-|minus) ?(?P<n>{NUM})")
def _name_sign(m: re.Match[str], _t: str) -> c.Command | None:
    amount = _num(m.group("n"))
    if amount is None or len(m.group("name").split()) > 4:
        return None
    sign = -1 if m.group("sign").lower() in ("-", "minus") else 1
    return c.AdjustCounter(_name(m.group("name")), sign * amount)


@rule(r"(?:one more|another|plus one|add one)(?: (?P<name>.+))?")
def _one_more(m: re.Match[str], _t: str) -> c.Command | None:
    name = m.group("name")
    if name and len(name.split()) > 4:
        return None
    return c.AdjustCounter(_name(name), 1)


@rule(rf"set (?P<name>.+?) (?:counter )?to (?P<n>{NUM})")
def _set(m: re.Match[str], _t: str) -> c.Command | None:
    value = _num(m.group("n"))
    return None if value is None else c.SetCounter(_name(m.group("name")), value)


@rule(r"reset(?: (?P<name>.+))?|(?:clear|zero) (?P<name2>.+?) (?:counter|count)")
def _reset(m: re.Match[str], _t: str) -> c.Command | None:
    raw = m.group("name") or m.group("name2")
    if raw and re.search(r"\b(?:overlay|layout|settings?|password|pc|computer)\b", raw, re.I):
        return None
    return c.ResetCounter(_name(raw))


@rule(r"undo(?: (?:that|it|the last (?:one|change|thing)|last))?(?: (?:on|for) (?P<name>.+))?|take (?:that|it) back|"
      r"scratch that|that was (?:a )?mistake")
def _undo(m: re.Match[str], _t: str) -> c.Command:
    return c.UndoCounter(_name(m.group("name")))


@rule(r"(?:pause|stop) (?:counting|tracking)(?: (?P<name>(?!but\b).+?))?(?:,? but keep (?:the )?(?:results|count|it|values?))?|"
      r"pause (?P<name2>.+?) (?:counter|tracker)")
def _pause(m: re.Match[str], _t: str) -> c.Command:
    return c.PauseCounter(_name(m.group("name") or m.group("name2")), True)


@rule(r"(?:resume|continue|restart|unpause) (?:counting|tracking)(?: (?P<name>.+))?|"
      r"(?:resume|unpause) (?P<name2>.+?) (?:counter|tracker)")
def _resume(m: re.Match[str], _t: str) -> c.Command:
    return c.PauseCounter(_name(m.group("name") or m.group("name2")), False)


@rule(r"(?:delete|remove|get rid of) (?:the |my )?(?P<name>.+?) (?:counter|tracker)")
def _delete(m: re.Match[str], _t: str) -> c.Command | None:
    name = _name(m.group("name"))
    return None if name is None else c.DeleteCounter(name)


@rule(r"(?:list|show)(?: me)? (?:all )?(?:of )?(?:my |the )?counters|what counters do i have")
def _list(_m: re.Match[str], _t: str) -> c.Command:
    return c.ListCounters()


@rule(r"(?:what(?:'s| is)|how(?:'s| is)|check) (?:my |the )?(?P<name>.+?) (?:count|counter|total|tally|score|at|now)|"
      r"how many (?P<name2>[\w' ]+?) (?:do i have|have i got|have i (?:collected|got|gotten|made|done|had)|"
      r"did i (?:get|have|collect)|so far|now|are there|is it)(?: so far| now| this session| today)?|"
      r"show (?:me )?(?:that|the|my) (?P<name3>[\w' ]*?) ?(?:counter|count)(?: again)?")
def _query(m: re.Match[str], _t: str) -> c.Command:
    return c.QueryCounter(_name(m.group("name") or m.group("name2") or m.group("name3")))


@rule(r"(?:show|give|tell)(?: me)? (?:the |my )?(?:total and (?:the )?)?(?:hourly )?(?:rate|stats|statistics)"
      r"(?: for (?P<name>.+))?|what(?:'s| is) my (?:hourly )?rate(?: for (?P<name2>.+))?|"
      r"(?:show|give|tell)(?: me)? (?:the )?(?:total and (?:the )?)?(?:hourly )?rate|"
      r"(?:how fast am i|what(?:'s| is) my (?P<name3>[\w ]+?) per hour)")
def _stats(m: re.Match[str], _t: str) -> c.Command:
    return c.QueryCounter(_name(m.group("name") or m.group("name2") or m.group("name3")), detailed=True)


def _visual_not_yet() -> c.Command:
    return c.NotYetSupported(
        "Counting things automatically from the screen arrives with the Vision update. For now I can create the "
        "counter and you can update it by voice or text — say “create a counter called …”."
    )


_APPROVE = re.compile(r"^(?:yes|yeah|yep|yup|sure|confirm|confirmed|approve|approved|do it|go ahead|proceed|ok|okay)$",
                      re.I)
_DENY = re.compile(r"^(?:no|nope|deny|denied|don'?t|do not|cancel|reject)(?: (?:it|that))?$", re.I)


def parse(text: str, *, pending_approval: bool = False) -> c.Command | None:
    """Parse ``text`` into a command, or return ``None`` if it needs real reasoning."""
    raw = normalise(text)
    if not raw:
        return None
    if pending_approval:
        if _APPROVE.match(raw):
            return c.ApprovalAnswer(True)
        if _DENY.match(raw):
            return c.ApprovalAnswer(False)
    for pattern, handler in _RULES:
        match = pattern.match(raw)
        if match:
            command = handler(match, raw)
            if command is not None:
                return command
    return None
