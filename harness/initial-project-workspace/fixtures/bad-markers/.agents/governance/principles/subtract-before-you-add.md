# Subtract before you add

**Read when:** you plan an addition, a refactor, or a rewrite, and the code you will build on has dead or redundant parts.

## The rule

Make the code simpler first. Then add the new part on that simpler base. Each change should leave the design a little smaller than it was, with the same or fewer ways in.

Before you build, ask these questions in order.

1. What can I delete that no one uses? Delete it in the first step of the plan.
2. What is the minimum that works? Reach it before you spend time on polish.
3. Does a real case need this guard or parser? If only an imagined case needs it, leave it out.
4. Does this file or note say anything new? If not, remove it instead of leaving a stub.
5. Can a prompt or template lose a line without losing meaning? Cut that line.

## Example

A new export feature needs one output format. Delete the two unused format hooks, then write the single export path.

Source: Adapted from the `principle-subtract-before-you-add` skill of pstack (cursor/plugins, commit `eb55343ae3a4756eb49fee9367d1e870992414b4`, pstack 0.15.50), MIT, Copyright (c) 2026 Lauren Tan. The licence text is in `LICENSE-pstack.txt` in this folder. The wording is restated in x442's own words, and the examples are new.
