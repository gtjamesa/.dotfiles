"""Run with: uv run --with pytest pytest tests"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).parent.parent / "ai/hooks/stash-guard.py"

DENY = [
    # subcommands
    "git stash",
    "git stash -q -- file",
    "git stash -u",
    "git stash -- -h",
    "git stash push a.php -q",
    "git stash save wip",
    "git stash pop -q",
    "git stash drop stash@{1}",
    "git stash clear",
    "git stash branch b",
    "git stash store abc123",
    "git stash import abc123",
    # global options, path, env
    "git -C dir stash",
    "git -C 'a dir' stash pop",
    'git -C "$(git rev-parse --show-toplevel)" stash pop',
    "git -c k=v stash",
    "git --no-pager stash",
    "git --git-dir=.git --work-tree . stash pop",
    "/usr/bin/git stash",
    "\\git stash",
    "FOO=1 BAR='a b' git stash",
    "env FOO=1 git stash",
    "sudo -u james git stash",
    "timeout 5 git stash pop",
    # compounds
    "git stash push a.php -q ; git stash pop -q",
    "git stash list; git stash pop",
    "true && git stash",
    "false || git stash pop",
    "ls | git stash",
    "sleep 1 & git stash",
    "ls\ngit stash pop\nls",
    "git \\\n  stash pop",
    "git stash>/dev/null",
    "git stash 2>&1 | tail -1",
    "git stash &>/dev/null",
    "if git stash; then ls; fi",
    "for f in a b; do git stash push $f; done",
    "f() { git stash pop; }; f",
    "{ git stash }",
    "! git stash",
    "case x in a) git stash;; esac",
    "git stash list | cut -d: -f1 | xargs -n1 git stash drop",
    "ls # don't\ngit stash pop",
    "echo $((1<<2))\ngit stash pop",
    "echo ${x##*/} ${#y} && git stash",
    # nesting
    "(cd x && git stash)",
    "x=$(git stash)",
    'echo "a $(git stash pop) b"',
    "echo `git stash pop`",
    'echo "`git stash pop`"',
    "diff <(git stash pop) b",
    "echo $(case x in a) ls;; esac; git stash)",
    "bash -c 'git stash pop'",
    "sh -c \"cd x && git stash\"",
    "zsh -lc 'git stash'",
    "bash -eo pipefail -c 'git stash pop'",
    "bash -c \"bash -c 'git stash pop'\"",
    "bash -c $'ls\\ngit stash pop'",
    "eval 'git stash pop'",
    "docker compose exec app git stash",
    "docker compose exec -w /var/www -e A=1 app git stash pop",
    "docker-compose exec app bash -lc 'cd x && git stash pop'",
    # heredocs
    "bash <<'EOF'\ngit stash pop\nEOF",
    "bash -s <<EOF\ngit stash pop\nEOF",
    "bash <<< 'git stash pop'",
    "cat <<EOF\n$(git stash pop)\nEOF",
    "cat <<'EOF' > f\nit's text\nEOF\ngit stash pop",
    "cat <<-EOF\n\tdon't (\n\tEOF\ngit stash pop",
    "git commit -m \"$(cat <<'EOF'\ndon't :)\nEOF\n)\" && git stash pop",
]

ALLOW = [
    # subcommands
    "git stash list",
    "git stash list 2>/dev/null | head",
    "git stash show -p stash@{0}",
    "git stash create",
    "git stash apply",
    "git -C dir stash list",
    "git stash --help",
    "git stash -h",
    "git stash pop --help",
    "git help stash",
    "git --help stash",
    "docker compose exec app git stash list",
    "bash -c 'git stash list'",
    # mentions
    "git status",
    "ls",
    "rg stash .git",
    "grep 'git stash' file",
    "grep -rn \"git stash pop\" .",
    "echo \"git stash\"",
    "echo git stash pop",
    "echo 'a; git stash pop'",
    "git commit -m \"fix: no more git stash pop; git stash drop\"",
    "git commit -m 'a\ngit stash pop\nb'",
    "git commit -m \"$(cat <<'EOF'\nfix: don't run\n\ngit stash pop\n`git stash drop` $(git stash)\nEOF\n)\"",
    "cat > f.md <<'EOF'\ngit stash pop\nEOF",
    "cat > f.md <<EOF\ngit stash pop\n\\$(git stash)\nEOF",
    "cat > f.md <<\\EOF\n$(git stash pop)\nEOF",
    "python3 - <<'EOF'\nrun('git stash pop')\nEOF",
    "ls # git stash pop",
    "ls # a; git stash pop",
    "git log --grep='stash pop'",
    "git log --grep stash",
    "git show HEAD:stash",
    "git checkout stash",
    "git diff -- stash pop",
    "git add stash && git commit -m pop",
    "gh pr create --title 'git stash' --body \"git stash pop\"",
    "for c in git stash; do echo $c; done",
    "a=(git stash pop)",
    "cat git-stash.md; ls git stash",
    # fail open
    "git stash 'unterminated",
    "echo $(git stash",
]


def run(stdin):
    return subprocess.run([sys.executable, str(HOOK)], input=stdin, capture_output=True, text=True, timeout=10)


def event(command):
    return json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})


@pytest.mark.parametrize("command", DENY)
def test_denies(command):
    result = run(event(command))
    assert result.returncode == 2
    assert result.stderr.startswith("stash-guard: blocked")


@pytest.mark.parametrize("command", ALLOW)
def test_allows(command):
    result = run(event(command))
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


@pytest.mark.parametrize("stdin", [
    "",
    "git stash not json",
    '["git stash"]',
    '{"tool_input": {"command": null, "description": "git stash"}}',
    '{"tool_input": {"description": "git stash"}}',
])
def test_fails_open_on_bad_input(stdin):
    assert run(stdin).returncode == 0
