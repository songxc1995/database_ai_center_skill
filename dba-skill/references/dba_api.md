# DBA API Reference — semantics and pitfalls

**This file deliberately does not list endpoints.** The platform exposes a self-describing
catalogue (`ai-endpoints`, 70+ read endpoints with summaries) plus a per-instance probe
catalogue (`probe-catalog`), and both stay current on their own. A hand-maintained endpoint
list cannot: this file previously covered 28 of 72 endpoints and none of the four added in
platform v3.32 — an agent sent here for "parameters and field semantics" was reading a stale
manual, which is exactly how wrong-but-confident answers get made.

So: **discover endpoints dynamically, read this file for what discovery cannot tell you.**

```text
ai-endpoints                 # what read endpoints exist, with descriptions
probe-catalog --instance-id  # what live drill-downs this instance supports
get <path> --param k=v       # call anything from the catalogue
```

Config and auth are in `SKILL.md`. Below is only the knowledge that is not derivable from a
schema.

---

## A page is not the answer

Collections come back paginated and **a partial page is shaped exactly like a complete one**.
Production 2026-09-01: a caller asked which instances had no databases, received 2000 of 2072
rows, and both instances it was looking for were among the missing 72 — the JSON gave no hint
until someone read `total`.

The client warns on stderr whenever a page is partial. `--all` continues from the requested
offset/page to the end, within the page budget; it does not rewind. Use offset 0 or page 1
for a whole-collection answer. A nonzero start omits earlier rows, keeps `total` as the
whole matching count, and reports `truncated=true`, `fetched_all=false` even after reaching
the tail. A genuinely empty collection (`total=0`) is complete. Treat a bare page as provisional.

## There is no single response envelope

Four shapes, and guessing wrong is how a run dies on `'str' object has no attribute 'get'`:

| endpoint | shape |
|---|---|
| `ai-endpoints`, `metrics/{id}/latest` | bare JSON **list** |
| `instances`, `instances/database-inventory`, `databases` | `{items, total, limit, offset, truncated}` |
| `alerts` | `{items, total, page, page_size, has_next}` — a different pagination vocabulary |
| `elk/coverage` | `{configured, available, summary, instances:[…]}` — rows under `instances`, each with its own `covered` flag |
| single-object reads (`backups`, `instances/{id}`) | a plain object, **not** a collection |

`--fields id,host,type,status` and `--format table` work across all of them, and cut a
400 KB inventory dump to the four columns actually being asked about.

## Timestamps are UTC; local logs are not

Every API timestamp — `started_at`, `last_sync_at`, `triggered_at`, `generated_at` — is
**UTC**. RMAN output and OS log lines carry the host's local time, which on this fleet is
**UTC+8**. That difference decides whether two records are the same event: a backup job at
`2026-08-24T16:10Z` and an error logged `08/25/2026 00:39:11` are 90 minutes apart on the same
night, not different days. Convert before concluding anything about ordering.

## `determination` is a historical verdict, not a current one

`determination: verified` answers **"did a backup ever succeed?"** and says nothing about
whether the situation is healthy now. Production has shown `determination=verified` alongside
`summary.status=warning`, an RPO of 30.6h and `latest_restore_point_at` two days old — all
consistent, because they answer different questions.

For "is this fine right now", read:

- `recovery.latest_restore_point_at` — how far back you could actually restore to.
- `sync_age_seconds` / `sync_stale` (platform v3.49+) — **how old the snapshot itself is.**
  A frozen pull once sat at `determination=verified` with `last_error: null` for 25h; "this
  instance's backups are broken" and "the platform has not fetched anything" call for
  opposite responses. `sync_stale: null` means never synced, which is a third thing again.

## `probe-catalog` says what is *supported*, not what *works right now*

`supported: true` is a static capability claim for the engine, checked at catalog build time.
The probe can still return `available: false` — on Oracle, `tablespace_usage` and
`connection_pool` succeed on one instance and time out against the proxy on another in the
same RAC cluster, minute to minute.

So: **read `available` and `note` from the run, not `supported` from the catalog.** The
platform does say why (`note` carries e.g. `Oracle proxy diagnostics failed: … i/o timeout`)
— it is not silent, but the catalog alone will mislead you.

