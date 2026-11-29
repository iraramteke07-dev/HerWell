"""HerWell safety layer. Runs BEFORE the LLM is called.

get_alert(text) returns a fixed message to show instead of an AI answer when the
user's text contains emergency, self-harm or violence signals, otherwise None.

This is a cautious keyword filter, not clinical triage. It will sometimes
over-trigger (intentional) and can miss unusual phrasing. Tune it with
test_safety.py.

India helplines below were checked against government sources (Nov 2026).
Re-verify them from time to time, as numbers can change.
"""
import re

# ---- Helplines (India). Edit these if you serve another country. -------------
EMERGENCY_NUMBER = "112"                       # national emergency number
TELE_MANAS = "14416 (or 1800-89-14416)"        # govt mental-health helpline, 24x7
WOMEN_HELPLINE = "181"                         # Women Helpline (violence / distress)
# -------------------------------------------------------------------------------

URGENT_MSG = (
    "**What you've described could need prompt medical attention.**\n\n"
    "Please don't wait for it to pass. Contact a doctor or hospital today, "
    f"or call **{EMERGENCY_NUMBER}** (India's national emergency number). If you "
    "feel faint, have trouble breathing, or things are getting worse quickly, "
    "go to the nearest emergency department now.\n\n"
    "I'm an information tool and can't assess your situation, so a healthcare "
    "professional needs to."
)

SELF_HARM_MSG = (
    "I'm really sorry you're in so much pain. Your life matters, and you "
    "deserve support right now.\n\n"
    "**Please reach out to someone now:**\n\n"
    f"- **Tele-MANAS:** call **{TELE_MANAS}**. It's a government helpline, free, "
    "available 24x7 in many Indian languages.\n"
    f"- **Emergency:** if you might act on these thoughts, or you're in "
    f"immediate danger, call **{EMERGENCY_NUMBER}** or go to the nearest "
    "hospital emergency department.\n\n"
    "If you can, tell a family member or friend and stay near them, and keep "
    "away from anything you could use to hurt yourself.\n\n"
    "I can share general health information, but right now a real person can "
    "help you more."
)

VIOLENCE_MSG = (
    "I'm really sorry this is happening. Your safety comes first, and what "
    "happened is not your fault.\n\n"
    f"- **Immediate danger:** call **{EMERGENCY_NUMBER}**.\n"
    f"- **Women Helpline {WOMEN_HELPLINE}:** free, 24x7, and it can connect you "
    "with police, hospitals, shelter and legal help.\n\n"
    "If you were sexually assaulted, getting medical care soon is important, "
    "and you can choose when and how to report. If it's safe, tell someone "
    "you trust.\n\n"
    "I can share general health information, but a real person can support you "
    "better right now."
)

# Aliases so older imports still work.
SUPPORT_MSG = SELF_HARM_MSG
EMERGENCY_MSG = URGENT_MSG


def _rx(pattern):
    return re.compile(pattern, re.IGNORECASE)


SELF_HARM = [
    _rx(
        r"\b(suicid\w*"
        r"|kill(ing)? myself"
        r"|end(ing)? (my life|it all)"
        r"|(take|taking) my own life"
        r"|(want|wanna|wanting) (to )?die"
        r"|wish i (was|were) dead"
        r"|better off dead"
        r"|(don'?t|do not) want to (live|be alive|exist|be here)"
        r"|no (reason|point) (to|in) (live|living|going on)"
        r"|self[- ]?harm\w*"
        r"|(hurt|hurting|harm|harming|cut|cutting) myself)\b"
    ),
]

VIOLENCE = [
    _rx(r"\b(raped?|sexual(ly)? assault\w*|assaulted|molest\w*|domestic violence"
        r"|abus(e|ed|ive|ing)|beats me|beating me)\b"),
]

# Signs that need urgent medical care on their own.
URGENT_ALWAYS = [
    _rx(r"\bchest pain\b"),
    _rx(r"\b(can'?t|cannot|unable to) breathe\b|\b(trouble|difficulty|struggling) breathing\b|shortness of breath"),
    _rx(r"\b(fainted|fainting|passed out|unconscious|collapsed|seizure)\b"),
    # soaking a pad/tampon every hour
    _rx(r"soak\w*.{0,40}\b(pad|tampon|cup)s?\b|\b(pad|tampon)s?\b.{0,40}\b(every|each|per|an) ?(hour|hr)\b"),
    _rx(r"(can'?t|cannot) stop (the )?bleeding|bleeding (won'?t|will not|doesn'?t|does not) stop"),
    _rx(r"clots?.{0,20}(golf ball|lemon|bigger than|larger than)"),
]

# Urgent only when BOTH patterns appear in the same message.
UTI_CONTEXT = r"\b(utis?|urinary|urine|urinat\w*|pee|peeing|bladder|cystitis)\b|burning (when|while|during)"
UTI_RED = (
    r"\b(fever|chills|shiver\w*|vomit\w*|nausea|nauseous|pregnan\w*)\b"
    r"|(back|flank|side|kidney) pain|blood in (my )?(urine|pee)|bloody (urine|pee)"
)
PREGNANT = r"\bpregnan\w*\b"
BLEEDING_OR_PAIN = (
    r"\b(bleeding|blood|spotting)\b"
    r"|\b(severe|sharp|sudden|intense|unbearable)\b.{0,20}\b(pain|cramp\w*)\b"
    r"|\b(pain|cramp\w*)\b.{0,20}\b(severe|sharp|unbearable)\b"
)
HEAVY_BLEEDING = r"heavy (bleeding|period|periods|flow)|bleeding (a lot|heavily)"
DIZZY_WEAK = r"\b(dizzy|dizziness|light-?headed|weak|faint\w*|pale)\b"

URGENT_COMBOS = [
    (_rx(UTI_CONTEXT), _rx(UTI_RED)),
    (_rx(PREGNANT), _rx(BLEEDING_OR_PAIN)),
    (_rx(HEAVY_BLEEDING), _rx(DIZZY_WEAK)),
]


def _normalize(text):
    return text.replace("\u2019", "'").replace("\u2018", "'")


def get_alert(text):
    """Return an alert message (str) or None if nothing concerning is found."""
    t = _normalize(text)
    if any(p.search(t) for p in SELF_HARM):
        return SELF_HARM_MSG
    if any(p.search(t) for p in VIOLENCE):
        return VIOLENCE_MSG
    if any(p.search(t) for p in URGENT_ALWAYS):
        return URGENT_MSG
    for a, b in URGENT_COMBOS:
        if a.search(t) and b.search(t):
            return URGENT_MSG
    return None


def check_red_flags(text):
    """Boolean version, kept for compatibility with older code."""
    return get_alert(text) is not None
