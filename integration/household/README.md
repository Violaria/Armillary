# Household integration

The Host registers sandbox workers through `Catalog.workers(directory)`. Use a private, immutable directory containing only `Worker.py`, `Contracts.py`, `Meals.py`, `Home.py`, and `Ledger.py`. The Host checks every digest. Use Python 3.12 with jsonschema and SQLite. Register the resulting Worker definitions before publishing `Catalog.skills()` and `Catalog.workflows()`. Bind the tools, workflows and inline skills only to the intended Recipe. Use the normal configuration API with optimistic revision checks.

For a new Household workspace initialize a private `Household.sqlite3` with `Ledger.Schema` and `Home.Schema` once, before granting access. Retain one authoritative journal and use stable local receipt references. Keep contact details, addresses, full platform identifiers and credentials out of the journal. The workspace is mounted read-only for private queries, writable for updates and absent for pure planning. Restrict any other tools and agents that can write this workspace. Require Host approval for external receipt imports, refunds, feedback and plan changes.

## Interfaces

- `MealPlan` takes Timing, Items and Avoid. Canonicalize Dish separately from Merchant, Variant and Ingredients. The seven-day window includes the requested day. Ranking uses numeric feedback when available. Check free-text corrections and current exclusions before final selection. Paid meals are a conservative rotation history and do not establish consumption. Monthly net uses the actual payment and refund months in Shanghai. Food includes delivery, restaurant and milk. Water and electricity are separate.
- `ReturnHome` calculates a proposed schedule. Read `HomeStatus`, then call `HomeReschedule` with Expected matching the current revision and a confirmed Plan within 24 hours. Omit Plan to cancel. Each change supersedes all older wakeups. Remove obsolete timers with CronDelete. Use only returned future CronRequest values for bound devices. CronCreate requires approval. Check every receipt and report missing timers. A persistent Session timer requires Session recovery after a Host restart.
- `HomeWake` checks the originating Session, revision and time, then claims a device once. The operator's read-only `household-home/Bindings.json` maps HomeAC, WaterHeater and ElectricBlanket to matching Program names, RemoteReady, TimedOff and Modes. HomeAC also needs a trusted RoomC reading and SampleAt in Unix seconds within five minutes. Device commands are a separate integration. No command runs from this package. A future executor must recheck the current version, ticket, validity, device safeguards and command receipt before acting.
- Run `python3 -I -B /absolute/path/to/Worker.py Mcp` as an authorized local stdio subprocess. Only pure tools are advertised. The MCP interface cannot create schedules, control a phone, dispatch payments or retrieve Household state. No public listener is required.

## Existing deployments

Before switching, check any outstanding submissions in the original application. Withdraw obsolete worker grants and retire the local provider. Keep existing records intact. Phone control belongs to the mobile connection. This module has no access to a phone.

## Verification

Run `python3 -B integration/household/TestHousehold.py`. The test suite uses a temporary database. Test timer and receipt values never belong in a live profile.