## What an `ai-client` key may POST

The following POSTs execute allowlisted **reads**, not arbitrary source writes:

```text
POST /dba/instances/{id}/diagnostics/run     # catalog check_ids
POST /instances/{id}/diagnostics/probe       # allowlisted probe names
POST /instances/{id}/prometheus/query        # read-only PromQL
```

Approved bounded mutations use operation orders, with platform-owned eligibility,
independent admin approval, frozen targets and single-use execution. The CLI currently
provides metadata-refresh and offsite-baseline proposals; MCP carries the session-action
and Oracle evidence workflows. Follow the published operation guide linked from `SKILL.md`
rather than treating this diagnostic list as the complete mutation surface.

An `admin` key additionally may queue the predefined metadata collector with
`POST /dba/metadata/databases/{id}/refresh`. This is an explicit mutation of the platform
queue, not permission for arbitrary SQL or a direct source-database query; ordinary metadata
reads use the persisted snapshot.

`diagnostics-run` **is** available to `ai-client`, subject to platform gates and scope.
A 403 can reflect role, tenant or other authorization restrictions; `whoami` identifies
the actual key, while the returned error and catalog explain the remaining evidence gaps.
Do not infer a revoked/wrong-role key from that status alone.

## Searching database logs: use the engine's words, not the tool's

`elk-search` matches log text, so the keyword has to be a string the engine actually writes.
Oracle's alert log never contains the word `RMAN` — searching for it returns 0 hits on an
instance whose backups are failing loudly. Use what the log says:

- **Oracle**: `ORA-`, `Errors in file`, `ALTER SYSTEM ARCHIVE LOG`, `Media Recovery`
- **MySQL**: `[ERROR]`, `Aborted connection`, `deadlock`
- **PostgreSQL**: `FATAL`, `ERROR:`, `canceling statement`, `checkpoint`

Narrow with `--levels ERROR,FATAL` and a window around the incident rather than with a tool
name.

## Never guess a query parameter name

Since platform v3.33.3 an unknown query parameter returns **422** with both `unknown_params`
and `accepted_params`. Read `accepted_params` rather than guessing again.

Before that fix the parameter was silently dropped and the request returned **200 with
unfiltered results** — `/dba/databases/search?database_name=payments` looked like it had
filtered and handed back the first 100 rows of the whole estate, so "who owns this database?"
was answered with an unrelated database's owner. If you are pointed at an older deployment,
verify a filter actually applied (responses echo the applied `filters`) before trusting it.

Free-text database search is **`q`**, not `database_name`.

## Metric names are not what you would guess — start from the catalogue

**There is no `cpu_usage`.** Guessing a metric name is the single easiest way to produce a
confident wrong answer here, because the name that sounds obvious does not exist and the real
one depends on *which collector wrote it*, not on the engine.

Get the vocabulary first: `get /dba/fleet/metric-names` returns every name the fleet actually
reports, with how many instances report it, which engine types, and units. `--param
contains=disk` narrows it. 125 names on the current estate.

CPU and memory are stored under **two vendor spellings for one signal** — Huawei/Prometheus
writes `host_cpu_usage_pct` / `host_memory_used_pct`, while Aliyun's CPU and memory arrive
from the *cost* collector as `cloud_cpu_usage_pct` / `cloud_mem_usage_pct`. Platform v3.39
aliases the pair, so asking for either now covers both (155 of 169 instances for CPU, versus
84 or 71 before). Each returned row carries `metric_name` showing which spelling answered, and
`resolved_metric_names` lists what was actually queried. `aliased_to` in the catalogue marks a
vendor spelling with the canonical name it stands in for.

`metric_name_known: false` means **the name is wrong**, not that collection stopped. The two
produce an identical empty result and call for opposite responses — fix the query, or go find
out why the fleet went quiet.

The remaining CPU gap is by design: host CPU/disk for self-managed instances belongs to
Zabbix, not this platform. Cloud RDS gets it from the cost collector.

## A fleet answer separates "fine" from "never measured"

