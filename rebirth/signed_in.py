"""Bridge one v1 request to the user's locally installed, signed-in client."""

import json
import shutil
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from genesis2 import antigravity, astra, labclient

    provider, model = sys.argv[1:]
    req = json.loads(sys.stdin.buffer.readline())
    timeout = req["timeout_seconds"] - 5
    prompt = req["prompt"]
    c = req["kind"] != "loom"
    instruction = (
        "Reply with the exact requested plain text only. No Markdown or JSON. No tools."
    )
    if provider == "codex":
        astra.MODEL = model
        result = astra.complete(prompt, raw_c=c, timeout=timeout)
    elif provider == "antigravity":
        antigravity.MODEL = model
        antigravity.EXE = shutil.which("agy") or antigravity.EXE
        antigravity.PROFILE = antigravity.PROFILE.replace(
            "Reply with one freestanding C17 source file only. No Markdown or JSON.",
            instruction,
        )
        result = antigravity.complete(prompt, raw_c=True, timeout=timeout)
    elif provider == "claude":
        labclient.MODEL = model
        client = labclient.Subscription(1.0, 1)
        client.instruction = instruction
        client.convert = lambda s: s
        client.output_limit = "12288"
        client.request_timeout = timeout
        result = client.complete(prompt)
    else:
        raise SystemExit(1)
    print(
        json.dumps(
            {
                "id": req["id"],
                "protocol": req["protocol"],
                "text": result["program"],
                "input_tokens": result["input"],
                "output_tokens": result["output"],
            }
        )
    )
