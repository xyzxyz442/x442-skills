# The AFK mode of a retro

In this mode no person is present. `x442-run-afk` runs the evidence script, starts one session and
gives it the digest. The session returns one JSON answer. The runner checks the answer, writes the
record and files the picks. One defect in the answer voids the whole retro, so read the rules below.

## What you get

- The **digest**: the `--json` output of `retro-evidence.py`, with `items` and `predictions`.
- The **slots**: how many handoffs you may pick. It can be 0. Then every class has the pick `none`.
- The **frozen paths**: the files that an AFK session must not change in this repository.

You can read the repository. You cannot ask a question, edit a file or write to the board.

## First, score the predictions

Give each entry of `predictions` one score. The script knows three of the four words.

| Word         | Who gives it | Meaning                                                      |
| ------------ | ------------ | ------------------------------------------------------------ |
| `held`       | The script   | The time is over. Keep the word when no item shows a failure |
| `too early`  | The script   | The fix is done, and its time is not over                    |
| `not merged` | The script   | The fix is not done on this board                            |
| `failed`     | You          | The same mistake came back after the fix was done            |

Copy the word of the digest, or change it to `failed`. For `failed`, all of these must be true:

- The `fix_status` of the prediction is `done`.
- `evidence` names one key of the digest, and that item has a date after `fix_done`.
- That key is in a class, because the mistake needs a new fix.
- The level of that class is higher than the level that failed. After `structure`, use `structure`.

## Then find the classes

Follow Steps 2 to 5 of `SKILL.md`. Rank the classes by how often they happened. Pick from the top,
up to the number of slots. A text pick becomes a handoff too, because an AFK retro applies no change.

A class with a key of a prediction whose fix is `open` or `blocked` gets the pick `none`. That fix is
still on the board, and a second one would do the same work.

- `build` means that a later session of the run builds the handoff.
- `file` means that the handoff waits for the owner. Use it when the change needs a frozen path, or
  a decision that only the owner can make.
- `none` means that you propose the class and pick nothing. Say why in `why_not`.

**No class is a valid result.** Return an empty `classes` list, and put the items on the watch list.

## The answer

`retro_record.py schema` prints the exact shape. Every field is required, and no other field is allowed.

- `scores`: one entry for each open prediction. `evidence` is `""` for every word but `failed`.
- `classes[].name`: the cause in a few words, never the symptom and never a person.
- `classes[].keys`: digest keys from two or more docs or commits. A key stands in one place only, in
  one class or in `watch`.
- `classes[].level`: `structure`, `check`, `hook`, `test` or `text`, the highest first.
- `classes[].skipped`: why each higher level does not work.
- `classes[].proposal`: the change and the reason. It is never empty.
- `classes[].fails_on`: for `check`, `hook` and `test`, the key of the class that the new check must
  fail on. For the other two levels it can be `""`.
- `classes[].why_not`: the reason for the pick `none`, else `""`.
- `classes[].handoff`: `null` for `none`. Else it has an `id`, a `title`, a `context`, a `where` list and
  a `verify` list, and none of them is empty.
  - `id` is lowercase kebab-case, does not end in `-handoff`, and no other pick has it.
  - Each `path` in `where` is relative to the repository, and has no `..`.
  - Each `name` in `verify` is lowercase kebab-case and unique in the handoff. `how` says how to check it.
- `classes[].prediction`: `null` for `none`. Else `what` says what stops happening, in words that a later
  digest can disprove. `days` is a whole number from 7 to 180, and 30 is a good default. The clock
  starts when the fix is done.
- `watch`: each other item, with the reason. An item that you leave out goes there too, and the record
  says that nobody judged it.

Free text is stored as one line. A key that you cite in free text is not counted as evidence.

## The record

`retro_record.py render` writes the record from the answer. The session never writes it. These two
lines carry a prediction from one retro to the next:

```text
- prediction:RECORD:N — by YYYY-MM-DD — fix HANDOFF-ID — level LEVEL — keys KEY1, KEY2 — CLASS — WHAT
- prediction:RECORD:N — WORD — REASON
```

The first stands under `## Predictions` of the retro that made the pick. The second stands under
`## Scores` of a later one. The words `held` and `failed` close the prediction.