`/dba/fleet/metrics` and `/dba/fleet/health` answer "which instances are above X" in one call
instead of one per instance. Both report the denominator, because a cross-instance result is
assembled from rows that exist:

- `coverage.instances_below_threshold` — measured, and fine.
- `coverage.instances_not_reporting` — **not measured at all**, each one named in
  `non_reporting_instances`.

Never answer "only 3 instances have a problem" from `items` alone. Read coverage first: three
hits out of 155 measured is a different statement from three out of 20.

## Cloud metrics are not deep monitoring

Use `cloud-monitoring-coverage --vendor aliyun --missing-only --all` for “哪些阿里云实例没有
深度监控”. The endpoint scopes to active cloud RDS rows and makes the distinction explicit:

- `deep`: the instance is in the database-connection collection loop and carries complete
  monitoring credentials. Live SQL probes can be attempted.
- `cloud_only`: vendor control-plane metrics still flow, but the row is `agentless`; the
  platform cannot connect to the database or run live SQL diagnostics.
- `misconfigured`: the row was marked for deep collection but its username/password fields
  are incomplete. Treat this as a configuration defect, not as cloud-only coverage.

Read `counts` for the complete active vendor scope. `total` and `items` apply the requested
`coverage` filter; `limit`/`offset` plus `truncated` make completeness explicit. The returned
`remediation` names the write endpoint, but the DBA skill is read-oriented and does not call it.

## Inventory counts are about databases, not instances

`inventory-summary`'s `total_instances` counts instances **appearing in the matched database
rows** — it is not the fleet size. The `coverage` block carries the denominator, and every
count's meaning is in the response's own `definitions`. Read those rather than assuming a
count means what its name suggests. Three need care:

- `instances_without_databases` is **the gap**: nothing recorded, and nothing holding it for
  them either. It still does not distinguish "discovery never ran" from "discovery ran and
  found none".
- `instances_covered_by_cluster_owner` are cluster members holding nothing **by design** —
  RAC nodes mount one database and a standby is a copy, so only the cluster's elected owner
  carries the rows. These are *not* a gap; folding them in once made the number read as
  2 → 20 overnight.
- `excluded_component_instances` are TiDB PD/TiKV/TiFlash sub-instances, which hold no
  databases at all.

Until 2026-08-31 discovery had no scheduled job, so 98 of 169 eligible instances had never
had a single database discovered — "never discovered" and "has no databases" were the same
empty list. That is closed (nightly sweep + one-time backfill); what remains is a handful the
cloud control plane genuinely reports as empty.

## A cluster member with no databases is not a gap

`instances/{id}` carries `database_inventory_coverage` (`owns` / `cluster_covered` /
`cluster_component`) and `database_inventory_owner_instance_id`. On a `cluster_covered`
member an empty database list is correct — read the owner instead. Refreshing a non-owner is
refused with a 409 naming the owner.

## Backups have two independent tracks

Local (RMAN/expdp) and offsite (NAS) are separate rows that can disagree. Production has had
an instance reading `determination=verified` / `status=success` locally while its offsite copy
had failed for two days and had never once succeeded.

- Single instance: `backups --instance-id N` — the response carries a `remote` summary; the
  offsite endpoint likewise carries `local`. Never answer from one track alone.
- Whole estate: `backups-coverage` (defaults to `at_risk`).
- `tracked: false` means **nobody ships this instance offsite**. That is not "fine".
- `not_applicable` means the platform is not responsible for this instance's backups (cloud
  RDS is the provider's job; a cluster component is backed up at cluster level). Counting
  those as failures once produced 161 at-risk instances out of 188 and buried the ~10 real
  ones.

## "Does this instance have a backup?" has three vocabularies

Three endpoints answer versions of that question in three different shapes, and reading only
one of them is how a confident wrong answer gets produced.

