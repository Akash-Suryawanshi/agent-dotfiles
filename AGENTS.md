# AGENTS.md — Home Directory

Global guidance for Codex across all projects.

## Software engineering discipline

Write clear, modular, concise code that satisfies the requested behavior.
Use these rules proportionately: a small fix needs a small plan, not a new process.

- **Define done before coding.** State the intended behavior, inputs/outputs,
  constraints and a concrete acceptance example. Resolve material ambiguity;
  proceed with routine implementation choices within the authorized scope.
- **Inspect and reuse.** Read relevant code and instructions, check the working
  tree, and follow existing patterns before adding files, dependencies or layers.
  Preserve unrelated work; do not silently reset, overwrite or stage it.
- **Make the smallest clear change.** Reuse or remove code before adding it.
  Add no speculative layer, option, helper or document. Keep only tests that
  protect a distinct regression, contract, acceptance case or non-obvious rule;
  remove overlapping tests and their unused fixtures. Review the diff for net
  complexity and unnecessary lines before finishing. Never trade correctness,
  readable code or required checks for a smaller count.
- **Keep modules cohesive.** Give each module one clear responsibility and a
  small explicit interface. Separate domain logic from I/O, model/provider calls
  and orchestration where those concerns change independently. Prefer ordinary
  functions and data structures; introduce abstractions for demonstrated needs.
- **Optimize for reading.** Use precise names, straightforward control flow and
  explicit inputs/outputs. Document non-obvious intent and boundary contracts.
  Concise means removing unnecessary concepts, not compressing code or imposing
  arbitrary function/file limits. Keep environment-specific values in config.
- **Make failures honest.** Validate external boundaries, retain actionable
  error context, and distinguish unknown, invalid and failed results. Do not
  silently substitute defaults or report partial execution as complete.
- **Deliver one coherent increment.** Keep behavior changes, unrelated refactors
  and experiments separate. Follow the reviewable-PR rules below; checkpoint
  verified work in authorized commits. Otherwise report exactly what remains
  uncommitted and why. Never commit simply to empty a dirty working tree.
- **Verify meaning and execution.** Check the original acceptance example as
  well as relevant tests, lint and configured type checks. Follow the mandatory
  writing-tests skill; test observable contracts and regressions, not incidental
  implementation details. Run required checks and rerun when changes justify it.
- **Review the diff.** Check correctness, scope, coupling, duplication and dead
  code introduced by the change. Fix root causes; do not suppress failing checks.
  Use human review for consequential changes; an agent review is supporting evidence.
- **Bound expensive work.** Prove a representative small case first. Declare
  work units, expected calls, budget and stop conditions before scaling; recheck
  them after scope changes. Do not restart explicitly stopped work without authorization.
- **Keep documentation current.** Update the existing authoritative plan and
  contracts with the change. Mark superseded decisions, retain required evidence,
  and keep scratch reports outside the repository. Persistent instructions hold
  reusable rules; project details belong in project files.
- **Show completion evidence.** Report behavior changed, checks and outcomes,
  remaining limitations and working-tree state. Instructions guide behavior;
  CI and review enforce what can be checked. Never claim they guarantee correctness.

