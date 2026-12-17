import argparse
import json
from pathlib import Path
from .timeline import compile_timeline


def main():
    parser = argparse.ArgumentParser(description="Compile an audio drama timeline")
    parser.add_argument("plan", type=Path)
    parser.add_argument("durations", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
        durations = json.loads(args.durations.read_text(encoding="utf-8-sig"))
        result = compile_timeline(plan, durations)
        args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                               encoding="utf-8")
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Production failed: {exc}\n")


if __name__ == "__main__":
    main()
