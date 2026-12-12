# Escapement Agent nodes

The existing Runtime embeds the Agent loop and read-only tool nodes in both
Hosts. This catalog uses the installed `esmeralda@1` binding; the reviewer alias
can point to a separate instance in a future recipe revision without changing
workflow code. All prompts live in published configuration.

```sh
python3 integration/importCapabilities.py --catalog integration/examples/workflowAgents/catalog.json
python3 integration/importCapabilities.py --server http://127.0.0.1:8642 --keyFile /path/to/key --catalog integration/examples/workflowAgents/catalog.json
armillary Session Create --Recipe escapementAgent --Workspace project
```

Ask the Agent to call StartJob once with the following arguments, then review
and approve its complete pinned plan:

```json
{"Kind":"Escapement","Input":{"Workflow":"review","Input":{"Path":"README.md","Task":"Read README.md with Read. Briefly describe the project and quote its first heading."}}}
```

`read` invokes Read directly; `review` runs a budgeted Agent with its own Read
allowlist. Its output contains a transcript artifact. The parent conversation
receives acceptance without adopting the node's internal dialogue.

```sh
armillary Job Get SESSION JOB
armillary Workflow Activity SESSION JOB review
armillary Workflow Activity SESSION JOB review --After CURSOR
armillary Artifact Export SESSION ARTIFACT --File transcript.json
```

In the terminal use `/activity JOB review` (n: next; r: refresh). In the browser
open Job → step → Node activity. Refresh starts at zero to see updated records;
the page's complete flag is not a Job completion flag. All three interfaces use
English, Chinese or Latin labels. Failed/interrupted eligible Jobs resume with
`resume-workflow SESSION JOB`; finished replies and results are reused and lost
sampling reservations remain charged. Tools needing individual approval or
causing effects cannot be selected by this stage's nodes.