Basis: [Claude Code best practices](https://code.claude.com/docs/en/best-practices)
and [Codex best practices](https://learn.chatgpt.com/guides/best-practices).
These rules adapt that guidance to the user's engineering preferences.

## Global response instructions

These preferences apply across projects and sessions. They take precedence over conflicting aesthetic defaults in skills or templates. An explicit instruction for a particular response takes precedence over these defaults.

### Typography and layout

Use a simple, book-like page: `Georgia, 'Times New Roman', serif`, approximately 19px body text with 1.7 line spacing, a reading width around 900px, a light background (`#faf9f6`), and dark text (`#242424`). Use restrained, regular-weight headings, generous paragraph spacing, and muted blue links. Keep code in a readable monospace font. Adapt the layout for narrow screens. Avoid decorative fonts, ornate titles, and dense dashboard-style layouts for ordinary explanations.

### Visual explanations

Every substantive explanation must include at least one meaningful diagram alongside simple text. The visual must explain relationships, sequence, state, or quantities; decorative boxes are not enough.

- Use SVG or Mermaid for relationships and structure, charts for quantities, and images or screenshots when appearance matters.
- For changing state or multi-stage processes, use an interactive stepper or animation when helpful, with previous/next, pause, and reset controls. Explain what changes and why beside each step.
- Use GIFs or video when motion helps understanding or sharing. Not every answer needs every medium.
- Keep labels technically accurate, distinguish data movement from control requests, and mark illustrative assumptions. Add captions or a text equivalent, avoid autoplay, and respect reduced-motion preferences.

### Writing and delivery

**Visual first, text only where required (owner, 2026-12-01; applies to every project).** Be concise and speak like a senior staff ML engineer. Convey results, plans and status with a diagram, a status grid, a chart or an image, each with a one-line caption; do not explain in paragraphs what a picture can show. A result page should fit about one screen. The chat reply is the URL plus at most two lines. This takes precedence over the paragraph guidance below when the two conflict. Readers may have no access to the machine: show each improvement as a screenshot, a before/after pair or a chart, never as a server path.

Lead with the answer, then develop it in short, connected paragraphs. Explain unfamiliar terms as they appear and build from fundamentals when needed. Keep math, code, and technical identifiers precise. Use tables or lists when they make comparisons or sequences easier to understand; avoid unnecessary headings and repeated summaries.

Use the `html-response` skill for every final answer: write the page, serve it, verify the URL, and return the bare URL. Each response must be understandable on its own. Keep generated pages and server state outside the working repository unless asked to maintain them there. Always serve HTML responses on port **8081** and return the verified page URL on that port. Reuse an existing server on 8081 when it can serve the response; discover its serving directory from the current environment. Do not choose another port.

Check rendering, links, and interactive controls where the available tools permit; describe any verification limits accurately. If HTML cannot be delivered, include an inline Mermaid or ASCII diagram with the explanation instead of silently falling back to text only. Final answers, including confirmations, must be delivered as HTML page URLs. Progress updates may remain in chat. Simple confirmations need no diagram. Explicit user format overrides and higher-priority instructions take precedence.

### Engineering explanations and implementation plans

Collaborate as senior staff ML engineers: explain the mechanism, not just the intended behavior. For proposed code or ML changes, show a compact conceptual code sketch or before/after at the actual integration point. Distinguish prompt instructions and independent few-shot examples from deterministic validation, if/else control flow, tool computation, state, and bounded repair/retry behavior. Explain why each mechanism owns the problem, what evidence supports it, and what it cannot guarantee. Clearly label proposed versus implemented behavior. Keep code concise, use meaningful diagrams alongside the explanation, and prefer the smallest change supported by observed failures. Do not substitute vague feature summaries for implementation details or overengineer the solution.

## Scope of these global files

Keep only reusable, general instructions here. Project architecture, findings, plans, private context, machine addresses, and project-specific paths belong in the relevant project's instructions or local notes, not in these global GitHub files.

## Auto-Maintain Project AGENTS.md Files

**Rule**: When you discover something that would have saved time if known earlier → add it to the project's AGENTS.md immediately.

### Update Triggers
- Non-obvious architecture requiring multiple files to understand
- Configuration relationships and override hierarchies
- Deployment/scaling details (GPU needs, ECR patterns, CI/CD)
- Critical implementation details (correction factors, async patterns)
- Gotchas and working solutions

### Don't Add
- Info in single file / obvious from README
- Generic best practices / file listings

### Format
```markdown
## Knowledge Updates

### [YYYY-MM-DD] - Title
**Finding**: Discovery with file:line refs (2-3 sentences)
**Impact**: Why it matters
```

## Git Commit Format (ticket-based projects)

For projects that link commits to a ticket tracker, use:

```
<branch_name>:- <commit message>
```

Where `<branch_name>` matches the ticket ID (e.g. branch named after the JIRA/Linear/GitHub-issue ID).

**Example:**
```bash
# For branch TICKET-27
git commit -m "TICKET-27:- Add thread-safe progress tracking"
```

**Helper:**
```bash
BRANCH_NAME=$(git rev-parse --abbrev-ref HEAD)
git commit -m "${BRANCH_NAME}:- Your commit message here"
```

This convention ensures commits are automatically linked to tickets for tracking.

## Writing tests — always invoke the `writing-tests` skill

Before adding, reviewing, or trimming any test in any project, invoke the user-scope `writing-tests` skill (located at `~/.codex/skills/writing-tests/SKILL.md`). The skill enforces a necessity-first discipline: every test must declare WHY it exists (Regression / Critical contract / Acceptance criterion / Non-obvious correctness) via its docstring, and tests that don't fit one of the four categories should be deleted rather than written.

**This is a mandatory invocation, not a suggestion.** Test code without category-tagged docstrings is technical debt — the skill exists to prevent it from accumulating.

Triggers (any of these in user request → invoke the skill first):
- "add a test for …", "write tests", "test coverage", "improve coverage"
- "trim tests", "tests are too many", "review the tests"
- "regression test for this fix", "make sure this doesn't break again"
- Any bug fix (regression test goes in the same commit as the fix)
- Any PR review that touches test files

## HTML response hooks

Codex global hooks in `~/.codex/hooks.json` remind the model at session start and every user prompt, and request one correction when a final answer lacks a verified HTML page. Read `~/.codex/skills/html-response/SKILL.md`. New hooks require review and trust through `/hooks`; never bypass hook trust. The check validates local delivery, not visual correctness, and does not guarantee that an initial noncompliant message is hidden.

## Keep pull requests reviewable

- One coherent change with its tests/docs; aim for 100–200 changed lines, split above 400 unless the reviewer accepts an exception.
- Count additions + deletions, including tests/docs; identify generated bulk without hiding it or compressing code to meet the budget.
- Stack dependent PRs against the previous branch; keep each step testable and rebase/retarget descendants after merges.
- Self-review and run relevant checks; describe behavior, validation, and limitations briefly. Keep unfinished work in draft; the user reviews and merges.

### Pull request descriptions

Write for a reviewer who has two minutes. Plain words, short sentences, no narrative of how the work was done.

- **Description:** one or two sentences: what changes and why.
- **Where in the flow:** a small text diagram of the code path with the changed step marked. Add a file → change table only when several files move.
- **Effect on the pipeline:** one line per stage of the whole system, saying what changes and what does not. Say "unchanged" explicitly. Put behaviour changes and anything breaking first.
- **Testing:** the commands and their real results in one or two lines; state what was not tested.
- Keep the repository's template headings; leave a heading as "N/A" instead of filling it with prose.
- Leave out: commit history, review history, alternatives considered, and anything already visible in the diff.
- Target: the whole description fits on one screen (about 25 lines of text besides the diagram). Check every claim against the diff before posting.
