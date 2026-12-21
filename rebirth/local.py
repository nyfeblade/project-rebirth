"""Minimal Rebirth v1 adapter for an operator-managed loopback model server."""

import argparse
import json
import re
import sys
from http.client import HTTPConnection


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("model")
    cli.add_argument("--port", type=int, default=11434)
    cli.add_argument("--format", choices=("ollama", "chat"), default="ollama")
    args = cli.parse_args()
    req = json.loads(sys.stdin.buffer.readline())
    if req["protocol"] != "rebirth/1":
        raise ValueError("Wrong version")
    native = args.format == "ollama"
    body = {
        "model": args.model,
        "stream": False,
        "messages": [{"role": "user", "content": req["prompt"]}],
    }
    window = (
        8192
        if len(req["prompt"].encode()) < 6000 and req["experiment"] in ("raw-c", "loom")
        else 32768
    )
    output = 2048 if window == 8192 else 8192
    if native:
        body.update(
            think=False,
            options={"num_predict": output, "temperature": 0, "num_ctx": window},
        )
    else:
        body.update(max_tokens=8192, temperature=0)
    connection = HTTPConnection(
        "127.0.0.1", args.port, timeout=req["timeout_seconds"] - 2
    )
    try:
        connection.request(
            "POST",
            "/api/chat" if native else "/v1/chat/completions",
            json.dumps(body),
            {"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Inference failed")
        data = json.loads(response.read(2**21))
    finally:
        connection.close()
    if data.get("model") != args.model:
        raise ValueError("Unexpected model")
    if native:
        if not data.get("done") or data.get("done_reason") != "stop":
            raise ValueError("Incomplete")
        message = data["message"]
        inp, out = data["prompt_eval_count"], data["eval_count"]
    else:
        (row,) = data["choices"]
        if row.get("finish_reason") != "stop":
            raise ValueError("Incomplete")
        message = row["message"]
        inp, out = data["usage"]["prompt_tokens"], data["usage"]["completion_tokens"]
    if message.get("tool_calls") or message.get("function_call"):
        raise ValueError("Unexpected tool")
    code = message["content"].strip()
    fence = re.fullmatch(r"```(?:python|loom|c|C)?[ \t]*\n(.*)\n```", code, re.DOTALL)
    print(
        json.dumps(
            {
                "protocol": req["protocol"],
                "id": req["id"],
                "text": fence[1] if fence else code,
                "input_tokens": inp,
                "output_tokens": out,
            }
        )
    )


if __name__ == "__main__":
    main()
