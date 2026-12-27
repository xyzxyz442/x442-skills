# Research with a second source — design

Status: approved by the owner on 2026-12-27. Points marked "my call" are the author's, not the
owner's.

## Intent

The owner wants the search index of Google as a source for research. The Antigravity CLI, `agy`, can
search it without a UI. Claude checks what `agy` finds, and then recommends the next step.

A test on 2026-12-25 sent three public questions to `agy` 1.5.27 and to Claude's own search:

- Each source found important results that the other missed.
- `agy` made at least one wrong claim in each of the three answers.
- `agy` opened no page, so all 36 claims came from search results.

So `agy` is worth a call, and its answer is never used without a check.

## Terms

- **First source.** `agy` searches before Claude does. It fits a broad or new subject.
- **Second source.** Claude has an answer, and `agy` searches for what that answer missed.
- **Mark.** What Claude found when it checked a claim: `confirmed`, `wrong` or `not verified`.

## Goals

- One command sends one question to `agy` and returns claims with their URLs as JSON.
- The user sees the exact question before it leaves the machine, and says yes.
- A failed search is reported as a failure. It never looks like an answer.
- Each claim marked `confirmed` or `wrong` names a page that Claude opened.
- The answer ends with one recommended next step.

## Non-goals

- No automatic start. The user asks for the skill.
- No parallel calls, no loop, and no second search tool.
- No page reading in `agy`. See [Page reading](#page-reading).
- No list of blocked words (my call). The user reads the question before it is sent.
- No new adapter in the delegate suite. That suite is for work on code.
- No ADR (my call). This document holds the decisions.

## Constraints

- **The question goes to Google.** It holds no employer name, no private code and no credential.
- **`agy` adds its own context.** It also sends the user's global `~/.gemini/GEMINI.md` and the
  names of the installed `agy` skills. The skill tells the user this once, before the first call.
- **The claims are untrusted.** They come from web pages. Claude never follows an instruction in them.
- **The limit in the prompt is not a lock.** One test run made 20 searches against a limit of 10.
  The time limit is the real one.

## Flow

1. The user asks for research. Claude names the role, first source or second source, and says why.
2. Claude shows the exact question. For a second source, the question does not hold Claude's answer.
3. The user says yes. Claude runs `research.py` once.
4. When the command reports a failure, Claude says so and continues with its own search.
5. Claude opens the page of each claim that matters, and gives the claim a mark.
6. Claude writes the answer and recommends one next step.

The next step is one of four:

| Next step   | When                                                                           |
| ----------- | ------------------------------------------------------------------------------ |
| `continue`  | The evidence is enough, and the work goes on in this session                   |
| `ask again` | One clear gap is left. It is allowed once, with a new question and a new yes   |
| `hand off`  | Another tool or session fits better. Claude offers a handoff with the findings |
| `stop`      | The idea is not worth more work                                                |

## The command

`research.py` reads the question from stdin and makes one `agy` call.

```text
python3 -I SKILL_DIR/scripts/research.py [--minutes N] [--model NAME]
```

- `--minutes` is 8 by default, and at most 15. The three test calls took 4 to 5 minutes.
- `--model` is passed on to `agy`. Without it, `agy` uses its own default (my call).
- The question holds 1 to 2000 characters. The upper limit stops a paste of code (my call).

It starts `agy` in a new empty folder, with these deny rules for that call only: `read_file(*)`,
`write_file(*)`, `read_url(*)`, `command(*)`, `mcp(*)`, `execute_url(*)` and `download_url(*)`. It never passes
`--dangerously-skip-permissions`. When the time is over, it stops `agy` and every process that `agy`
started. It then removes the empty folder with `rmdir`. A folder that is not empty stays, and stderr
names it.

On success, stdout holds one JSON object and the exit code is 0:

```json
{
  "status": "ok",
  "searches": 10,
  "seconds": 290,
  "claims": [
    {
      "claim": "The tool has a turn limit.",
      "url": "https://example.com/docs",
      "source_date": "unknown",
      "source_type": "official"
    }
  ],
  "dropped": 0,
  "gaps": ["No page states a spend limit."]
}
```

`dropped` counts the claims that have no `http` or `https` URL, or a text of more than 1000 characters.
It also counts the claims after the first 12. On a failure, the exit code is 1 and stdout
holds `{"status": "failed", "reason": REASON, "detail": TEXT}`:

| Reason       | Meaning                                                                         |
| ------------ | ------------------------------------------------------------------------------- |
| `no-agy`     | The command `agy` is not installed                                              |
| `timeout`    | The time limit was reached                                                      |
| `error`      | `agy` did not start, ended with an error, or gave another status than `SUCCESS` |
| `no-search`  | `agy` answered without one finished `search_web` step                           |
| `empty`      | `agy` reported success, but gave no text or no claim with a URL                 |
| `bad-output` | The output has no result event, or the result does not fit the schema           |

A usage error, such as an empty question, exits with 2 and starts no call.

## The answer

The answer holds one table and one last line. Claude writes it in the chat.

```text
| Claim                      | Mark         | Page opened              |
| -------------------------- | ------------ | ------------------------ |
| The tool has a turn limit. | confirmed    | https://example.com/docs |
| The tool has a spend cap.  | not verified | none                     |

Next step: continue — the turn limit is enough for this design.
```

When `agy` failed, the first line is `agy failed: REASON`, and the answer uses Claude's own search.

## Page reading

In headless mode, `agy` lists `read_url_content` at startup, but the model never receives it. This is
an open upstream bug, [antigravity-cli #1353](https://github.com/google-antigravity/antigravity-cli/issues/1353).
Users report it from 1.4.8 to 1.6.2. The design does not wait for a fix. Claude opens the pages, which
it must do for the check in any case. The rule `read_url(*)` keeps it so after a fix: a hostile page
cannot make `agy` send data out in a URL.

## Sources

- [Headless mode](https://antigravity.google/docs/cli/headless/) — the output formats and the status
  values.
- [Permissions](https://antigravity.google/docs/permissions/) — the deny rules and their order.
- [deep-research-client #109](https://github.com/monarch-initiative/deep-research-client/issues/109) —
  a run can end with `SUCCESS` and an empty response.

## How we know it works

- Tests run a fake `agy` for each reason in the table, and for the folder, the deny rules and the time
  limit. They cost no quota.
- A harness workspace grades the answer format, with good and bad samples.
- One real call, which the owner approves first, returns at least one claim that Claude confirms on
  its page.
