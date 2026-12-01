---
name: html-response
description: Deliver this user's final answers as locally served HTML pages with book-style typography, readable mathematics, and meaningful diagrams. Use for explanations, lessons, plans, work reports, and confirmations; tool-progress commentary stays in chat.
---

# HTML responses

The HTML page is the answer. Return its bare URL as the final chat message.
An explicit request for another format or higher-priority delivery requirement takes precedence.

## Presentation

- Use `Georgia, 'Times New Roman', serif`, 19px body text, 1.7 line spacing,
  a reading width around 900px, background `#faf9f6`, and text `#242424`.
- Use regular-weight headings, generous paragraph spacing, muted blue links,
  and monospace code. Keep the page responsive. Avoid decorative fonts and dashboards.
- Write connected, book-like prose. Define new terms and build from fundamentals.
- Include a meaningful inline SVG diagram in substantive explanations. Provide
  an accessible title, description, and caption. Short confirmations need no diagram.
- Use native MathML or locally available math rendering. Keep diagrams and styles
  self-contained so the page works without CDNs. Interactive illustrations should
  have previous/next and reset controls; avoid autoplay and respect reduced motion.

## Delivery

1. Read `template.html` beside this file. Replace its four markers with the title,
   context, timestamp, and complete answer. Adapt its layout when useful while
   retaining the user's typography.
2. Store `r-YYYY-MM-DDTHH-MM-SS.html` in
   `/tmp/agent-html-response-<uid>/responses/`, using the current UTC time and
   `os.getuid()` for `<uid>`. Keep generated pages outside working repositories.
3. Run `ensure_server.sh` beside this file. It serves that directory at
   `http://127.0.0.1:8081`. Always use port 8081; do not switch ports.
   Reuse this viewer; do not kill unrelated servers. If an existing server on
   8081 serves a static directory, record that verified absolute directory in
   `/tmp/agent-html-response-<uid>/publish-dir` (local runtime state only).
   The starter copies response pages there and checks the served bytes.
   Keep machine-specific directory paths out of the portable dotfiles.
   If the command runner terminates detached processes, run `python3 serve.py`
   in a persistent execution session, then verify it from a separate tool call.
4. Verify the specific page URL returns the intended HTML. When a browser is
   available, check typography, mobile overflow, math, and any interactive controls.
5. Return only `http://127.0.0.1:8081/r-YYYY-MM-DDTHH-MM-SS.html`.
   Localhost denotes the machine running the viewer; if remote access is needed,
   use the environment's approved forwarding capability and verify that address.

Progress/tool updates may remain short chat messages. If HTML delivery fails,
explain the actual failure and provide the saved artifact rather than silently
switching to a substantive Markdown answer. Never claim a URL is reachable from
the user's device based only on a local HTTP check.

## Response hooks

The global Codex hooks remind the model at session start and every user prompt.
The Stop check requests a correction for missing or unserved HTML, and stops
retrying after one continuation to avoid an infinite loop. This is a guardrail,
not a guarantee of visual correctness or an interception of all displayed text.
New hooks require the user's trust through `/hooks`; do not bypass that control.
