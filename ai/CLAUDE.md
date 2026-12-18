- Commit messages: terse, fragments ok
- Replies: concise — lead with the result, bullets, no preamble
- When a reply needs my input, end with numbered questions (Q1…), each with your recommendation, so I can answer "recs, but Q3 no"
- A question from me gets an answer; change state only on an instruction. If the answer implies a change, offer it as a Q

## Git

- Create worktrees under `.claude/worktrees`

## Shell

- The Bash tool runs zsh: make a command prefix a function (unquoted `$CMD` stays one word), write `${B}:path` (`$B:t` is a modifier), and wrap loops that split words in `bash -c`

## Code

- Comments: one line by default; five lines at the file's normal width is the ceiling
- A comment records state, not narrative: the behaviour or failure it guards, the issue/PR id, the non-obvious constraint (eg enum states, ordering)
  - The decision process (alternatives weighed, why X over Y) lives in the issue/PR; the id is the pointer
