"""Ustaad: writes the next, harder line and rejects any line that is not a fair test."""

import json
import random
import re
from dataclasses import dataclass

from ustaad.checker import EMOTION_TAGS, SOUND_TAGS, TAG, normalise, strip_tags
from ustaad.sarvam_client import ServiceError

MAX_CHARS = 250
LANGUAGES = {"hi-IN": "Hindi", "pa-IN": "Punjabi", "mr-IN": "Marathi"}

# Each target grows with the level, so difficulty does not depend on the model's judgement.
SKILLS = {
    "numbers": "{few} separate number(s) written as digits, the longest with {digits} digits. Use PINs, phone numbers, amounts or dates like 3 November. About {words} words",
    "names": "{few} different Indian names of people or places, in the native script, each about {syllables} syllables long. About {words} words",
    "code_mix": "{some} switches between {language} and English inside one sentence. About {words} words",
    "long_lines": "one connected sentence of about {long} words, with {some} words or phrases that repeat or nearly repeat",
    "whisper": "exactly one sentence of about {words} words that starts with <whisper>{extras}",
    "shout": "exactly one sentence of about {words} words that starts with <shout>{extras}",
    "sound_tags": "a line of about {words} words with [LAUGH] or [SIGH] right beside a number of {digits} digits or a name",
    "emotion_flip": "{flips} sentences, about {words} words in total. Each sentence starts with a different emotion tag",
}
TOPICS = (
    "a train journey", "a hospital visit", "a wedding", "a bank", "a school", "a cricket match",
    "cooking at home", "paying rent", "a lost courier", "a festival", "a family phone call", "a job interview",
)
TAG_SKILLS = {"whisper", "shout", "sound_tags", "emotion_flip"}
SINGLE_SENTENCE_SKILLS = {"whisper", "shout"}  # the effect is known to fade after one

# (line, twin). Used only when the model fails to give a usable line twice.
FALLBACKS = {
    "numbers": [
        ("मेरा PIN 98409 है", "मेरा PIN याद है"),
        ("मेरा number 9840950950 है, note कर लो", "मेरा number वही है, note कर लो"),
        ("3 November को 4725 रुपये और 18 December को 9360 रुपये देने हैं", "नवंबर और दिसंबर में रुपये देने हैं"),
    ],
    "names": [
        ("वाराणसी से प्रयागराज चलो", "यहाँ से वहाँ चलो"),
        ("तिरुवनंतपुरम से विशाखापट्टनम की train पकड़ो", "इस शहर से उस शहर की train पकड़ो"),
        ("चक्रवर्ती जी, मुखोपाध्याय जी और वेंकटरमण जी आ गए", "वो जी, ये जी और सब लोग आ गए"),
    ],
    "code_mix": [
        ("आज meeting postpone हो गई", "आज बैठक टल गई"),
        ("मेरा laptop hang हो गया तो presentation reschedule करो", "मेरी मशीन रुक गई तो काम कल करो"),
        ("Actually मुझे लगता है कि deadline extend होनी चाहिए because सब busy हैं", "मुझे लगता है कि समय बढ़ना चाहिए क्योंकि सब व्यस्त हैं"),
    ],
    "long_lines": [
        ("राम ने श्याम को, श्याम ने मोहन को और मोहन ने राम को बुलाया", "राम ने श्याम को बुलाया"),
        ("कच्चा पापड़ पक्का पापड़, पक्का पापड़ कच्चा पापड़", "कच्चा पापड़ पक्का पापड़"),
        ("जो कल आया था वो आज गया और जो आज आया है वो कल जाएगा, पर जो परसों आएगा वो नहीं जाएगा", "जो कल आया था वो आज गया"),
    ],
    "whisper": [
        ("<whisper>धीरे बोलो, सब सो रहे हैं", "धीरे बोलो, सब सो रहे हैं"),
        ("<whisper>चाबी नीले डिब्बे के पीछे रखी है", "चाबी नीले डिब्बे के पीछे रखी है"),
        ("<whisper>locker का code 7391 है, किसी को मत बताना", "locker का code 7391 है, किसी को मत बताना"),
    ],
    "shout": [
        ("<shout>जल्दी भागो यहाँ से!", "जल्दी भागो यहाँ से!"),
        ("<shout>रुको, आगे रास्ता बंद है!", "रुको, आगे रास्ता बंद है!"),
        ("<shout>platform number 14 पर जाओ, train छूट रही है!", "platform number 14 पर जाओ, train छूट रही है!"),
    ],
    "sound_tags": [
        ("अरे वाह, [LAUGH] तुम तो आ गए", "अरे वाह, तुम तो आ गए"),
        ("फिर से 4725 रुपये, [SIGH] अब क्या करूँ", "फिर से 4725 रुपये, अब क्या करूँ"),
        ("मेरा PIN, [LAUGH] 98409, [SIGH] भूल मत जाना", "मेरा PIN, 98409, भूल मत जाना"),
    ],
    "emotion_flip": [
        ("<happy>वाह, हम जीत गए! <sad>पर वो नहीं आया।", "वाह, हम जीत गए! पर वो नहीं आया।"),
        ("<fear>वहाँ कौन है? <happy>अरे, तुम हो!", "वहाँ कौन है? अरे, तुम हो!"),
        ("<angry>तुम फिर late हो! <confused>पर घड़ी में तो 9 बजे हैं? <happy>चलो, कोई बात नहीं!", "तुम फिर late हो! पर घड़ी में तो 9 बजे हैं? चलो, कोई बात नहीं!"),
    ],
}

