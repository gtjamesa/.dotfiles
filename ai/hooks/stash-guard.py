#!/usr/bin/env python3
# PreToolUse hook (Bash): blocks git commands that change the stash list, which every
# worktree of a repo shares. Parses the shell so that quoted text, comments and heredoc
# bodies that only mention a stash pass. Anything it can't parse passes.
import os
import sys

CHANGES = {'push', 'save', 'pop', 'drop', 'clear', 'branch', 'store', 'import'}
GIT_VALUE_OPTIONS = {'-C', '-c', '--git-dir', '--work-tree', '--namespace', '--super-prefix', '--config-env',
                     '--attr-source'}
SHELLS = {'sh', 'bash', 'zsh', 'dash', 'ash', 'ksh'}
KEYWORDS = {'{', '!', 'if', 'then', 'elif', 'else', 'while', 'until', 'do', 'coproc'}
# Commands that run another command given in their own arguments.
LAUNCHERS = {'sudo', 'doas', 'env', 'command', 'builtin', 'exec', 'noglob', 'nocorrect', 'nohup', 'time', 'timeout',
             'nice', 'ionice', 'setsid', 'stdbuf', 'flock', 'xargs', 'parallel', 'find', 'fd', 'docker',
             'docker-compose', 'podman', 'kubectl'}
SUBSTITUTED = '$()'


class Command(list):
    """The words of one simple command, quotes removed, and the heredoc or here-string it reads."""
    stdin = ''


def substitution(s, i, out):
    """Parse the $(...) or `...` at s[i]; return the index after it."""
    if s[i] == '$':
        return parse(s, i + 2, out, ')')
    m = BACKTICKS.match(s, i)
    if not m:
        raise ValueError('unterminated backtick')
    parse(re.sub(r'\\([`$\\])', r'\1', m.group(1)), 0, out)
    return m.end()


def expand(s, i, out, close):
    """Read double-quoted text up to `close` (None: the end of s); return it and the index after it."""
    text = []
    while i < len(s):
        c = s[i]
        if c == close:
            return ''.join(text), i + 1
        if c == '\\':
            n = s[i + 1:i + 2]
            text.append('' if n == '\n' else n if n and n in '"\\$`' else c + n)
            i += 2
        elif c == '`' or s.startswith('$(', i):
            i = substitution(s, i, out)
            text.append(SUBSTITUTED)
        else:
            m = QUOTED_RUN.match(s, i)
            text.append(m.group())
            i = m.end()
    if close:
        raise ValueError('unterminated quote')
    return ''.join(text), i


def parse(s, i, out, close=None):
    """Append every command in s[i:], nested ones too, to out; return the index after `close`."""
    cmd, word, quoted, redirect = Command(), None, False, None
    heredocs, depth, cases = [], 0, 0

    def end_word():
        nonlocal word, quoted, redirect
        if word is None:
            return
        text = ''.join(word)
        if redirect is None:
            cmd.append(text)
        elif redirect == '<<<':
            cmd.stdin = text
        elif redirect in ('<<', '<<-'):
            tabs = r'\t*' if redirect == '<<-' else ''
            end = re.compile(rf'^{tabs}{re.escape(text)}$', re.M)
            # No closing line means `<<` is an arithmetic shift.
            if end.search(s, i):
                heredocs.append((cmd, end, quoted))
        word, quoted, redirect = None, False, None

    def end_command():
        nonlocal cmd, cases
        end_word()
        if cmd:
            out.append(cmd)
            cases += (cmd[0] == 'case') - (cmd[0] == 'esac')
        cmd = Command()

    def add(text):
        nonlocal word
        word = (word or []) + [text]

    while i < len(s):
        c = s[i]
        m = REDIRECT.match(s, i)
        if c in ' \t\r':
            end_word()
            i += 1
        elif c == '\\':
            if s[i + 1:i + 2] != '\n':
                add(s[i + 1:i + 2])
                quoted = True
            i += 2
        elif c == "'":
            end = s.index("'", i + 1)
            add(s[i + 1:end])
            quoted, i = True, end + 1
        elif c == '"':
            text, i = expand(s, i + 1, out, '"')
            add(text)
            quoted = True
        elif ansi := ANSI_C.match(s, i):
            add(re.sub(r'\\(.)', lambda e: {'n': '\n', 't': '\t'}.get(e.group(1), e.group(1)), ansi.group(1)))
            quoted, i = True, ansi.end()
        elif c == '`' or s.startswith('$(', i):
            i = substitution(s, i, out)
            add(SUBSTITUTED)
        elif s.startswith(('<(', '>('), i):
            i = parse(s, i + 2, out, ')')
            add(SUBSTITUTED)
        elif c == '#' and word is None:
            end = s.find('\n', i)
            i = len(s) if end < 0 else end
        elif m:
            if word and not quoted and ''.join(word).isdigit():
                word = None
            end_word()
            redirect, i = m.group(), m.end()
        elif c == '\n':
            end_command()
            i += 1
            for reader, end, literal in heredocs:
                found = end.search(s, i)
                if not found:
                    raise ValueError('unterminated heredoc')
                body = s[i:found.start()]
                reader.stdin = body if literal else expand(body, 0, out, None)[0]
                i = found.end() + 1
            heredocs.clear()
        elif c in ';|&':
            end_command()
            i += 1
        elif c == '(':
            if word and word[-1].endswith('='):
                # Array elements are data: a leading word keeps them from reading as a command.
                cmd.insert(0, 'array')
                end_word()
            else:
                end_command()
            depth += 1
            i += 1
        elif c == ')':
            end_command()
            i += 1
            if depth:
                depth -= 1
            elif close and not cases:
                return i
        else:
            run = PLAIN_RUN.match(s, i)
            add(run.group() if run else c)
            i = run.end() if run else i + 1
    if close:
        raise ValueError('unterminated substitution')
    end_command()
    return i


