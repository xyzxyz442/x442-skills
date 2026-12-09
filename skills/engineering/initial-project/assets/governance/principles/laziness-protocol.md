# Laziness protocol

**Read when:** you refactor, weigh the size of a diff, or want to add an abstraction, a layer, or a flag. A flag that many functions must pass along counts.

## The rule

Do the least work that fixes the problem. A short diff is easier to review and to revert than a clever one.

1. Find where the decision is made. Make it once, there.
2. Hand the outcome to the rest of the code as a plain value. Do not let each caller decide again.
3. Compare your diff with the smallest diff that would work. If yours is longer, cut the extra.

## Example

Three functions each read a setting to see whether a feature is on. Read the setting once at the entry point and pass a boolean down. Do not add a configuration class for a single flag.

Source: Adapted from the `principle-laziness-protocol` skill of pstack (cursor/plugins, commit `eb55343ae3a4756eb49fee9367d1e870992414b4`, pstack 0.15.50), MIT, Copyright (c) 2026 Lauren Tan. The licence text is in `LICENSE-pstack.txt` in this folder. The wording is restated in x442's own words, and the examples are new.
