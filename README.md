# claude-dotfiles

Portable Claude Code config — hooks, skills, slash commands, and general instructions for Claude Code (`CLAUDE.md`) and Codex (`AGENTS.md`).
Drop this in `~/.claude/` (or symlink via `setup.sh`) and your Claude Code setup
travels with you.

## What's in here

```
.
├── settings.json          Claude Code user settings (model, plugins, hooks)
├── CLAUDE.md              general Claude Code guidance and visual response preferences
├── AGENTS.md              matching general Codex guidance and visual response preferences
├── hooks/                 hook scripts wired by settings.json
│   ├── html-response-format-reminder.json
│   └── jira-close-on-worktree-remove.sh
├── skills/                user-scope skills (override plugin skills on name collision)
│   ├── ml-code-architect/
│   ├── production-coding/
│   ├── update-docs/
│   └── writing-tests/
├── commands/              user-scope slash commands
│   ├── fix-github-issue.md
│   └── prev-commits.md
├── agents/                user-scope subagent definitions (drop .md files here)
└── setup.sh               bootstrap script for a fresh machine
```

What's deliberately **not** tracked: `.credentials.json` (OAuth token),
`projects/` (per-project memory + chat history), `plugins/` (reproduced from
`settings.json:enabledPlugins`), and all ephemeral runtime state.
See `.gitignore` for the deny-by-default whitelist.

## Install on a new machine

```bash
git clone https://github.com/Akash-Suryawanshi/claude-dotfiles.git ~/dotfiles/claude-dotfiles
cd ~/dotfiles/claude-dotfiles
./setup.sh
```

`setup.sh` will:

1. Symlink `settings.json`, `CLAUDE.md`, `skills/`, `commands/`, `hooks/`, `agents/`
   into `~/.claude/`, backing up any existing entries to `*.bak`.
2. Install the plugins listed in `settings.json:enabledPlugins`
   (idempotent — skips if already installed).

Alternative: clone directly as `~/.claude` (skips the symlink step):

```bash
mv ~/.claude ~/.claude.bak    # if you already have one
git clone https://github.com/Akash-Suryawanshi/claude-dotfiles.git ~/.claude
```

Either way, you'll need to log into Claude Code on each machine —
the OAuth token regenerates and lives at `~/.claude/.credentials.json` (gitignored).

## General response preferences

`CLAUDE.md` and `AGENTS.md` share the same response rules: simple Georgia/Times typography on a light page, clear prose, and meaningful diagrams with explanations. These files contain reusable guidance only; keep project-specific knowledge in each project's own instructions.

`setup.sh` installs the Claude Code files, including `CLAUDE.md` at `~/.claude/CLAUDE.md`. To apply the Codex counterpart globally, merge or copy this repository's `AGENTS.md` into `~/.codex/AGENTS.md`, preserving any existing guidance first. If Codex uses a custom home directory, use that directory instead. The setup script does not install Codex files automatically.

## Optional: enable the JIRA-close hook

`hooks/jira-close-on-worktree-remove.sh` fires when an `MLT-XXX`-style worktree is
removed and asks Claude to mark the matching JIRA ticket Done via the
`atlassian` MCP. It's a no-op until you set:

```bash
# ~/.bashrc or ~/.zshrc
export JIRA_TICKET_PREFIX="XXX"                 # e.g. MLT, ENG, INFRA
export JIRA_CLOUD_ID="00000000-0000-0000-0000-000000000000"
export JIRA_DONE_TRANSITION_ID=31               # optional (default 31)
```

Look up `JIRA_CLOUD_ID` via `mcp__atlassian__getAccessibleAtlassianResources`.

## Updating

This repo IS the source of truth. Edit files in place, commit, push.

```bash
cd ~/.claude   # or wherever you cloned it
git add <files>
git commit -m "..."
git push
```

On other machines: `git -C ~/.claude pull`.

## HTML response port

Always serve HTML responses on port **8081**. The global instructions, HTML
response skill, server, and startup script use this port. If an existing viewer
already serves 8081, reuse its static serving directory and verify the response
URL instead of replacing the service or choosing another port.


## Review-sized pull requests

The limits in `AGENTS.md` and `CLAUDE.md` are local defaults, not an industry standard.
Sources: [Google](https://google.github.io/eng-practices/review/developer/small-cls.html), [GitHub](https://docs.github.com/en/pull-requests/concepts/helping-others-review-your-changes), [SmartBear](https://smartbear.com/learn/code-review/best-practices-for-peer-code-review/).
## Codex HTML response guardrail

Install `AGENTS.md` as `~/.codex/AGENTS.md` (merge existing guidance),
copy `skills/html-response/` to `~/.codex/skills/html-response/`, and install
`hooks/codex-html-response.py` as `~/.codex/hooks/html-response.py`.
Merge `hooks/codex-html-response.json` into `~/.codex/hooks.json`, preserving
existing events. Open `/hooks` in Codex to review and trust the three hooks.
New or changed hook definitions are skipped until trusted.

The hooks remind on `SessionStart` and `UserPromptSubmit`, and check local HTML
delivery on `Stop`. One correction is requested before retries stop to avoid a
loop. Visual correctness and remote browser access require separate checks.
Pages use Georgia/Times, 19px text, 1.7 line spacing, a light background, and
inline diagrams. Runtime pages live outside the repository at
`/tmp/agent-html-response-<uid>/responses/`; the viewer always uses localhost port 8081. If an existing static viewer
already owns that port, record its verified absolute serving directory in
`/tmp/agent-html-response-<uid>/publish-dir`. The starter publishes pages there
and verifies the latest page without replacing the existing service.

Run the focused hook checks with `python3 -m unittest discover -s tests`.

## Shared engineering rules

`CLAUDE.md` and `AGENTS.md` contain the same Software engineering discipline
section. Keep it identical when updating either file. Merge that section into
the installed `~/.claude/CLAUDE.md` and `~/.codex/AGENTS.md`, preserving local
guidance; these may be separate copies rather than symlinks. Verify all four
sections match, and start fresh sessions to check instruction loading. Markdown
rules guide behavior; project CI and code review provide separate checks.