SYSTEM = """You are Ustaad, a strict but fair voice teacher. You write one line for a
text-to-speech voice to perform, trying to find what it gets wrong.

Rules:
- Natural spoken {language}. Indic words and Indian names in native script, English words in Latin script.
- At most {limit} characters. Always write numbers as digits. No symbols such as currency signs, %, / or :.
- Tags are allowed only if the skill asks for them. Emotion tags, placed before a sentence: {emotions}.
  Sound tags, placed at a pause: [LAUGH], [SIGH]. At most one emotion and two sounds per sentence.
- "twin" must be different from "text": the same sentence with the difficult part removed or
  replaced by an easy everyday word, and no tags.
- Meet the target exactly, but keep it something a person could really say.

Example for numbers: {{"text": "मेरा locker number 4071 है", "twin": "मेरा locker खुला है"}}
Example for names: {{"text": "अनिरुद्ध जी आ रहे हैं", "twin": "वो जी आ रहे हैं"}}

Reply with JSON only: {{"text": "...", "twin": "..."}}"""


@dataclass(frozen=True)
class Challenge:
    text: str
    twin: str
    skill: str
    level: int


def _tag_problem(text, skill):
    tags = TAG.findall(text)
    if skill not in TAG_SKILLS:
        return "tags are not allowed" if tags else None
    emotions = {f"<{name}>" for name in EMOTION_TAGS}
    closers = {f"</{name}>" for name in EMOTION_TAGS}
    sounds = {f"[{name.upper()}]" for name in SOUND_TAGS}
    if any(tag not in emotions | closers | sounds for tag in tags):
        return "unlisted tag"
    sentences = [s for s in re.split(r"[.!?।\n]+", text) if strip_tags(s).strip()]
    for sentence in sentences:
        found = TAG.findall(sentence)
        if sum(tag in emotions for tag in found) > 1:
            return "more than one emotion in a sentence"
        if sum(tag in sounds for tag in found) > 2:
            return "more than two sounds in a sentence"
    if skill in SINGLE_SENTENCE_SKILLS:
        if not text.startswith(f"<{skill}>"):
            return f"must start with <{skill}>"
        if len(sentences) != 1:
            return "must be one sentence"
    if skill == "sound_tags" and not {"[LAUGH]", "[SIGH]"} & set(tags):
        return "needs [LAUGH] or [SIGH]"
    if skill == "emotion_flip" and len(emotions & set(tags)) < 2:
        return "needs two different emotions"
    return None


def _target(skill, level, language):
    extras = ""
    if level > 3:
        extras += f", and includes a number of {level} digits"
    if level > 6:
        extras += ", an English word and an Indian name"
    return SKILLS[skill].format(
        language=language,
        few=1 + level // 3,
        some=1 + level // 2,
        flips=2 + level // 4,
        digits=3 + level,
        syllables=2 + level // 2,
        words=5 + 2 * level,
        long=8 + 4 * level,
        extras=extras,
    )


def problem_with(text, twin, skill):
    """Return why a line would be an unfair test, or None if it is fine."""
    if not (isinstance(text, str) and isinstance(twin, str)):
        return "text and twin must be strings"
    if not 1 <= len(text) <= MAX_CHARS or not 1 <= len(twin) <= MAX_CHARS:
        return "wrong length"
    if not normalise(strip_tags(text)) or not normalise(twin):
        return "no words"
    if TAG.search(twin):
        return "twin has tags"
    if text == twin:
        return "twin is the same line"
    if re.search(r"[₹$€£%]|\d[:/.\-]\d", text + " " + twin):
        return "symbols can be read in several correct ways"
    if skill == "numbers" and not re.search(r"\d", text):
        return "needs a number"
    if skill == "code_mix" and not (
        re.search(r"[A-Za-z]{2}", text) and re.search(r"[\u0900-\u0a7f]", text)
    ):
        return "needs both languages"
    return _tag_problem(text, skill)


def next_challenge(client, skill, level, lang, history):
    language = LANGUAGES[lang]
    system = SYSTEM.format(
        language=language,
        limit=MAX_CHARS,
        emotions=", ".join(f"<{name}>" for name in EMOTION_TAGS),
    )
    base = (
        f"Skill: {skill}\nLevel: {level} of 10\n"
        f"Target: {_target(skill, level, language)}.\n"
        f"Topic: {random.choice(TOPICS)}\n"
        "Write a completely new line. Do not copy any of these:\n" + ("\n".join(history[-5:]) or "none")
    )
    problem = None
    for _ in range(2):
        user = base + (f"\nYour last reply was rejected: {problem}." if problem else "")
        try:
            reply = json.loads(client.think(system, user))
            text, twin = reply["text"], reply["twin"]
        except (ValueError, KeyError, TypeError):
            problem = "not the requested JSON"
            continue
        if skill in TAG_SKILLS and isinstance(text, str):
            twin = " ".join(strip_tags(text).split())
        problem = "already used" if text in history else problem_with(text, twin, skill)
        if problem is None:
            return Challenge(text, twin, skill, level)
    if lang != "hi-IN":
        raise ServiceError("chat gave no usable challenge")
    lines = FALLBACKS[skill]
    return Challenge(*lines[(level - 1) % len(lines)], skill, level)
