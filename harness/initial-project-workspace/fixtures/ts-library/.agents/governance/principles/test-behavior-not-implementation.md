# Test behavior, not implementation

**Read when:** you write a test, change a test, or decide whether to keep one.

## The rule

A good test describes what a caller of the code can see from outside. That means results, errors, state that the caller can read back, and messages sent to other systems. How the code reaches those results does not matter to the test.

Put two questions to each test.

1. Would the test fail if the behavior were wrong? Try a wrong result, a missing effect, or an effect that happens twice. A test that stays green proves nothing.
2. Would the test stay green if only the internals changed? Rename a helper or reorder the steps. A test that goes red is tied to the implementation.

Keep a test only if the answers are yes and yes. Fix or delete the rest.

## How to write one

- Call the public interface with a concrete input.
- Take the expected value from the requirement. Never compute it with the code that you test.
- Count a request to an outside service as behavior. Do not count a call to your own helper.
- When you assert that something never happens, add a second case where it does happen.
- Check the kind of error that callers handle. Do not match its wording.

Source: Adapted from the `principle-test-behavior-not-implementation` skill of pstack (cursor/plugins, commit `eb55343ae3a4756eb49fee9367d1e870992414b4`, pstack 0.15.50, `pstack/LICENSE`, MIT). Copyright (c) 2026 Lauren Tan. The text is restated in x442's own words, and the structure and examples are new.
