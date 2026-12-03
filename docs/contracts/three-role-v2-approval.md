# Three-role v2 contract agreement

The exact contract is jointly approved. Historical filenames and the PROPOSED labels inside the pinned files identify the review artefacts; the approval recorded here and in issue #43 supersedes their earlier agreement status. No payload field or example is changed by this note.

- Approved source: `566e5c5968974b79bfb461d6701e357f5834f17e`, merged as `9de52eaa3fd5c98ed1bacd8ebd01a89e3a282ea4`.
- [Jayden agreement](https://github.com/jm989/co3219-coursework/issues/43#issuecomment-7390682885).
- [Siji exact agreement](https://github.com/jm989/co3219-coursework/issues/43#issuecomment-7390824019), 3 December 2026 at 20:10:11 UTC; #43 closed.

| Approved file | SHA256 |
| --- | --- |
| `docs/contracts/three-role-v2-proposed.json` | `a18a81dcddcda09de15479fe2156243290b16979297343361fc499be93d0f41f` |
| `docs/proposals/three-role-v2-wire.md` | `d1d1d41b12290f453f0f4a2213e29d246e8e901efeac53f281d5090d3870a759` |

Jayden owns backend API, migration and durable coordinator implementation in #51. Siji owns the worker/client and state-volume adaptation in #13. Implementations consume the same agreed fixtures; changes to their public contract need joint agreement.

Agreement permits independent implementation and local tests. It is not evidence of implemented, deployed or live-validated v2 behaviour. Shared migrations, image import, API/coordinator/worker rollout and real v2 submissions need a later coordinated operator window. Keep deployed v1 available until both sides pass integration and the rollout is explicitly ready.

The agreed generation-start worker intent is client-durable before the first POST; server grants remain one-shot. Deadline decisions use a fresh server clock after both commit locks. The maximum call budget assumes compliant workers and disabled inference retries, not independent observation of an untrusted worker’s model calls.


## Joint error-precedence clarification

On 3 December 2026 Jayden relayed Siji's agreement in this Codex chat: a repeated consumed generation-start request returns `generation_already_started` while the lease is valid, `lease_expired` after lease expiry, and `round_expired` at/after the round deadline. Deadline validation takes precedence over lease expiry. Every case denies a second dispatch grant. This clarifies the post-expiry error precedence in the pinned wording; the approved fixture files remain byte-identical. Local regression tests cover the latter two denials, one persisted start and unchanged canonical content.
