# Ustaad

**[Try it live](https://ustaad-ten.vercel.app)**

**How long can a voice stay in character?**

Ustaad is a strict music teacher for Sarvam's latest TTS model. He asks it to perform long lines in a style,
listens moment by moment, and notes whether it keeps it up. Built for the Beta Testers track of the
Sarvam Year-End Hackathon. All voices are AI-generated.

## Sarvam products used

| Product | Job |
|---|---|
| Bulbul | Performs every line |
| Saaras | Checks that every word was spoken |
| Sarvam 105B | Writes new lines and challenges |
| Mayura | Translates the passages into ten more languages |

## Setup

You need Python 3.12 and a [Sarvam API key](https://indus.sarvam.ai/key-management).

```bash
git clone https://github.com/varuni01/ustaad.git
cd ustaad
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env             # then add your key to .env
```

Run the website, including the live test:

```bash
python -m uvicorn app:app
```

Then open http://127.0.0.1:8000.

Run the tests, which use a fake voice and need no key:

```bash
python -m pytest
```

Run a duel, where each level is harder than the last and a failure is cut down to its smallest form.
`--budget` is the most it may spend, in rupees:

```bash
python -m scripts.hunt numbers --budget 5
```

The example settings use Bulbul v4 Flash. Emotion tags and the live style test need a model that supports them.

## Built on ideas from

[Delta debugging](https://www.fuzzingbook.org/html/Reducer.html),
[EmergentTTS-Eval](https://arxiv.org/abs/2505.23009),
[NV-Bench](https://arxiv.org/abs/2603.15352) and
[AI Voice Torture Test](https://github.com/standaloneSA/ai-voice-torture-test).
