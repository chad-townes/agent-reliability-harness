import argparse
import hashlib
import json
from pathlib import Path

from .core import DEFAULT, load, mock, run
from .local import Local


def main(argv=None):
    parser = argparse.ArgumentParser(description="Replay synthetic agent checks")
    parser.add_argument("--suite", type=Path, default=DEFAULT)
    parser.add_argument("--out", type=Path, default=Path("results"))
    parser.add_argument("--endpoint", help="loopback HTTP base URL including /v1")
    parser.add_argument("--model")
    parser.add_argument("--timeout", type=int, default=30, help="socket timeout in seconds")
    args = parser.parse_args(argv)
    if (args.endpoint is None) != (args.model is None) or args.model == "":
        parser.error("provide --endpoint and --model together")
    if not 1 <= args.timeout <= 3600:
        parser.error("timeout must be 1 to 3600 seconds")
    try:
        cases = load(args.suite)
        agent = mock if args.endpoint is None else Local(args.endpoint, args.model, args.timeout)
        result = run(cases, agent)
        digest = hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()
        label = "mock" if agent is mock else "local"
        result.update(schema=1, agent=label, model=args.model, suite_sha256=digest)
        counts = result["summary"]
        lines = [f"Agent Reliability Harness | {label} | " +
                 " | ".join(f"{n} {s}" for s, n in counts.items())]
        for row in result["cases"]:
            lines.append("{status:5} {category:13} {id} - {reason}".format(**row))
        report = "\n".join(lines) + "\n"
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "results.json").write_text(json.dumps(result, indent=2) + "\n",
                                               encoding="utf-8")
        (args.out / "report.txt").write_text(report, encoding="utf-8")
        print(report, end="")
        return 2 if counts["error"] else int(bool(counts["fail"]))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
