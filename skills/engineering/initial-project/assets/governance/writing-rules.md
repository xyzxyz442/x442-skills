# Writing rules

These rules keep instructions, plans, and docs easy to read for people and for agents. They
follow the spirit of ASD-STE100 Simplified Technical English, at about 80 percent. Apply them to
every document you write or edit. Tier 0 of `check-skill` enforces rules 1 and 5 by machine.

## The rules

1. Keep sentences short. Use at most 25 words in a description and at most 20 in an ordered-list step.
2. Write one idea in each sentence. Split a sentence that the reader must read twice.
3. Use one term for one concept. Define the term once. Do not swap in a synonym later.
4. Use the active voice. Name who or what acts, unless that is unknown or does not matter.
5. Use plain words. Write `use`, not `utilize`. Write `to`, not `in order to`. The banned list lives in `check-skill`.
6. Use simple tenses. Prefer the present tense, and the simple past for what already happened.
7. Do not use phrasal verbs or idioms. Write "start", not "kick off". Write "remove", not "take out".
8. Keep articles and connectors, such as "the", "a", "because", and "so". Short does not mean telegraphic.
9. Keep a needed qualifier, such as "usually", "if X", or "at most". Simple words must not make a claim less exact.
10. Leave code, identifiers, and quoted errors exactly as they are. Do not simplify them.

## Check a draft

1. Count the words in the longest sentence. Cut it if it passes the limit in rule 1.
2. Find each term that names a concept. Make sure the draft uses one term per concept.
3. Find each passive verb. Rewrite it with the actor as the subject.
4. Find each idiom or phrasal verb. Replace it with a plain verb.
5. Read the draft once more. Restore any article or qualifier that you cut by mistake.

## Example

Before:

> In order to facilitate the onboarding of new contributors, the setup script gets run by the installer prior to the first commit.

After:

> The installer runs the setup script before the first commit. This helps new contributors start.

The first version uses a passive verb and three banned words. The second version uses two short sentences and an active verb.

Source: written for x442 from the "Explanations" convention. The wording is original. Simplified Technical English is a specification of the ASD, and this file does not copy it.
