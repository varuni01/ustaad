from ustaad.checker import strip_tags
from ustaad.shrinker import shrink


def test_finds_the_two_words_that_matter():
    text = "एक दो तीन 98409 चार पांच छह सात Friday आठ नौ दस"
    result = shrink(text, lambda t: "98409" in t and "Friday" in t, max_checks=100)
    assert result == "98409 Friday"


def test_single_word_is_unchanged():
    def never(text):
        raise AssertionError("nothing to try")

    assert shrink("98409", never) == "98409"


def test_returns_smallest_proven_text_when_checks_run_out():
    proven = []

    def still_fails(text):
        failed = "98409" in text
        if failed:
            proven.append(text)
        return failed

    calls = []
    text = "a b c d e f g h 98409 i j k l m n o"
    result = shrink(text, lambda t: calls.append(t) or still_fails(t), max_checks=3)
    assert len(calls) == 3
    assert result == min(proven, key=len)


def test_unshrinkable_text_keeps_its_original_form():
    text = "<whisper>मेरा number"
    assert shrink(text, lambda t: False) == text


def test_tag_can_go_while_its_word_stays():
    assert shrink("<whisper>मेरा number 98409", lambda t: "मेरा" in t) == "मेरा"


def test_word_can_go_while_the_tag_stays():
    result = shrink(
        "<whisper>मेरा number 98409", lambda t: "<whisper>" in t and "98409" in t
    )
    assert result == "<whisper>98409"


def test_never_tries_text_made_only_of_tags():
    tried = []
    shrink("<whisper>मेरा [SIGH] number", lambda t: tried.append(t) or True)
    assert tried and all(strip_tags(t).strip() for t in tried)


def test_never_pays_for_the_same_text_twice():
    tried = []
    shrink("a b c d e f g h", lambda t: tried.append(t) or "c" in t, max_checks=100)
    assert len(tried) == len(set(tried))
