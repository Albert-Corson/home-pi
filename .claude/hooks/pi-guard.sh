#!/bin/bash
# Claude Code PreToolUse hook (Bash), registered in .claude/settings.json. Enforces CLAUDE.md's rules instead of
# relying on Claude remembering them:
# - a command that cuts a service on the Pi (reboot, poweroff, systemctl stop/restart/…, dashboard restart/
#   action/switch controls) asks the user first. Deploying with an install.sh is not caught: a requested
#   change's deploy needs no approval;
# - a git commit is refused while the repo's own git hooks (.githooks: secrets, change log) are not enabled.
cmd=$(jq -r '.tool_input.command // empty')

decide() {  # decision, reason
    jq -n --arg d "$1" --arg r "$2" \
        '{hookSpecificOutput: {hookEventName: "PreToolUse", permissionDecision: $d, permissionDecisionReason: $r}}'
    exit 0
}

if grep -qE 'ssh[^|;&]*pihole' <<< "$cmd" &&
   grep -qE '\b(reboot|poweroff|shutdown|halt)\b|systemctl[^;&|]*\b(stop|restart|try-restart|reload-or-restart|disable|kill|mask|isolate)\b|\brfkill\b|modprobe +-r|hciconfig[^;&|]* down' <<< "$cmd"; then
    decide ask "Service interruption on the Pi: CLAUDE.md requires the user's yes (what goes down, for how long)."
fi
if grep -qE 'curl[^;&|]*home\.local[^;&|]*/api/(restart|action|switch)\b|curl[^;&|]*/api/(restart|action|switch)\b[^;&|]*home\.local' <<< "$cmd"; then
    decide ask "home.local control that cuts a service: CLAUDE.md requires the user's yes."
fi
if grep -qE '(^|[;&|] *)git( -C [^ ]+)? commit\b' <<< "$cmd" &&
   [ "$(git -C "${CLAUDE_PROJECT_DIR:-.}" config core.hooksPath)" != .githooks ]; then
    decide deny "The repo's git hooks are off in this clone: run 'git config core.hooksPath .githooks' first."
fi
exit 0
