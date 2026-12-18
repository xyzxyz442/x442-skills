# Smell baseline

The standards axis of `x442-review-handoff` uses this list. It applies even when a repo documents
no standards. Two rules bind it:

- **A repo rule overrides.** A documented repo standard always wins. Where the standard allows
  something that a smell would flag, drop that smell.
- **Every smell is a judgement call.** Report it as "possible NAME", never as a hard violation.
  Skip anything that the repo's lint or test tooling already enforces.

Each line gives what the smell is, then how to fix it. Match each smell against the diff.

- **Mysterious Name** — a function, variable or type whose name does not say what it does or
  holds. Rename it. If no honest name comes, the design is unclear.
- **Duplicated Code** — the same logic appears in more than one hunk or file of the change.
  Extract the shared logic and call it from both places.
- **Feature Envy** — a method that uses another object's data more than its own. Move the method
  to the object that owns the data.
- **Data Clumps** — the same few fields or parameters travel together. Bundle them into one type
  and pass that type.
- **Primitive Obsession** — a plain number or string stands in for a domain concept. Give the
  concept its own small type.
- **Repeated Switches** — the same `switch` or `if` chain on one type recurs in the change.
  Replace the chains with polymorphism, or with one map that both places share.
- **Shotgun Surgery** — one logical change forces small edits in many files. Gather the parts
  that change together into one module.
- **Divergent Change** — one file is edited for several unrelated reasons. Split it so that each
  module changes for one reason.
- **Speculative Generality** — an abstraction, parameter or hook that serves a need the spec does
  not state. Delete it, and add it back when a real need appears.
- **Message Chains** — a long call chain such as `a.b().c().d()` that the caller should not know.
  Hide the walk behind one method on the first object.
- **Middle Man** — a class or function that mostly passes calls on. Remove it and call the real
  target directly.
- **Refused Bequest** — a subclass that ignores or overrides most of what it inherits. Drop the
  inheritance and use composition.

## Sources

Source: commit `61703f8f71d668e40369940cc95e0d758d02e67b` of mattpocock/skills, the `code-review` skill, MIT. The licence is in `LICENSE-mattpocock-skills.txt` in this folder. The wording is restated in x442's own words.