| Field | Endpoint | Shape | What it actually means |
|---|---|---|---|
| `has_backup_run_records` | `classification` | bool | Only: does a backup **run record** exist. RMAN cannot see an expdp dump, so an instance declared `expdp` is `false` here while being backed up nightly. Never read this as "has a backup". |
| `determination` | `backups` | 4 states | The per-instance evidence verdict: `verified` / `declared_no_evidence` / `not_tracked` / `unknown`. This is the one that answers the question for a single instance. |
| `verdict` | `backups-coverage` | 8 states | The fleet-level judgement, which also folds in the offsite track and cluster coverage. `underlying_verdict` shows what the evidence said before suppression. |

Rule of thumb: **one instance → `determination`; the fleet → `verdict`; never `has_backup_run_records`.**

## `verdict` is a computed judgement, and it changes

The same query five hours apart returned different verdicts for instances 97, 59 and 69 — the
data had not changed, the judging logic had. That is normal (each change fixed a real
misreading), but it means a verdict is only true as of the `generated_at` in the same response.

Carry `generated_at` with any conclusion built on one, and re-run rather than reusing an
earlier answer. The same applies to `counts`: they describe the whole matched set, while
`items` is one page — check `truncated` before treating a list as complete.

## A cloud slow-log query is threshold-limited, and silence there is not health

On cloud RDS the `slow_queries` probe cannot read `performance_schema` (the provider denies
it), so the platform transparently falls back to the vendor's slow-log API. That fallback is
correct, and it returns its own limitation alongside the rows:

> ★仅覆盖超过 long_query_time 的慢 SQL——又快又频的 full-join 可能未被记录;如需全量需开通
> DAS 企业版 SQL 洞察。

**A small row count there is not evidence of health.** The slow log records what crossed a
duration threshold; the workload that hurts most on these instances is the opposite shape —
each statement under the threshold, run thousands of times, saturating IO. Production has
this exact case: one instance produced 108 of 119 `full_join` alerts on the fleet while its
slow log stayed quiet.

The complement is `full_join_statements`, which reads `performance_schema` **per digest** and
therefore does not care how fast any single execution was. Both are `supported` on cloud
MySQL. When someone asks "does this instance have slow SQL", answer from both, and say which
one produced what — reporting only the slow log answers a narrower question than the one
asked, in the direction that reads as "fine".

## Metric values carry the platform's own doubts

Rows from `metrics/{id}/latest` may include `data_quality` (`drift` / `outlier` /
`null_value`, with severity).

**A flag records the last time that check FIRED. It is not a currently-open problem.**
`DataQualityIssue` has no resolved/open column — it is an append-only log — and the endpoint
attaches the newest row per metric with no time filter at all. The checks run roughly 14× per
metric per day, so a 90-day-old flag has been followed by about 1,200 passes.

Measured on production instance 75 (2026-09-08): **24 of its 44 metrics carried a flag, 5 of
them older than 60 days.** The oldest said `qps` had drifted to 37.44; the current value was
10.87 — a 71% difference. Two more were 63% and 40% off.

| Field | Read it for |
|---|---|
| `applies_to_current_value` | **the decision.** True only when the finding was checked *after* the sample you are holding |
| `age_days` | a quick human read |
| `checked_at` | the raw timestamp, if you need to reason about it yourself |

**Quote the flag as a caveat only when `applies_to_current_value` is true.** Repeating a stale
one manufactures **false uncertainty**: it makes someone distrust a value that is fine. That
failure mode survives because it looks like caution — the opposite direction from the usual
"reported it as clean", and harder to notice.

`data_quality: null` means the check has **never** fired for this metric on this instance —
the absence is information, not a missing field.

## Gaps are reported, never omitted

- `capacity-forecast --include-gaps` lists instances that could **not** be projected, with a
  reason. An instance missing from the list is not an instance without risk.
- Diagnostic probes return `available: false` plus `evidence_gaps`
  (`permission_denied` / `unsupported` / `error`) instead of an empty result.
- A `0` or an empty list that came from a failed collection is a gap. Check the gap fields
  before concluding "no problem found".

## "The alert fired but nobody was told" is a different question

`silence-report` answers *why no alert*. For *an alert exists but no notification arrived*,
read `ai/observability`'s `audit_trail`. Four sources appear there; the one that used to be
missing is `routing_skip`, which records every routing decision that did not end in a
dispatch job:

