#!/usr/bin/env python3
"""Temporary diagnostic: check which parameters disable reasoning from CI."""

import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
import forge  # noqa: E402

API_KEY = os.environ.get("BEICHEN_API_KEY", "")
BASE = forge.API_BASE.rstrip("/")


def probe(name, extra, messages, max_tokens=150, timeout=120):
    payload = {
        "model": forge.MODEL,
        "messages": messages,
        "max_tokens": max_tokens,
        "stream": True,
        **extra,
    }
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
    sample = ""
    started = time.time()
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
                reasoning += len(delta.get("reasoning_content") or "")
                if piece and not sample:
                    sample = piece[:60].replace("\n", " ")
                if choices[0].get("finish_reason"):
                    finish = choices[0]["finish_reason"]
        print("%-38s content=%-5d reasoning=%-5d finish=%-7s %.1fs sample=%r"
              % (name, content, reasoning, finish, time.time() - started, sample), flush=True)
    except Exception as exc:  # noqa: BLE001
        print("%-38s ERROR %s: %s" % (name, type(exc).__name__, exc), flush=True)


def main():
    tiny = [{"role": "user", "content": "Count from 1 to 20, one per line."}]
    big = [
        {"role": "system", "content": forge.SYSTEM_PROMPT},
        {"role": "user", "content": forge.build_user_prompt([], "2026-12-19")},
    ]
    variants = [
        ("thinking+effort_none", {"thinking": {"type": "disabled"}, "reasoning_effort": "none"}),
        ("thinking+effort_none+kwargs", {"thinking": {"type": "disabled"}, "reasoning_effort": "none",
                                         "chat_template_kwargs": {"thinking": False}}),
        ("thinking+effort_none+enable_false", {"thinking": {"type": "disabled"}, "reasoning_effort": "none",
                                               "enable_thinking": False}),
        ("effort_none_only", {"reasoning_effort": "none"}),
        ("thinking_disabled_only", {"thinking": {"type": "disabled"}}),
    ]
    print("== tiny prompt ==", flush=True)
    for name, extra in variants:
        probe("tiny " + name, extra, tiny)
    print("== real prompt ==", flush=True)
    for name, extra in variants:
        probe("real " + name, extra, big)
        probe("real " + name + " (repeat)", extra, big)
    return 0


if __name__ == "__main__":
    sys.exit(main())
