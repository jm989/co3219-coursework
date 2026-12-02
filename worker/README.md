# Continuity worker

From the repository root, run the demo and tests with Python 3.10 or later.
Both use only the standard library and fixed model replies. They run offline.

```sh
python3 -B -m worker.demo
python3 -B -m unittest discover -s worker -v
```

The demo prints JSON with a proposal that has Ivo unlock the archive and an
`accept` review that explains how the continuation preserves the story's key
detail. The four tests cover the proposal-to-review flow, a `revise` verdict,
and invalid model output.

The handlers in [continuity.py](continuity.py) take the current story text and
a function that returns a model reply for a prompt. The review handler also
takes the proposed continuation. A malformed reply raises `ValueError`.
The proposal fields and the `accept` and `revise` verdicts are provisional
handler values.

## Questions to settle with Jayden

- Which HTTP methods and paths claim and submit each task type? What
  authentication, worker identity, and role metadata do they require?
- What do the claim request, proposal and review task responses, and empty
  queue response look like? Which task, story, version, proposal and claim
  identifiers should the worker carry through, and what story context does it
  receive?
- What are the required proposal and review submission fields, verdict values,
  success responses and error responses?
- When does a claim expire and how is it reclaimed? Which errors can the
  worker retry, how does submission deduplication work, and what does the API
  return for stale versions or lost claims?
- How should the worker report a failed task, such as a timeout or invalid
  model output, and when should it poll again after an empty claim?
