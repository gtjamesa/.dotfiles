#!/usr/bin/env bash
# Claude Code Notification hook -> notify-send (Konsole gets no native popups).
# Also covers the PushNotification tool, which fires type `push_notification`;
# a PostToolUse hook on that tool would show every push twice.
# Always exits 0: a failed popup must not surface as a hook error.

jq -j '
  def esc: gsub("&"; "&amp;") | gsub("<"; "&lt;") | gsub(">"; "&gt;");
  (.message // empty) as $body
  | "Claude · \((.cwd // "") | split("/") | last // "")\u0000\($body | esc)\u0000"
' 2>/dev/null | xargs -0 -r notify-send -a "Claude Code" -- 2>/dev/null

exit 0
