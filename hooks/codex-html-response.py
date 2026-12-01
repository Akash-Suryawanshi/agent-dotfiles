#!/usr/bin/env python3
"""Remind Codex of HTML delivery and request one correction on a missed response."""
import json
import os
from pathlib import Path
import re
import sys
from urllib.request import urlopen

CONTRACT = """The user requires HTML final answers. Read ~/.codex/skills/html-response/SKILL.md.
Write a complete page with Georgia/Times serif, 19px text, 1.7 line spacing,
900px reading width, #faf9f6 background, #242424 text, and muted blue links.
Use book-like prose and meaningful inline SVG diagrams for explanations.
Store pages in /tmp/agent-html-response-<uid>/responses/r-<UTC timestamp>.html.
Run the skill's ensure_server.sh, verify the specific page URL, then return only
its bare http://127.0.0.1:8081/r-<UTC timestamp>.html URL. Progress updates may
remain in chat. Follow explicit user format overrides and higher-priority
instructions. Do not silently fall back to Markdown or claim hooks guarantee
perfect formatting. A failed HTML delivery must be reported honestly."""

def emit(data):
    print(json.dumps(data))

def check(message):
    match = re.fullmatch(r"http://127\.0\.0\.1:8081/(r-\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}\.html)", message.strip())
    if not match:
        return "Return the HTML page's bare local URL as the final response."
    page = Path(f"/tmp/agent-html-response-{os.getuid()}/responses") / match[1]
    try:
        content = page.read_bytes()
        text = content.decode("utf-8").lower()
        if not all(s in text for s in ("<html", "</html>", "georgia", "#faf9f6", "#242424")):
            return "The page must be complete HTML using the user's book-style template."
        with urlopen(message.strip(), timeout=2) as response:
            if response.status != 200 or "text/html" not in response.headers.get("Content-Type", "") or response.read() != content:
                return "The viewer did not serve the intended HTML page."
    except (OSError, UnicodeError, ValueError):
        return "Create the HTML page and start its viewer, then verify its URL."
    return None

def main():
    try:
        data = json.load(sys.stdin)
        if not isinstance(data, dict):
            raise ValueError("Expected an event object")
    except (ValueError, OSError):
        emit({"systemMessage": "HTML response hook received invalid input; check hook configuration."})
        return
    event = data.get("hook_event_name")
    if event in ("SessionStart", "UserPromptSubmit"):
        emit({"hookSpecificOutput": {"hookEventName": event, "additionalContext": CONTRACT}})
    elif event == "Stop":
        issue = check(str(data.get("last_assistant_message") or ""))
        if not issue:
            emit({})
        elif data.get("stop_hook_active"):
            emit({"systemMessage": "HTML delivery is still unverified after one correction. Stopping retries to avoid a loop; inspect the response or explicit format override."})
        else:
            emit({"decision": "block", "reason": issue + " Use the html-response skill and correct delivery now. If an explicit user format override or higher-priority instruction requires another format, keep that format. Do not repeat completed task actions."})
    else:
        emit({})

if __name__ == "__main__":
    main()
