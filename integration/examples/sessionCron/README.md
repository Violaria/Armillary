# Session schedules

Merge `hostPatch.json` into the remote server configuration or embedded Host
configuration. For model calls, publish a new recipe revision allowing
`CronCreate`, `CronList`, `CronDelete`, with `CronCreate` in `requireApproval`.
Existing Sessions retain their original recipe and tool descriptors.

Operator commands use the same Session-owned Store contract:

```sh
armillary cron create SESSION --file request.json
armillary cron list SESSION
armillary cron get SESSION TASK
armillary cron fires SESSION TASK
armillary cron delete SESSION TASK
armillary cron decide SESSION TASK run
armillary cron decide SESSION TASK skip
armillary cron pending SESSION
armillary cron retry SESSION
```

`run` and `skip` only review missed durable one-shots. Creation retries use the
persisted original key/request. Local creation and model-created timers keep the
foreground Host alive after the initiating Run completes. Ctrl-C exits that Host;
there is no implicit local daemon. Host restart stops ephemeral schedules and
pauses durable owners. Resume that original Session to continue; overdue durable
one-shots require review. Delete stops future fires but retains accepted inputs.

In the terminal, `/crons` opens the list; `/cron-create JSON`, `/cron TASK`,
`/cron-delete TASK`, `/cron-decide TASK run|skip`, `/cron-fires TASK [before]` and
`/retry-cron` manage it. The browser provides the same operations in the Session's
schedule panel. Notifications show their task origin and cannot be restored into
human drafts. Service triggers create separate Sessions and remain independent.
