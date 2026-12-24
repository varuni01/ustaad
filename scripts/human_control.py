"""How often does our checker fail a person who read the line correctly?

Usage: python -m scripts.human_control private/human
"""

import json
import sys
from pathlib import Path

from ustaad.checker import check_words, measure


def control_report(client, folder):
    rows = []
    for line in json.loads((folder / "lines.json").read_text(encoding="utf-8")):
        wav = (folder / line["file"]).read_bytes()
        heard = client.listen(wav, line["lang"])
        verdict = check_words(line["text"], heard)
        rows.append({**line, "heard": heard, "passed": verdict.passed, "detail": verdict.detail, "sound": measure(wav)})
    return {"total": len(rows), "false_alarms": sum(not row["passed"] for row in rows), "rows": rows}


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to Latin text
    from dotenv import load_dotenv

    from ustaad.sarvam_client import SarvamClient

    load_dotenv()
    folder = Path(sys.argv[1])
    report = control_report(SarvamClient.from_env(budget_rs=5), folder)
    (folder / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    for row in report["rows"]:
        sound = row["sound"]
        print(f"{'ok  ' if row['passed'] else 'FAIL'} [{row['style']}] {row['text']}\n     heard: {row['heard']} {row['detail']}")
        print(f"     voicing {sound['voiced_ratio']:.2f}, loudness {sound['loudness_db']:.1f} dB")
    print(f"\nFalse alarms: {report['false_alarms']} of {report['total']}")


if __name__ == "__main__":
    main()
