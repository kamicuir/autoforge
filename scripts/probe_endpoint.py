#!/usr/bin/env python3
"""Temporary diagnostic: reproduce the exact forge request from CI."""

import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
import forge  # noqa: E402

API_KEY = os.environ.get("BEICHEN_API_KEY", "")
BASE = forge.API_BASE.rstrip("/")


def run(name, max_tokens, temperature, timeout=300):
    messages = [
        {"role": "system", "content": forge.SYSTEM_PROMPT},
        {"role": "user", "content": forge.build_user_prompt([], "2026-12-19")},
    ]
    payload = {
        "model": forge.MODEL,
        "messages": messages,
        "max_tokens": max_tokens,
        "stream": True,
        "thinking": {"type": "disabled"},
        "reasoning_effort": "none",
    }
    if temperature is not None:
        payload["temperature"] = temperature
    request = urllib.request.Request(
        BASE + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + API_KEY,
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        },
        method="POST",
    )
    content = 0
    reasoning = 0
    finish = None
    started = time.time()
    last_mark = 0
    head = ""
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            for raw in response:
                line = raw.decode("utf-8", errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                body = line[5:].strip()
                if body == "[DONE]":
                    break
                try:
                    event = json.loads(body)
                except ValueError:
                    continue
                choices = event.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                piece = delta.get("content") or ""
                content += len(piece)
                if piece and len(head) < 160:
                    head = (head + piece)[:160]
                reasoning += len(delta.get("reasoning_content") or "")
                if choices[0].get("finish_reason"):
                    finish = choices[0]["finish_reason"]
                total = content + reasoning
                if total - last_mark >= 3000:
                    last_mark = total
                    print("  [%s] %.0fs content=%d reasoning=%d" % (name, time.time() - started, content, reasoning), flush=True)
        print("RESULT %s: content=%d reasoning=%d finish=%s %.1fs head=%r"
              % (name, content, reasoning, finish, time.time() - started, head[:80]), flush=True)
    except Exception as exc:  # noqa: BLE001
        print("RESULT %s: ERROR %s: %s after %.1fs (content=%d reasoning=%d)"
              % (name, type(exc).__name__, exc, time.time() - started, content, reasoning), flush=True)


def main():
    run("exact-forge-mt4500-t0.5", 4500, 0.5)
    run("mt4500-no-temperature", 4500, None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
