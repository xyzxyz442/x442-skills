# Prove it works

**Read when:** you finish a task and are about to report that it is done.

## The rule

Look at the thing itself. Run the feature, read the real value, or read the diff. Signs that point at the thing do not count. A passing build, a file timestamp, a cached result, and your own memory of the change are signs of that kind.

1. Run the check against the real artifact.
2. If the check fails, doubt the check first. A wrong command or a stale cache fails as often as the code does.
3. Turn the check into a script when you can. A script that you rerun is stronger than one look.
4. Show the output to the person. Commit the script only when someone must audit it later.

## Example

You changed a parser. A clean build is not enough. Feed the parser one real input and read what it returns.

Source: Adapted from the `principle-prove-it-works` skill of pstack (cursor/plugins, commit `eb55343ae3a4756eb49fee9367d1e870992414b4`, pstack 0.15.50), MIT, Copyright (c) 2026 Lauren Tan. The licence text is in `LICENSE-pstack.txt` in this folder. The wording is restated in x442's own words, and the examples are new.
