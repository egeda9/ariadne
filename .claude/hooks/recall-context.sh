#!/usr/bin/env bash
#
# UserPromptSubmit hook — look up this project's own history before the model
# starts answering, and hand it what turned up.
#
# The `recall` skill and the MCP tools both leave the decision to the model, so
# recall happens when it occurs to it. This runs every time, because the moment
# it is worth most is the moment the model does not yet know there *is* prior
# work — which is exactly when it has no reason to go looking.
#
# It calls the CLI, not MCP: a hook is a subprocess of the harness and has no
# MCP client. Both entry points drive the same SearchService, so the ranking is
# identical either way (see ARCHITECTURE.md → delivery mechanisms).
#
# Never blocks a prompt. Anything unexpected — Neo4j down, Ollama slow, nothing
# found — exits 0 silently. A memory that can stop you working is worse than no
# memory.
#
# Install it in any project by pointing that project's `.claude/settings.json`
# at this file (absolute path) under a `UserPromptSubmit` hook — see the README
# section "Automatic recall". The path below resolves itself, so one copy of
# this script serves every project on the machine.
#
# Tunable via env, or edit the defaults here:
#   GRAPHRAG_ORG              which organization to search  (default: default)
#   GRAPHRAG_RECALL_K         how many hits to inject       (default: 5)
#   GRAPHRAG_RECALL_MIN_CHARS skip prompts shorter than this (default: 25)
#   GRAPHRAG_RECALL_TIMEOUT   seconds before giving up      (default: 10)
set -uo pipefail

# Resolved from this script's own location, not hardcoded: the hook is meant to
# be pointed at from *other* projects' settings, where a path baked in by
# whoever installed it first would be wrong for everyone else.
GRAPHRAG_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ORG="${GRAPHRAG_ORG:-default}"
K="${GRAPHRAG_RECALL_K:-5}"
MIN_CHARS="${GRAPHRAG_RECALL_MIN_CHARS:-25}"
TIMEOUT="${GRAPHRAG_RECALL_TIMEOUT:-10}"

# `.prompt` is the documented field; the fallback costs nothing and means a
# renamed field degrades to "no recall" rather than to a broken turn.
prompt=$(jq -r '.prompt // .user_prompt // empty' 2>/dev/null) || exit 0

# "yes", "go on", "fix it" carry no searchable intent. Recalling on them buys
# noise at the price of a second on every turn.
[ "${#prompt}" -ge "$MIN_CHARS" ] || exit 0

hits=$(timeout "$TIMEOUT" "$GRAPHRAG_DIR/py" -m src.interfaces.cli \
         ask --org "$ORG" -k "$K" -- "$prompt" 2>/dev/null) || exit 0

# The CLI says "nothing found for: …" when it has nothing; injecting that would
# spend tokens telling the model there is nothing to say.
[ -n "$hits" ] || exit 0
case "$hits" in "nothing found for:"*) exit 0 ;; esac

jq -n --arg hits "$hits" '{
  hookSpecificOutput: {
    hookEventName: "UserPromptSubmit",
    additionalContext: (
      "Prior work from this project'"'"'s history (graphrag recall, best match first).\n"
      + "Scores are cosine similarity: >0.8 is a strong match, <0.7 is probably\n"
      + "coincidence. Use it if it is relevant and ignore it if it is not — this\n"
      + "was retrieved automatically, not because anyone judged it useful.\n\n"
      + $hits
    )
  }
}'