def shell_script(args, stdin):
    """The script a shell runs: its -c argument, or stdin when it is given no file."""
    inline = skip = False
    for a in args:
        if skip:
            skip = False
        elif a[:1] in ('-', '+'):
            if not a.startswith('--'):
                inline = inline or 'c' in a
                if 's' in a and not inline:
                    return stdin
            skip = a in ('--rcfile', '--init-file') or (not a.startswith('--') and a[-1] in 'oO')
        else:
            return a if inline else ''
    return stdin


def changes_stash(args):
    """Whether `git <args>` changes the stash list."""
    i = 0
    while i < len(args) and args[i].startswith('-'):
        if args[i] in ('-h', '--help'):
            return False
        i += 2 if args[i] in GIT_VALUE_OPTIONS else 1
    if args[i:i + 1] != ['stash']:
        return False
    rest = args[i + 1:]
    options = rest[:rest.index('--')] if '--' in rest else rest
    if '-h' in options or '--help' in options:
        return False
    return not rest or rest[0].startswith('-') or rest[0] in CHANGES


def find(script):
    """The first command in script that changes the stash list, or None."""
    if 'stash' not in script:
        return None
    commands = []
    parse(script, 0, commands)
    for cmd in commands:
        argv = list(cmd)
        while argv and (argv[0] in KEYWORDS or ASSIGNMENT.match(argv[0])):
            argv.pop(0)
        if argv[-1:] == ['}']:
            argv.pop()
        if not argv:
            continue
        if argv[0] == 'eval':
            if hit := find(' '.join(argv[1:])):
                return hit
            continue
        for j in range(len(argv) if os.path.basename(argv[0]) in LAUNCHERS else 1):
            name = os.path.basename(argv[j])
            if name == 'git' and changes_stash(argv[j + 1:]):
                return ' '.join(argv[j:])
            if name in SHELLS and (hit := find(shell_script(argv[j + 1:], cmd.stdin))):
                return hit
    return None


def main():
    raw = sys.stdin.buffer.read()
    if b'git' not in raw or b'stash' not in raw:
        return 0

    # Loaded here to keep the early exit above cheap.
    global re, ASSIGNMENT, BACKTICKS, ANSI_C, REDIRECT, QUOTED_RUN, PLAIN_RUN
    import json
    import re
    ASSIGNMENT = re.compile(r'\w+\+?=')
    BACKTICKS = re.compile(r'`((?:[^`\\]|\\.)*)`', re.S)
    ANSI_C = re.compile(r"\$'((?:[^'\\]|\\.)*)'", re.S)
    REDIRECT = re.compile(r'&>>?|<<<|<<-?|<>|[<>]&|>>|>\||[<>]')
    QUOTED_RUN = re.compile(r'[$]|[^"\\`$]+|"')
    PLAIN_RUN = re.compile(r'[\w./:=@%+,~-]+')

    hit = find(json.loads(raw).get('tool_input', {}).get('command', ''))
    if not hit:
        return 0
    print(
        f'stash-guard: blocked `{hit[:100]}`. All worktrees of a repo share one stash list, so this can take or bury '
        "someone else's entry.\n"
        'To see a test fail without the fix: copy the fixed file to the scratchpad, '
        '`git show origin/<base>:<file> > <file>`, run the test, then copy the fixed file back.\n'
        'If the work really needs a stash, ask the user to run it.',
        file=sys.stderr,
    )
    return 2


if __name__ == '__main__':
    try:
        code = main()
    except Exception:
        code = 0
    sys.exit(code)
