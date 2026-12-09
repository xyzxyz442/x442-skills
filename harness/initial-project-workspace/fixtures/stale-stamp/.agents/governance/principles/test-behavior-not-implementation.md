# Test behavior, not implementation

**Read when:** you write a test, change a test, or decide whether to keep one.

## The rule

A good test describes what a caller of the code can see from outside. That means results, errors, state that the caller can read back, and messages sent to other systems. How the code reaches those results does not matter to the test.

Put two questions to each test.

1. Would the test fail if the behavior were wrong? Try a wrong result, a missing effect, or an effect that happens twice. A test that stays green proves nothing.
2. Would the test stay green if only the internals changed? Rename a helper or reorder the steps. A test that goes red is tied to the implementation.

Keep a test only if the answers are yes and yes. Fix or delete the rest.

## How to write one

- Treat what an outside service receives as behavior. Treat a call between your own helpers as a detail.
- Write the expected value by hand, from the requirement. A value that the tested code produced only repeats the code.
- For a failure, assert the error type that callers act on. The message text can change without notice.
- Back each claim that something never happens with a second case where it does happen. Then the test can fail.
- Enter through the public interface, and use one concrete input.

Source: Adapted from the `principle-test-behavior-not-implementation` skill of pstack (cursor/plugins, commit `eb55343ae3a4756eb49fee9367d1e870992414b4`, pstack 0.15.50), MIT, Copyright (c) 2026 Lauren Tan. The licence text is in `LICENSE-pstack.txt` in this folder. The wording is restated in x442's own words, and the examples are new.