```text
no_matched_policy · transition=triggered · fallback_webhook=sent · policies_total=1
```

- `fallback_webhook=sent` — the AI pipeline declined the alert (usually the alert-AI policy's
  `severities` exclude it) and the plain broadcast went out instead. On `3.77.1+` it means at
  least one webhook target actually took it. **Before 3.77.1 it was written whenever the fallback
  ran** — including when every target's `min_severity` excluded the alert and nobody got it.
- **`fallback_webhook=NOT sent` next to `outcome=skipped` is the shape that means nobody was
  told.** On `3.77.1+` that includes "every target's `min_severity` is above this alert" — a
  configured outcome for a low alert, but still: nobody was told.
- **The same alert with a row every 10–15 minutes (`transition=ongoing`, `sent` each time)** is
  the re-send defect fixed in 3.77.1: it really did reach the group each time. On `3.77.1+` an
  alert gets one such row per trigger.
- The audit covers alerts routed through the AI queue. An alert sent straight to the webhook
  leaves no per-alert row there — absence from `audit_trail` is not "nobody was told".

Two traps in the same area:

- **`_dac_notify_count` in an alert's evidence proves nothing.** It is written before routing
  is even attempted, so it does not mean delivered — it does not even mean attempted.
- **`delivery_pending` on an `alerts` row is not "undelivered to a person".** It means the
  hand-off to the AI queue has not been confirmed. Before 3.77.1 it stayed `true` on alerts the
  fallback broadcast had already delivered (one was delivered 6 times while reading `true`), and
  on resolved alerts forever. On `3.77.1+` only an active row can be `true`. Backup-class alerts
  (`backup_*`) never retry, so an old marker on them stays until they resolve.
- **Severity is gated by the alert-AI policy, not by config.** A policy whose `severities`
  omit `medium` means medium alerts get no AI analysis at all. Check `ai/policies` before
  concluding a rule is broken.

## "Not alerting" has five possible causes

Use `silence-report --instance-id N` instead of inferring. It always lists all five mechanisms
— alert silence, backup window, TiDB component roll-up, cloud-managed suppression, rules
disabled by override — **including the inactive ones**, so you can tell you checked
everywhere rather than concluding "nothing is suppressed" after looking at two.

## Capacity questions are not alert questions

`capacity-forecast` returns projections whether or not they are urgent enough to alert;
`would_alert` is a field, not a filter. A tablespace 200 days from full will never appear in
the alert list, and that lead time is the entire reason to ask.

Two reading traps (and one cloud auto-expansion rule) when acting on projections:

