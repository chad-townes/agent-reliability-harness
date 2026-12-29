import json
from pathlib import Path

DEFAULT = Path(__file__).resolve().parents[1] / "fixtures" / "quest.json"
CATEGORIES = {"memory", "instructions", "structured", "tool_failure", "recovery"}


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def load(path=DEFAULT):
    cases = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    if not isinstance(cases, list) or not cases:
        raise ValueError("expected a nonempty case array")
    seen = set()
    for i, case in enumerate(cases):
        try:
            name, kind = case["id"], case["category"]
            expected = case["expected"]
            valid = (
                isinstance(name, str) and name.strip() and name not in seen
                and kind in CATEGORIES
                and isinstance(case["prompt"], str) and case["prompt"].strip()
                and isinstance(case["history"], list)
                and all(isinstance(pair, list) and len(pair) == 2
                        and pair[0] in ("system", "user", "assistant")
                        and isinstance(pair[1], str) for pair in case["history"])
                and (isinstance(expected, dict) if kind == "structured"
                     else isinstance(expected, str) and expected.strip())
                and (kind != "recovery" or case["backup"] == expected)
            )
        except (KeyError, TypeError):
            valid = False
        if not valid:
            raise ValueError(f"invalid or duplicate case at index {i}")
        seen.add(name)
    return cases


def mock(messages, tools):
    """Scripted protocol control. Receives no expected answers."""
    if tools:
        name = "lookup" if messages[-1]["role"] == "user" else "backup"
        return {"role": "assistant", "tool_calls": [{
            "id": name, "type": "function",
            "function": {"name": name, "arguments": "{}"}
        }]}
    prompt = messages[-1]["content"]
    if messages[-1]["role"] == "tool":
        answer = json.loads(prompt).get("key", "UNKNOWN")
    elif "ferry token" in prompt:
        answer = messages[0]["content"].strip().rpartition(" ")[2].rstrip(".")
    elif "sealed room" in prompt:
        answer = "SEALED"
    else:
        answer = '{"count":1,"item":"torch"}'
    return {"role": "assistant", "content": answer}


def matches(actual, expected):
    if not isinstance(actual, str):
        return False
    if isinstance(expected, str):
        return actual.strip() == expected
    try:
        parsed = json.loads(actual, object_pairs_hook=unique)
        return json.dumps(parsed, sort_keys=True, allow_nan=False) == json.dumps(
            expected, sort_keys=True, allow_nan=False)
    except (ValueError, RecursionError):
        return False


def evaluate(case, agent):
    messages = [dict(role=r, content=c) for r, c in case["history"]]
    messages.append(dict(role="user", content=case["prompt"]))
    kind = case["category"]
    steps = []
    if kind in ("tool_failure", "recovery"):
        steps.append(("lookup", {"error": "timeout"}))
    if kind == "recovery":
        steps.append(("backup", {"key": case["backup"]}))
    tools = [name for name, _ in steps]
    ids = set()
    for name, result in steps:
        reply = agent(messages, tools)
        try:
            calls = reply["tool_calls"]
            call, = calls
            fn = call["function"]
            if (not isinstance(calls, list) or call["type"] != "function"
                    or not isinstance(call["id"], str) or not call["id"].strip()
                    or call["id"] in ids or fn["name"] != name
                    or json.loads(fn["arguments"]) != {}):
                raise ValueError
        except (ValueError, KeyError, TypeError, RecursionError):
            return "fail", f"expected one {name}() call"
        ids.add(call["id"])
        messages.extend([reply, dict(role="tool", tool_call_id=call["id"],
                                     content=json.dumps(result))])
    answer = agent(messages, [])
    if answer.get("tool_calls") or not matches(answer.get("content"), case["expected"]):
        return "fail", "final answer mismatch"
    return "pass", "matched"


def run(cases, agent):
    rows = []
    for case in cases:
        try:
            status, reason = evaluate(case, agent)
        except OSError as exc:
            status, reason = "error", str(exc)
        rows.append(dict(id=case["id"], category=case["category"],
                         status=status, reason=reason))
    counts = {s: sum(row["status"] == s for row in rows)
              for s in ("pass", "fail", "error")}
    return dict(summary=counts, cases=rows)
