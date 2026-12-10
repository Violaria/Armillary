# Escapement composition example

Built into Runtime and both Hosts; no workflow process or extra deployment.
Import this catalog after the capabilities/workflows examples. Existing research
and escapement revisions remain unchanged. `escapementBatch@1` pins `research`,
`reusable` and `batch` aliases. `batch` maps up to four research requests, each
through a subflow; its output preserves order and contains artifact references.
The maximum expansion is 17 nodes including containers, and all leaves share two
concurrency slots. Definitions, capability bindings and node implementation
identities are included in approval.

```sh
python3 integration/importCapabilities.py --catalog integration/examples/workflowComposition/catalog.json
python3 integration/importCapabilities.py --local ~/.config/armillary/host.json --catalog integration/examples/workflowComposition/catalog.json
armillary workflow nodes
armillary session create --recipe escapementBatch --workspace project
```

Ask the Agent to call StartJob once with this input, then review the approval:

```json
{"kind":"escapement","input":{"workflow":"batch","input":[{"query":"What regulates a mechanical clock?","documents":["An escapement releases energy in intervals.","A bowl of apples."]},{"query":"What represents the celestial sphere?","documents":["An armillary sphere models celestial circles.","A cup of tea."]}]}}
```

Use `job SESSION JOB` to inspect stable paths such as `items/0/research/embed`.
Recover eligible failed/interrupted Jobs explicitly with `resume-workflow`;
committed items are reused, root deadlines and attempt limits remain in force.