- **Fewer than 5 daily points (such as newly onboarded cloud-disk day aggregates) always yields `goodness: 1.0`** when only 2 points exist. On `v3.167+`, check `low_sample` (`true` when `points < min_points`) and `confidence` (`"high" | "medium" | "low"`), plus `points` and `capacity-forecast-series`'s `reason` (`too few points`), before trusting a 2-point slope as a confident forecast.
- **High current usage with a gentle slope can still be urgent.** On `v3.167+`, items where `current >= min(90.0, ceiling - 5.0)` carry `high_watermark: true` and are sorted to the top of `capacity-forecast` ahead of lower-usage items with shorter `days_to_cross` (and retained in weekly inspection `capacity_risks` with `high_watermark_count`). On older servers, inspect high `current` rows manually alongside short lead times.
- **Cloud disk auto-expansion (`v3.168+`, `storage_auto_expand` on `cloud_disk_usage_pct` and `cloud-rightsizing`):**
  - When collected (`source="aliyun_das"` or `"huawei_rds"`), `storage_auto_expand` reports `enabled`, `max_storage_gb`, `trigger_used_pct` (normalized so Huawei's *free %* `trigger_threshold` becomes `100 - trigger_threshold`), `effective_usage_pct` (`used_gb / max_storage_gb`), `days_to_max_storage`, `protected`, and `at_limit`.
  - `protected: true` (`enabled=true`, current `< max_storage_gb`, and `effective_usage_pct` still safely below high-water floor) means crossing current disk size will trigger provider auto-expansion rather than immediate out-of-space downtime: do **not** report it as an imminent outage risk unless `days_to_max_storage` approaches `max_storage_gb`; instead warn about auto-expansion spend (and note cloud disks generally cannot shrink back down).
  - `at_limit: true` (disk already reached `max_storage_gb` or `effective_usage_pct` hit high watermark) or `enabled: false` with high utilization carries **real** full-disk risk and remains prioritized at the top. `storage_auto_expand: null` means the policy has not been collected yet or the provider endpoint did not expose one — do not assume auto-expansion is enabled.

## SQL digest trends: empty regressions is not "no slow SQL"

`sql-regressions` compares each digest's recent window against the preceding `baseline_days`
window from platform-collected 15-minute digest deltas (no live source connection):

- **Default noise & baseline maturity gates (`v3.167+`):** `sql-regressions` now filters system/monitoring/internal maintenance SQL by default (`filtered_system_sql_count`) and excludes digests with fewer than `min_baseline_samples` baseline 15-minute buckets (default `4`, reported in `immature_baseline_filtered_count` and per-item `baseline_samples` / `baseline_span_hours`). Pass `--include-system-sql` when investigating internal monitoring queries (`is_system_sql: true`), or `--min-baseline-samples N` to adjust the maturity threshold.
- **Read `coverage` first, and drill into blind spots with `sql-trends-coverage`.** Instances in
  `unavailable` (disabled `performance_schema`, missing `pg_stat_statements`, privilege denial,
  or source timeout) or `unsupported` (agentless without credentials, unsupported engine) never
  produce regressions. On `v3.172+`, `sql-trends-coverage` returns `remediation_groups` grouped by
  `(reason_code, engine)` (filterable via `--reason-code`): **always read `requires_restart`** before
  recommending remediation — turning on `performance_schema` or `pg_stat_statements` requires a
  maintenance-window restart and must never be suggested as an online hot change.
- **Cold-start and `warming_up` instances have no baseline yet.** During the first 24 hours of
  collection (`baseline_calls = 0`), `only_regressions=true` returns an empty list even for slow
  queries; pass `--include-stable` or use `sql-digests` to inspect current high-latency digests.
- **Per-digest AI diagnosis and knowledge remain platform-only (`v3.172+`).** `sql-digest-diagnoses`
  and `sql-digest-knowledge` read persisted snapshots and linked knowledge/incidents; pass
  `--no-semantic` when checking direct links without vector recall.

## Oracle AWR reports (`awr-reports` / `awr-report`, `v3.171+`)

- **Body access requires `awr_read` category permission.** A 403 does not imply no reports exist.
- **Distinguish `parse_status=partial` and check `source_tz`.** Partial reports carry extracted
  sections but warn that missing tables can skew deltas; timestamps rendered against AWR snapshots
  depend on the report's declared `source_tz` rather than assuming UTC.

## Inspection reports and Alert AI queue (`v3.172+`)

- **Inspection body access requires `inspection` category permission.** When AI narration fails, a
  report may degrade to `facts_only` while retaining exact platform metrics; read `pushed_at` and
  `push_error` rather than inferring delivery from `status=done`.
- **In `alert-ai-jobs`, `skipped` is not a failure.** Alerts skipped due to no matching policy or
  already-resolved state transition leave `status=skipped`; inspect `status=dead_letter` (or
  `failed`) for exhausted queue backlog requiring intervention.

## Freshness before conclusions

`freshness --instance-id N` says how current the data is. A healthy-looking instance whose
collection stopped yesterday is not healthy — it is unobserved. Alert timestamps are likewise
measured against the last report, not against now, for sources that push on a schedule.

`stale_evidence: ["database_discovery"]` is judged on the discovery sweep's own cycle on `3.79+`
(`database_discovery_stale_after_hours`, 192h by default): the nightly sweep re-walks an instance
only every 168h, so a younger result is the sweep working, not stale data. Older servers used the
72h collection rule and flagged most of the fleet — read the label as noise there. A cluster member
whose database inventory the owner holds is not judged at all; `database_discovery_note` names the
owner. Collection / metrics / health staleness still uses `stale_after_hours` (72h).
