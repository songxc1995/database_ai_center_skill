---
name: dba-skill
description: DBA facts and analysis from Database AI Center — alerts, backups, ownership, inventory, persisted database-object metadata and business-inference evidence, cloud RDS cost, ELK logs, the knowledge base, and allowlisted live diagnostics. Use when a question needs current database-estate evidence rather than a guess; normal metadata queries read platform snapshots and never touch source databases.
---

# DBA Skill

## Overview
Use this skill for local DBA evidence analysis, batch formatting, exports and snapshot comparisons. AgentMesh uses the separately deployed MCP gateway as its primary platform interface; this skill does not depend on MCP. Discover current reads through `ai-endpoints` and engine probes through `probe-catalog`.

The CLI has dedicated proposals for bounded metadata refresh and platform-only offsite backup baseline reset, plus generic order status/execute/verify commands. MySQL/PG session preflight and proposals, Oracle evidence-based proposals and PostgreSQL table ANALYZE proposals are MCP-first capabilities without dedicated CLI commands here. For those workflows use the published MCP tools and the platform operation guide; do not invent CLI commands or free-form POSTs. The platform owns eligibility, independent admin approval, frozen targets, single-use execution and audit; the same proposing identity must execute its order.

The platform integration contract is maintained with the API in [docs/dba-skill-api.md](https://gitlab.fosun.com/fosun-infra/devops/database-ai-center/-/blob/main/docs/dba-skill-api.md); the operation workflow is [docs/digital-employee-dba-operations.md](https://gitlab.fosun.com/fosun-infra/devops/database-ai-center/-/blob/main/docs/digital-employee-dba-operations.md). These are private project documents, not prerequisites for ordinary evidence reads. If unavailable, use the current returned catalog and report missing workflow evidence rather than guessing.

Version numbers written into this document are minimums, not a description of what is deployed —
they will drift, and chasing them here is how a document starts lying. `get
/observability/version` is the authoritative answer to "which release am I talking to", and
`ai-endpoints` / `probe-catalog` to "what can it do".

Prefer the `/api/v2/dba/*` endpoints. Do not use the legacy `/alerts -> /alerts/{id}/ai-detail -> /ai/context/{instance_id}` chain as the main path.

Use the `alerts` helper command (`GET /dba/alerts`, v3.32+) for broad current alert inventory
questions: a flat list with instance name/host/type inlined and the triggering
`actual`/`threshold` lifted out of the evidence blob, so one call answers "what is alerting
right now". The older `alerts-list` hits the paginated UI endpoint and hands back the raw
evidence blob including the platform's internal `_dac_*` bookkeeping fields — prefer `alerts`.

If `zabbix-readonly` is installed, use it only as supporting host evidence when Database AI Center data is insufficient for CPU, memory, disk, filesystem, load, or I/O questions. It ships separately — do not assume it is there.

## Reading the data honestly (v3.32+)

**A page is not the answer.** Collections are paginated and a partial page looks exactly like
a complete one. Pass `--all` for any "which ones" question; the client also warns on stderr
when a page is partial. Prod: 2000 of 2072 rows returned, and the two instances being looked
for were in the missing 72.
`--all` continues from the requested position, not from the beginning: use offset 0 or
page 1 for a whole-collection answer. A nonzero start remains partial (`fetched_all=false`)
even after reaching the tail; `total` still counts all matching rows.

**Timestamps are UTC. Host logs are UTC+8.** Convert before deciding two records are the same
event.

**`determination` is historical.** `verified` means a backup once succeeded — for "is it fine
now" read `recovery.latest_restore_point_at` and `sync_stale` / `sync_age_seconds`.

**"这台的主库/备库是谁" 用 `topology`,不是 `/clusters`.** 集群成员关系只能包含**纳管的**
实例,而生产 2026-09-08 实测:37 条复制边里 **33 条(89%)**有一端是未纳管的外部主机
(229 个节点里 33 个是外部的)。`/clusters` 最多能看见 4 条 —— **而它给出的答案看起来是完整的**,
那比给不出更糟。`topology --external-only` 就是它看不见的那部分。

**"它一直这样还是刚变的" 用 `metric-series`,`latest` 只有一个点。**
★ 24 小时是一道硬边界:超过它就切汇总表,而**云采集的指标没有汇总**。那时平台返回 422 并说明
原因 —— 那个 422 **是答案的一部分**,不是调用失败;命令会把它整理成
`unavailable + reason + hint` 返回,exit 0。

**When anything is not working, run `whoami` first.** It answers four questions in one call
that are otherwise four separate guesses: who the platform thinks you are (role), when the key
expires, what rate limit you are against, and whether the platform itself is healthy. A bare
`401`/`403`/`429` cannot tell you which of those it is, and the wrong guess sends you to fix
the wrong thing.

**`supported` in `probe-catalog` is not `available`.** Read `available` + `note` from the run.

**`--fields a,b,c` and `--format table`** cut a several-hundred-KB dump to the columns asked
about.

**One IP, one call:** `instance --ip <ip>` returns detail, freshness, backups, database
count/coverage and active alerts together. `onboarding-check --instance-id N` answers whether
a newly onboarded instance is actually wired up (databases, backup method, ownership, ELK).
Each check has four outcomes, not two — read `missing` (a real gap), `not_applicable` (cloud
RDS backups belong to the vendor, a cluster component's owner is held by the cluster head, a
retired instance is not being onboarded), `unknown` (nobody could answer right now), and only
then `ok`. Counting `not_applicable` as a gap put a permanent red mark on 136 of 195
instances; counting `unknown` as a gap invented 17 more out of a rate limit.


These are the places where a confident-sounding answer is most likely to be wrong. Read them
before summarising anything.

**Backups have two independent tracks.** Local (RMAN/expdp) and remote/offsite (NAS) are
separate rows that can disagree, and prod has had an instance reading `determination=verified`
/ `status=success` locally while its offsite copy had failed for two days and had never once
succeeded. Never answer "is this backed up?" from one track. Both
`GET /instances/{id}/backups` and `GET /instances/{id}/remote-backups` now carry a summary of
the other (`remote` / `local`). For the fleet-wide question use `GET /dba/backups/coverage`.
`tracked: false` means **nobody ships this instance offsite** — that is not the same as "fine",
and must never be reported as healthy.

**Metric values carry the platform's own doubts.** Each row from
`GET /metrics/{id}/latest` may include `data_quality` (`drift` / `outlier` / `null_value` with
severity). **A flag is the last time that check FIRED, not a currently-open problem** — the
underlying table has no resolved/open column, it is an append-only log, and the checks run
~14× per metric per day. Measured on production instance 75 (2026-09-08): **24 of its 44
metrics carried a flag, 5 of them older than 60 days**; the oldest said `qps` had drifted to
37.44 while the current value was 10.87.

**Read `applies_to_current_value` before quoting the flag as a caveat.** It is true only when
the finding was checked *after* the sample you are looking at; `age_days` is there for a quick
read. Repeating a stale flag manufactures **false uncertainty** — it makes someone distrust a
value that is fine, and that failure looks like caution, which is why it survives.

`data_quality: null` means the check has **never** fired for this metric on this instance —
that absence is information, not a missing field.

**Gaps are reported, never omitted.** `GET /dba/capacity/forecast` returns instances it could
not project under `gaps` with a reason (pass `include_gaps=true`). Diagnostic probes return
`available: false` plus `evidence_gaps`. An empty list or a `0` that came from a failed
collection is a gap, not a healthy reading — check for the gap fields before concluding
"no problem found".

**"Not alerting" has five possible causes.** Use
`GET /dba/instances/{id}/silence-report` rather than inferring. It always lists all five
mechanisms (alert silence, backup window, TiDB component roll-up, cloud-managed suppression,
rules disabled by override), including the inactive ones, so you can tell you checked
everywhere instead of concluding "nothing is suppressed" after looking at two.

**Never guess a query parameter name.** From v3.33.3 the platform rejects unknown query
parameters with 422 and lists the accepted ones — before that it silently ignored them and
returned *unfiltered* results with a 200, so `?database_name=x` looked like it filtered and
handed back an unrelated database's owner. If a 422 names an unknown parameter, read the
`accepted_params` it returns rather than trying another guess. Free-text database search is
`--q` / `q=`, not `database_name`.

**Capacity questions are not alert questions.** `GET /dba/capacity/forecast` returns
projections whether or not they are urgent enough to alert; `would_alert` is a field, not a
filter. A trend 60 days out will never appear in the alert list — that lead time is the point.

## Required Config
Read these values from environment variables or runtime config:

- `PROJECT_API_BASE_URL`, for example `http://<platform-host>:8080/api/v2`
- `PROJECT_API_KEY`

Optional:

- `PROJECT_TIMEOUT_SECONDS`, default `15`
- `PROJECT_STALE_AFTER_HOURS`, default `72`

Auth header:

```text
X-API-Key: <PROJECT_API_KEY>
```

The helper auto-loads allowlisted `PROJECT_*` values from the nearest `.env` in the current working directory or its parents. That nearest `.env` overrides inherited process environment variables so stale shell sessions cannot silently point at another deployment. Do not write API keys inline in shell commands or chat logs.

## Helper Script
Prefer the bundled helper when local script execution is available:

```bash
python scripts/dba_api_client.py inventory-summary
python scripts/dba_api_client.py classification --type oracle
python scripts/dba_api_client.py directory-options --type contact --limit 20
python scripts/dba_api_client.py alerts --status active
python scripts/dba_api_client.py databases-search --business Payments --contact Alice
python scripts/dba_api_client.py context --alert-id 5
python scripts/dba_api_client.py diagnostics-catalog --instance-id 12
python scripts/dba_api_client.py diagnostics-run --instance-id 12 --checks database_sizes,storage
python scripts/dba_api_client.py probe-catalog --instance-id 12
python scripts/dba_api_client.py probe-run --instance-id 12 --probe slow_queries
python scripts/dba_api_client.py probe-run --instance-id 12 --probe sql_plan --sql-id gm9ttamf39c40
python scripts/dba_api_client.py probe-run --instance-id 12 --probe table_stats --object-name orders
python scripts/dba_api_client.py metadata-coverage
python scripts/dba_api_client.py database-objects --database-id 41 --all
python scripts/dba_api_client.py search-database-objects --name order --match prefix --all
python scripts/dba_api_client.py business-inference-evidence --database-id 41
python scripts/dba_api_client.py refresh-database-metadata --database-id 41  # admin only
python scripts/dba_api_client.py metadata-refresh-status --run-id 9
python scripts/dba_api_client.py propose-metadata-refresh --database-id 41 --reason "对象快照已过期" --evidence-ref /api/v2/dba/metadata/coverage
python scripts/dba_api_client.py propose-remote-backup-baseline-reset --instance-id 17 --reason "保留策略调整后，申请核对异地备份基线" --evidence-ref /api/v2/instances/17/remote-backups
python scripts/dba_api_client.py action-order-status --order-id 7
python scripts/dba_api_client.py execute-action-order --order-id 7
python scripts/dba_api_client.py verify-action-order --order-id 7
python scripts/dba_api_client.py probe-run --instance-id 12 --probe full_join_statements
python scripts/dba_api_client.py prometheus-query --instance-id 8 --query 'count(pd_hotspot_status{type="hot_write_region_as_leader"} > 0)'
python scripts/dba_api_client.py kb-search --q "connection pool exhausted" --db-type oracle
python scripts/dba_api_client.py kb-search --keyword ORA-00060 --sort recency
python scripts/dba_api_client.py kb-incidents --root-cause-key "<root_cause_key from kb-search>"
python scripts/dba_api_client.py kb-doc-search --q "standby failover runbook"
python scripts/dba_api_client.py ai-endpoints
python scripts/dba_api_client.py get /dashboard/trends --param hours=6 --param bucket_minutes=15
python scripts/dba_api_client.py elk-status
python scripts/dba_api_client.py elk-coverage
python scripts/dba_api_client.py elk-search --host-ip <db-host-ip> --levels ERROR,FATAL --start 2026-07-30T00:00:00Z --size 50
python scripts/dba_api_client.py cloud-rightsizing --window-days 30 --vendor huawei
python scripts/dba_api_client.py cloud-monitoring-coverage --vendor aliyun --missing-only --all
python scripts/dba_api_client.py cloud-cost-history
python scripts/dba_api_client.py backups --instance-id 12
python scripts/dba_api_client.py sql-trends-coverage --reason-code performance_schema_disabled
python scripts/dba_api_client.py sql-digest-diagnoses --instance-id 12 --digest-id abcdef123456
python scripts/dba_api_client.py sql-digest-knowledge --instance-id 12 --digest-id abcdef123456
python scripts/dba_api_client.py awr-reports --instance-id 12 --limit 20
python scripts/dba_api_client.py awr-report --report-id 7 --section top-sql
python scripts/dba_api_client.py awr-compare --base-id 6 --target-id 7
python scripts/dba_api_client.py awr-diagnoses --report-id 7
python scripts/dba_api_client.py inspection-schedule
python scripts/dba_api_client.py inspection-reports --limit 10
python scripts/dba_api_client.py inspection-report --report-id 5
python scripts/dba_api_client.py alert-ai-jobs --status dead_letter
```

The helper prints JSON to stdout. It prints structured JSON errors to stderr and never prints the API key.

## Recommended Workflows
For asset, ownership, and governance questions:

1. Use `directory-options` for contact, department, or application autocomplete when the user gives partial names.
2. Use `databases-search` for “某联系人负责哪些库”, “某业务有哪些库”, “按部门/应用/联系人查询”.
3. Use `ownership-scope` for summary questions about one contact, business, or department.
4. Use `inventory-summary` for total database, inactive, unused, unowned, unassigned application, and stale discovery counts.
5. Use `databases-unused` for “哪些库不再使用” — **but read its `provenance` before answering**.
   `is_in_use` is hand-maintained and defaults to true, so the list is a **register of what people
   marked**, not a measurement of who connects. Absence from it means "nobody marked it", not
   "in use": on 2026-09-09 only 64 of 1,364 databases carried a mark. Saying "the platform found
   64 unused databases" misattributes a human judgement to the platform, and the implied
   "the other 1,300 are in use" is false.
6. Use `classification` for “哪些实例是 RAC / Data Guard / 单实例 / 主从”, “哪些是云 RDS”, and “哪些实例有备份” (topology + cloud + backup inventory).
7. Use `cloud-monitoring-coverage --vendor aliyun --missing-only --all` for “哪些阿里云实例没有深度监控”. `cloud_only` still has vendor metrics but no live database connection; `misconfigured` was promoted to deep collection without complete credentials.
8. Use `business-inference-evidence --database-id N` when asked what business a database probably serves. It reads the persisted snapshot only. Then read [references/business_inference.md](references/business_inference.md) and perform the inference yourself; the command deliberately returns evidence, not a fabricated business label.
9. For object inventory, cross-fleet name search, change history, coverage, or approved refresh, read [references/metadata_directory.md](references/metadata_directory.md). Ordinary reads never connect to source databases.

For live list questions:

1. Use `directory-options --type contact` for “数据库联系人有哪些”, “联系人列表”, or “有哪些联系人”.
2. Use `alerts --status active` for “现在有哪些告警”, “当前告警”, “active alerts”, or “告警列表”. (`alerts-list` is the older paginated UI endpoint and returns the raw evidence blob including internal `_dac_*` fields — reach for it only when you need a field `alerts` does not lift out.)
   Reading the answer (Database AI Center `3.76+`): `counts.*` count **active** alerts within the filters whatever `--status` asks for; for “最近有没有 high 告警” read `by_severity` (every alert the filters matched, same scope as `total`). An active row's `recurrence` says whether it is the Nth time (`null` = not a recurring pattern) and `is_silenced` says a silence covers it right now.
3. Do not answer live list questions from documentation, sample data, repository search, or direct local metadata database queries.

For alert and diagnosis questions:

1. Use `alerts` first when the user asks which alerts currently exist.
2. Use `resolve` when the user gives host, IP, database name, application, contact, or alert id.
3. Use `alert-evidence` for alert-specific evidence.
4. Use `context` before producing DBA analysis.
5. Use `freshness` before making confidence claims.
6. **"Why was this instance not discovered?"** — `freshness` says the inventory is stale;
   `sweeps` (3.83+) says what the nightly run actually did about it. Read the row's `skipped`
   distribution: `cluster_covered_by_owner` (the cluster owner holds the inventory — not a gap),
   `cluster_component` (a component sub-instance holds no databases), `recently_discovered`
   (inside the refresh cycle), `recently_discovered_empty` (repeatedly found nothing, so it is
   backed off — a monitoring-account privilege question, not a platform failure). An instance in
   `deferred_over_budget` was due and simply did not fit this run; it goes first next time.
   `attempted` equals `len(selected_instance_ids)` and `succeeded + failed + blocked` — if either
   identity does not hold, say the record is inconsistent rather than reporting its numbers.
6. Use `diagnostics-catalog` before any diagnostic run.
7. Use `diagnostics-run` only with catalog `check_id` values.

For live evidence drill-down (Database AI Center `v2.19.0+`, server `AI_DIAGNOSTIC_PROBES_ENABLED=true`):

1. Use `probe-catalog --instance-id N` to discover the probes the engine supports and which param each needs.
2. Run no-parameter snapshot probes first (`probe-run --probe slow_queries|active_sessions|blocking_chain|wait_events|locks|long_transactions|session_waits|resource_pressure`). `probe-catalog` is authoritative — the engine also exposes targeted probes, e.g. `full_join_statements` (MySQL: the per-digest SQL behind a `mysql_select_full_join_high` no-index-join alert), `error_statements` (TiDB: recently failing statements), and `db_error_log` (ELK-backed error log by host+window). **Oracle exposes a whole family the MySQL/TiDB examples above never hint at** — space (tablespace usage, per-owner and top segments, datafile autoextend), recoverability (FRA usage, archivelog status), and object health (invalid objects, failed scheduler jobs). Do not guess their names: `probe-catalog --instance-id N` returns the exact set for that engine with a `supported` flag on each.
★ **On cloud RDS, `slow_queries` is the slow *log*, and a slow log has a threshold.** The
platform falls back to the vendor's slow-log API there and returns the limitation with the
data: *"仅覆盖超过 long_query_time 的慢 SQL——又快又频的 full-join 可能未被记录;如需全量需开通
DAS 企业版 SQL 洞察"*. So **2 rows, or 0 rows, does not mean "this instance is fine"** — the
queries that are individually fast but run constantly are exactly the ones the threshold hides,
and they are the ones that saturate IO.

The platform already ships the other half: **`full_join_statements`** reads
`performance_schema` per digest, so it sees no-index joins regardless of how fast each one is.
When the question is "does this instance have slow SQL / is it healthy", run **both** — one
alone answers a narrower question than the one that was asked. (`probe-catalog` confirms both
are `supported` on cloud MySQL.)

3. Drill down multi-round: take a `sql_id` from `slow_queries`/`active_sessions` → `probe-run --probe sql_plan --sql-id <id>` (check full scans / bad plans) → `probe-run --probe index_coverage --object-name <table>` and `probe-run --probe table_stats --object-name <table>` (are filter columns indexed? are optimizer stats stale?). Use `bind_values --sql-id <id>` for parameter-skew, `session_detail --session-id <id>` for one session.
4. Pass params only via `--sql-id` / `--session-id` / `--object-name`; never construct SQL. The server validates and binds them.

For TiDB cluster-level signals not visible to SQL probes (Database AI Center `v2.63+`), use `prometheus-query --instance-id <cluster-head> --query '<promql>'` — a **read-only** instant PromQL against the cluster's Prometheus (SSRF-guarded, GET-only won't reach it). Use it to check hotspots (`pd_hotspot_status{type="hot_write_region_as_leader"}` per store), per-store request/flow skew (`sum(rate(tikv_grpc_msg_duration_seconds_count[5m])) by (instance)`), leader/region balance, golden signals, and to verify a metric name/value before authoring a rule. Read-only — never a write query.

For database logs (Database AI Center `v2.24+`), use `elk-status` (are the ELK indices up?), `elk-coverage` (which instances are / are not shipping logs), and `elk-search --host-ip <ip> --levels ERROR,FATAL --start <iso> --end <iso>` to pull actual DB error-log lines as evidence. Search by the instance's host IP; narrow with `--levels` and a time window around the incident.

### Inferring a database's likely business

Use `business-inference-evidence` rather than assembling a prompt from instance detail or ownership metadata. It reads every page of the platform's persisted object snapshot and returns only object names/types/comments, snapshot quality, age, and limitations. It never opens a source-database connection, reads table rows, sizes or SQL text, includes ownership labels, or writes a conclusion back.

Read [references/business_inference.md](references/business_inference.md) before drawing the conclusion. Its confidence ceiling is a hard maximum, not a suggested rating. `unavailable` or `insufficient` means stop and say why; a truncated alphabetical prefix or a commentless sample must lower confidence, and generic technical tables are not evidence of a business domain.

### Cloud RDS cost

Three commands, three different questions — answering one with another is the standard way to
be confidently wrong here:

| Question | Command |
|---|---|
| 还能省多少(候选) | `cloud-rightsizing` |
| 真省了多少(已执行) | `cloud-savings-realized` |
| 历史花了多少 | `cloud-cost-history` — **仅阿里**,华为无 5 年账单接口 |

These are cost facts — advisory, never an instruction to resize.

**`cloud-rightsizing` is ~300 KB. Start with `--summary-only` (~2 KB), then narrow.**
`--count-only` is not enough here: it drops only top-level lists and this response embeds its
own (`coupon_funded.instances`, `storage_summary.over_provisioned`), so it still returns ~10 KB.

```
python scripts/dba_api_client.py cloud-rightsizing --summary-only
python scripts/dba_api_client.py cloud-rightsizing --group-by shortlist_state
python scripts/dba_api_client.py cloud-rightsizing --fields name,monthly_saving,shortlist_state --sort-by monthly_saving --desc --format table
python scripts/dba_api_client.py cloud-savings-realized --pending-only --fields instance_name,status,monthly_saving,verification_basis,verification_expected_at --format table
python scripts/dba_api_client.py cloud-cost-history --yoy
```

Five traps that produce a wrong answer rather than an obviously missing one:

1. **`cost_refreshed_at` — carry it with any cost conclusion.** These figures come from a
   daily refresh, not from your request, and they move between reads. Same discipline as
   `generated_at` on a verdict. Check `cost_refresh_throttled` too: a throttled row kept its
   previous values and is **not** a row with no downsize target.
2. **Two "actionable" numbers.** `shortlist_states.actionable` = cleared every gate;
   `actionable_count` = cleared every gate **and lands this quarter**. Both are correct; the
   wrong one silently changes your claim.
3. **`real_monthly_bill = ¥0` has three meanings** — voucher-funded, not billed this cycle, or
   a negative refund cycle. Read `bill_is_run_rate` and `coupon_amount` rather than the zero.
   Per-instance voucher data is **Huawei only**, so an empty `coupon_funded` does not mean no
   Aliyun instance is voucher-covered.
4. **Savings are compute-only.** A class change does not shrink storage, so over-provisioned
   disk is in `storage_summary` and in **no** saving figure. "还能省多少" has two pools.
5. **Cost trend is `paid + coupon`, and neither `paid` nor `gross` alone.** Verified on the
   production series: `paid` is net of vouchers, so 2025 reads **−67.1%** when consumption
   barely moved (a ¥344k coupon burn); `gross` is **list price**, so the same year reads
   **+0.5%** when consumption actually fell 5.7% — the effective discount had moved from
   47.8% to 44.9% and list price cannot see that. `--yoy` compares on `net_consumption`
   (= `paid + coupon` = 原价−折扣−舍入) and reports `gross_pct` / `paid_pct` beside it,
   named. It also flags any year under 12 months `partial` **with a reason** —
   `series_start` / `year_in_progress` / **`missing_months` (a billing-data gap, go look)**.
   A partial year is compared against the **same months** of the year before
   (`pct_basis=same_months`) — **all three groups together**; the full-year figures move to
   `full_year_*`. A group with no monthly data comes back `null` with the reason in `pct_note`,
   never quietly left on the full-year basis beside a same-months `pct`.

`verified_monthly_saving = ¥0` alone does not explain why verification is pending. Read the
returned `verification_basis` and note: the platform can verify comparable monthly rates
from complete subscription orders with explicit service periods, without universally waiting
for renewal. A missing baseline is an evidence gap; valid historical bills may fill it, but
estimates, refunds and vouchers are not verified recurring savings.

**Full vocabulary — the four saving figures and how they nest, every `shortlist_state`, the
month-end evidence rule, the two-stage verification table — is in
`references/cloud_cost.md`. Read it before building a cost answer.**

For "does this instance actually have a backup?" (Database AI Center `v2.98+`), use `backups --instance-id <id>`. Read the `determination` field, not the raw status — expdp dumps are invisible to RMAN so the status alone reads as a false "no backup":
- `verified` — evidence of a successful backup (rman: RMAN record; expdp/external: a reported or offsite record).
- `declared_no_evidence` — `backup_method` is marked (e.g. expdp) but the platform has received no backup evidence yet. **Not** "no backup" — it means the dump has not been reported in; the fix is to report it (`POST /instances/{instance_id}/backups/report`) or wire the offsite/NAS pipeline. That is a write and an `ai-client` key cannot call it — say what needs doing rather than attempting it.
- `not_tracked` — `backup_method=none` (deliberately excluded).
- `unknown` — no `backup_method` mark and no evidence; genuinely undeterminable until the instance is marked. Recommend marking `extra.backup_method` = rman / expdp / none.

For knowledge grounding (prior incidents + ops runbooks, Database AI Center `v2.32+`):

1. Before concluding a root cause, use `kb-search --q "<symptom in your own words>"` (or `--keyword ORA-xxxxx` for an exact code) to pull DBA-confirmed **symptom → root cause → remediation** history. Prefer `--db-type` to narrow by engine.
2. Use `kb-incidents --root-cause-key <key>` to open the raw incidents behind a returned entry (each links to a real past alert/diagnosis).
3. Use `kb-doc-search --q "<topic>"` to retrieve curated ops-runbook passages (handling steps, SOPs) relevant to the issue.
4. Treat knowledge-base hits as **prior evidence and references**, not ground truth: weigh them against the current live evidence, and say when your conclusion matches a past confirmed root cause. These endpoints are read-only and return an empty result (`available:false`) when the knowledge corpus is not enabled — degrade quietly, never block the answer.
5. Read each hit's `relevance` and `strength` (`3.76+`; older servers return every hit unfiltered, so treat a low `relevance` there with the same care). Matches below the relevance floor are dropped, and when none remains `warning` says nothing similar is on record — that is an answer ("no past incident like this"), not a failure. `strength: weak` (similarity below 0.60) means real matches and unrelated ones score alike in that band: **verify each against the live evidence** — never discard it as unrelated, and never present it as the confirmed cause.
6. An ID is not a symptom. For “告警 N 的根因” use `alert-evidence --alert-id N` — its `ai_results` carry the recorded root cause. Semantic search cannot match a number: a query built around one returns unrelated weak hits or nothing, and "nothing similar is on record" would then be the wrong answer. A ticket number from another system is not indexed by the platform at all — say the platform has no record of that ID, not that there is no similar history.

### Analysis core group vs. the long tail
The commands above (`resolve`, `context`, `alert-evidence`, `alerts`, `classification`,
`inventory-summary`, `databases-search`, `databases-unused`, `ownership-scope`,
`directory-options`, `freshness`, `sweeps`, `timeline`, `diagnostics-catalog`, `diagnostics-run`,
`probe-catalog`, `probe-run`, `prometheus-query`, `elk-status`, `elk-coverage`, `elk-search`,
`capacity-forecast`, `capacity-forecast-series`, `sql-regressions`, `sql-digests`, `sql-digest-series`, `sql-trends-coverage`, `sql-digest-diagnoses`, `sql-digest-knowledge`,
`awr-reports`, `awr-report`, `awr-compare`, `awr-diagnoses`,
`inspection-reports`, `inspection-report`, `inspection-schedule`, `alert-ai-jobs`,
`cloud-monitoring-coverage`, `cloud-rightsizing`, `cloud-savings-realized`,
`cloud-cost-history`, `business-inference-evidence`, `backups`) are the **analysis core group** — the high-value read endpoints
you should reach for first. They cover most alert, ownership, inventory, and live-evidence
questions without needing to discover anything.

Database AI Center exposes many more read-only endpoints to `ai-client` keys beyond this core
group. When the core commands do not cover what you need:

1. Run `ai-endpoints` to fetch the **self-describing catalog** of every model-reachable read
   endpoint (path, methods, summary, description). It is derived from the live routes and their
   role grants, so it never drifts from actual permissions.
2. Pick a relevant `GET` path from the catalog and read it with
   `get <path> [--param key=value ...]`. Paths from the catalog come as full `/api/v2/...`; the
   helper strips the duplicate version prefix, so both `get /dashboard/trends` and
   `get /api/v2/dashboard/trends` work.
3. `get` is **GET-only** (read). It never issues writes; for live-DB probes keep using
   `probe-run` (rate-limited server-side), and for DBA checks keep using `diagnostics-run`.

Prefer a dedicated core command when one exists — it carries typed filters and safer defaults.
Use `ai-endpoints` + `get` for the long tail, not as a replacement for the core group.

## Endpoint Map
See `references/dba_api.md` for the semantics and pitfalls that a schema cannot express (metric-name spellings, two-track backups, data-quality flags, how gaps are reported, why an instance may not be alerting).

See `references/cloud_cost.md` before answering anything about cloud cost or savings: which of
the four saving figures answers the question asked, why two fields are both called
"actionable", the three meanings of a ¥0 bill, and why a ¥0 verified saving is usually correct.

**Endpoints are discovered, not listed here.** `ai-endpoints` is derived from the live routes and their role grants, so it cannot drift; this file used to carry a hand-kept list and it drifted anyway — 36 entries against 84 reachable endpoints, missing every one added after platform v3.32. A list that lags is worse than no list, because it reads as complete. Use `ai-endpoints` for the surface and `get <path>` to call anything on it.

What follows is only the **command → endpoint** mapping, which discovery genuinely cannot give you: it says which questions already have a helper carrying typed filters and safer defaults. Anything not here is still reachable with `get`.

| Command | Endpoint |
| --- | --- |
| `whoami` | `GET /dba/whoami` — identity, key expiry, rate limits, platform health |
| `topology` | `GET /topology` — 谁复制给谁,**含未纳管外部主机** |
| `metric-series` | `GET /metrics/{id}/series` — 一个指标的走势 |
| `self-check` | `GET /observability/self-check` — cross-subsystem invariants |
| `instance` | one instance, everything (detail + freshness + backups + databases + alerts) |
| `onboarding-check` | is a newly onboarded instance actually wired up |
| `resolve` | `GET /dba/resolve` |
| `context` | `GET /dba/context` |
| `alerts` | `GET /dba/alerts` |
| `alerts-list` | `GET /alerts` (compat path) |
| `alert-evidence` | `GET /dba/alerts/{alert_id}/evidence` |
| `alert-ai-jobs` | `GET /operations/alert-ai-jobs` (`v3.172+`) — persisted Alert AI queue jobs and `dead_letter` inspection |
| `silence-report` | `GET /dba/instances/{instance_id}/silence-report` |
| `capacity-forecast` | `GET /dba/capacity/forecast` (3.167+ 置顶 ≥90% 高水位风险与置信度; 3.168+ 附带云盘自动扩展 `storage_auto_expand` 保护/触顶状态) |
| `capacity-forecast-series` | `GET /dba/capacity/forecast/series` (3.166+) — 日峰值与 Theil-Sen 外推轨迹 |
| `sql-regressions` | `GET /dba/sql-trends/regressions` (3.165+; 3.167+ 默认过滤系统 SQL 与 <4 桶未成熟基线，可用 `--include-system-sql` / `--min-baseline-samples` 覆盖) — SQL 摘要耗时退化对比 |
| `sql-digests` | `GET /dba/sql-trends/instances/{instance_id}/digests` (3.165+) — 单实例 Top SQL 摘要 |
| `sql-digest-series` | `GET /dba/sql-trends/instances/{instance_id}/digests/{digest_id}/series` (3.165+) — 15m 分桶趋势 |
| `sql-trends-coverage` | `GET /dba/sql-trends/coverage` (3.166+; `3.172+` 支持 `--reason-code` 与 `remediation_groups` 整改分组) — 全舰队 SQL 采集覆盖 5 态与不可用原因 |
| `sql-digest-diagnoses` | `GET /dba/sql-trends/instances/{instance_id}/digests/{digest_id}/diagnoses` (`v3.172+`) — SQL 摘要历史 AI 根因诊断 |
| `sql-digest-knowledge` | `GET /dba/sql-trends/instances/{instance_id}/digests/{digest_id}/related-knowledge` (`v3.172+`) — SQL 摘要关联 Runbook 与相似案例 |
| `awr-reports` | `GET /awr/reports` (`v3.171+`) — Oracle AWR 报告列表（需 `awr_read` 许可） |
| `awr-report` | `GET /awr/reports/{report_id}[/{section}]` (`v3.171+`) — AWR 报告详情或指定分区切片 |
| `awr-compare` | `GET /awr/reports/compare` (`v3.171+`) — 两份 Oracle AWR 报告对比 |
| `awr-diagnoses` | `GET /awr/reports/{report_id}/diagnoses` (`v3.171+`) — AWR 报告 AI 诊断历史 |
| `inspection-reports` | `GET /reports/inspection` — 巡检报告列表（`v3.172+` 含 `trigger_source` / `push_error`，需 `inspection` 许可） |
| `inspection-report` | `GET /reports/inspection/{report_id}` — 单份巡检报告全文与平台事实表 |
| `inspection-schedule` | `GET /reports/inspection/schedule` (`v3.172+`) — 每周定时巡检配置、绑定渠道与下次运行时间 |
| `backups` | `GET /instances/{instance_id}/backups` |
| `backups-coverage` | `GET /dba/backups/coverage` |
| `classification` | `GET /instances/classification` |
| `cloud-monitoring-coverage` | `GET /dba/cloud-rds/monitoring-coverage` — cloud-only vs DB-connection deep monitoring |
| `inventory-summary` | `GET /dba/inventory/summary` |
| `databases-search` | `GET /dba/databases/search` |
| `databases-unused` | `GET /dba/databases/unused` |
| `ownership-scope` | `GET /dba/ownership/scope` |
| `directory-options` | `GET /dba/directory/options` |
| `timeline` | `GET /dba/instances/{instance_id}/timeline` |
| `freshness` | `GET /dba/instances/{instance_id}/freshness` |
| `sweeps` | `GET /dba/database-discovery/sweeps` (3.83+) — why an instance was, or was not, swept |
| `diagnostics-catalog` / `diagnostics-run` | `GET`/`POST /dba/instances/{instance_id}/diagnostics/...` |
| `probe-catalog` / `probe-run` | `GET`/`POST /instances/{instance_id}/diagnostics/...` (live, rate-limited) |
| `metadata-coverage` | `GET /dba/metadata/coverage` — snapshot coverage/freshness, safe for viewer |
| `database-objects` / `database-object-changes` | `GET /dba/metadata/databases/{database_id}/{objects,changes}` — persisted directory, no source connection |
| `search-database-objects` | `GET /dba/metadata/objects/search` — exact/prefix cross-fleet object search |
| `business-inference-evidence` | `GET /dba/metadata/databases/{database_id}/objects` — model-safe evidence from the persisted snapshot |
| `refresh-database-metadata` / `metadata-refresh-status` | `POST .../refresh` (admin-only bounded queue) / `GET .../refresh-runs/{run_id}` |
| `propose-metadata-refresh` / `propose-remote-backup-baseline-reset` / `action-order-status` / `execute-action-order` / `verify-action-order` | `POST /dba/actions` / `GET /dba/actions/{id}` / `POST .../execute` / `POST .../verify` — one independently approved AI-client action |
| `prometheus-query` | `POST /instances/{instance_id}/prometheus/query` (read-only PromQL) |
| `kb-search` / `kb-incidents` / `kb-doc-search` | `GET /knowledge/...` |
| `elk-status` / `elk-coverage` / `elk-search` | `GET /elk/...` |
| `cloud-rightsizing` | `GET /cloud-rds/rightsizing` — **候选**:还能省多少 |
| `cloud-savings-realized` | `GET /cloud-rds/downsizing-plans` — **成效**:已执行的省了多少 |
| `cloud-cost-history` | `GET /cloud-rds/cost-history` — 账单历史(**仅阿里**) |
| `ai-endpoints` | `GET /ai-endpoints` (the catalogue itself) |
| `get <path>` | anything else in the catalogue |

**Response shapes.** A collection may arrive under `items`, `instances`, `events`, `probes`,
`entries`, `results` or `hits`, as a bare list, or as a single object. Guessing wrong is a
runtime crash (`'str' object has no attribute 'get'`), so branch on what is present rather than
assuming `items`. Note `probe-catalog` keys its entries by `probe`, not `name` or `id`.

Frequently useful paths that have **no** helper — reach them with `get`:
`/dba/fleet/metric-names` (metric vocabulary), `/dba/fleet/metrics` (one metric across the fleet), `/dba/fleet/health` (fleet health scores), `/observability/main-chain` (is collection→alerting→AI flowing), `/observability/version` (which release is answering — the only way to tell whether this document is stale), `/ai/observability` (is AI analysis succeeding), `/ai/rag/status` (is knowledge retrieval available), `/data-quality` (fleet-wide metric trustworthiness, paged: read `total` and `truncated`), `/clusters` (cluster membership — the direct way to find which primary a standby belongs to), `/ai/diagnosis-quality` (AI diagnosis accuracy), `/cloud-rds/downsizing-plans` (plans already acted on, not just candidates), `/alert-silences` and `/log-alert-rules` (silences and log-alert rules).

### Getting to a conclusion, not just to the data

`--fields` narrows, and these finish the job — they exist because more than half of this
skill's calls used to be followed by a hand-written `python3 -c` doing the same two things:

```
--group-by verdict            # counts per distinct value; dotted paths work (local.sync_stale)
--sort-by size_gb --desc      # order by one field; rows without it sort last, both directions
--format csv                  # a file to send someone, not a table to read
--count-only                  # the totals without the rows
```

`--group-by` counts rows missing the field under `(missing)` rather than dropping them: a
grouped answer whose denominator quietly shrank is worse than no grouping. `--sort-by` keeps
rows without the field at the end in both directions — "no value" and "smallest value" are
different facts.

### Several instances at once

Per-instance commands take `--instance-ids 14,20,27` as well as `--instance-id N`:

```
python scripts/dba_api_client.py backups --instance-ids 14,20,27,206,207
```

One process, one credential resolution, one array back. Reads are capped (600/minute
globally, 30/minute and 10/minute per instance for live-database probes), so a wide fan-out
will be throttled — ordinary reads retry 429 with backoff. Operation-order POSTs are sent
once, including on 429; a request error never establishes an order outcome. Every requested
id lands in `items` or in `failed`; `partial` is true when anything
failed **or** when an answer was built on a dependency that could not be read
(`degraded_instances` names those). A short list shaped exactly like a complete one, and a
complete-looking answer assembled from a half-read, are the two failures this avoids.

### Scheduled runs that stay worth reading

`--only-if-changed` (with `--since`) prints nothing and exits 0 when nothing moved. An hourly
report that is identical every hour teaches its reader to skip it, and then the one hour that
differs gets skipped too. It still fails loudly when there is no baseline — being quiet about
"nothing changed" and quiet about "I could not tell" are different things.

### "What changed since last time?"

Every other command answers "how is it right now". This one answers the question a DBA
actually asks each morning — which instances lost their backup since yesterday, which alerts
are new rather than still-unhandled:

```
python scripts/dba_api_client.py --snapshot backups-coverage --verdict all   # take a baseline
python scripts/dba_api_client.py --since yesterday backups-coverage --verdict all
```

Snapshots live in `~/.dba-skill/snapshots`, keyed by the command and its parameters — two
different questions are never diffed against each other. `--since` takes `last`, `yesterday`,
`today`, `6h`, `3d`, or an ISO timestamp.

Three things it deliberately does:

- **Refuses to run when there is no baseline.** An empty diff and "nothing to compare with"
  must not look alike; the error says to take a snapshot first.
- **Ignores clock-derived fields** (`sync_age_seconds`, `generated_at`, …) and lists which
  ones. Without that, two runs seconds apart reported 48 changed rows, all of them an age
  counter ticking.
- **Flags changes that may be the platform, not the estate.** When the release differs between
  the two snapshots and a row changed only in fields the platform computes (`verdict`,
  `determination`, …), it says so. Production really did move three instances between
  `at_risk`, `suppressed` and `cluster_covered` in five hours — because a release changed how
  the verdict is computed, not because anything happened to those databases.

Rows are matched by identity (`instance_id`, `id`, …), never by position. Rows with no
identity are counted under `uncomparable_rows` rather than paired up by where they sat.

### Credentials, and running on Windows

The client reads `PROJECT_API_BASE_URL` / `PROJECT_API_KEY` from, in order of precedence:

1. the nearest `.env` walking up from the current directory,
2. the process environment,
3. `~/.dba-skill/config` — a per-user file in the same `KEY=value` format
   (`C:\Users\<name>\.dba-skill\config` on Windows).

The third exists for hosts launched from Finder/Explorer: their working directory is `/` or the
app bundle, so there is no `.env` above them, and a GUI-launched process inherits almost nothing
from the shell. Write that file once per machine and every host on it works — installing the
skill somewhere new needs no other step. It only fills in what nothing else supplied, so adding
it never changes a setup that already works.

```
# ~/.dba-skill/config      (chmod 600 on POSIX — the key is a credential)
PROJECT_API_BASE_URL=http://<platform-host>:8080/api/v2
PROJECT_API_KEY=<your key>
```

If a call fails with 401/403, the error carries `per_key_source` — which file each value came
from. "The key was revoked" and "you are reading the wrong file" produce the same status code;
that field is how you tell them apart. It never contains the key itself.

**Interpreter:** the examples say `python`, which is what exists on Windows — the python.org
installer provides `python.exe` and `py.exe`, not `python3`. On a POSIX box where `python` is
missing or points at Python 2, use `python3`. The examples name the case that breaks silently:
a model copies the example, not the caveat next to it.

### Backups and verdicts: two rules that must not leave this file

**One instance → `determination`; the fleet → `verdict`; never `has_backup_run_records`.**
Three endpoints answer "does this instance have a backup?" in three different shapes, and
`has_backup_run_records` is false for an instance backed up nightly by expdp — RMAN cannot see
a dump. The full three-way table is in `references/dba_api.md`.

**A `verdict` is true only as of the `generated_at` in the same response.** The same query five
hours apart returned different verdicts for three instances: the data had not changed, the
judging logic had. Carry `generated_at` with any conclusion built on one, and re-run rather
than reusing an earlier answer. The same applies to `counts` vs `items` — check `truncated`
before treating a list as complete. (Cloud cost has the same discipline under a different
field: `cost_refreshed_at`.)

### Is the platform itself telling the truth?

Before reporting that something is absent — no alerts, no backups, no metrics — consider that
the platform may simply not know. The `self-check` command runs the cross-subsystem invariants
and returns `checks_violating` plus the offending rows — read `checks_total` from the response
rather than trusting a number written here, because the count grows with the platform (it was
36, then 37, and is 39 as of v3.62.0); `get
/observability/main-chain` shows whether collection→alerting→AI is actually flowing, and `get
/observability/version` says which release is answering you. A finding of "nothing found" is
worth a lot less when these disagree.

## Safety Rules
- Use only returned API data and returned Zabbix data.
- Do not invent SQL, logs, topology events, metrics, owners, or contacts.
- Do not request or emit database passwords, API keys, encrypted secrets, usernames, or full connection strings.
  The client now enforces this at its output boundary instead of trusting the rule to be followed: any such
  value is replaced with `<redacted-by-dba-skill>` and a one-line `[redacted] …` note names the paths on stderr.
  **`<redacted-by-dba-skill>` is not a data problem** — the field exists and is set; you are just not shown it.
  A `null` there still means genuinely unset. Two places emit it today: `instance` (`instance.username`) and
  `elk-status` (`auth.username`). `whoami`'s `credentials.per_key_source` is deliberately NOT redacted:
  its values say *where a key was read from* (`process environment`, a `.env` path), never the key itself,
  and it is the only field that answers "which key am I actually using".
- Do not query the local metadata database or scrape repository docs as a substitute for live Database AI Center API data.
- Do not read or print `.env` directly. Use the helper so secrets stay out of chat logs.
- Do not place API keys in shell commands. Rely on the helper's nearest `.env` loading, environment variables, or an external secret manager wrapper.
- Do not run free-form SQL. Diagnostics come from `diagnostics-catalog` (DBA checks) or whitelisted probe names via `probe-catalog` / `probe-run` (`--sql-id` / `--session-id` / `--object-name` params only — never a SQL string).
- Source-facing action: for a direct user-requested refresh with an `admin` key, `refresh-database-metadata` queues the bounded collector. With an `ai-client` key, explain the exact target and reason, create a `propose-metadata-refresh` order, and wait for an independent platform-admin approval. An AI key cannot approve. Once the order says `approved`, use `execute-action-order` once, poll `action-order-status`/the run, and call `verify-action-order` only after the run is terminal. If expired, rejected, skipped, partial, or failed, report it; retry requires a fresh proposal and human approval. Never treat a chat reply or the AI key itself as approval. Allowlisted diagnostic POSTs execute reads and remain non-mutating.
- Platform-only offsite backup reset: first read `backups --instance-id N` and `get /instances/N/remote-backups`. Propose `propose-remote-backup-baseline-reset` only for a recent shrink / not-recovered failure with non-empty reported files; an admin must independently verify the NAS directory, expected sets and sync log, then record their confirmation in the DBA operation-order page. The AI key never calls the admin reset endpoint. After approval, `execute-action-order` consumes the order once and synchronously verifies the platform write; `verify-action-order` can read the terminal result. A skipped or partial result is not success and requires human review before any fresh proposal. This action can clear a real backup alert, so a mere chat reply is not proof of backup completeness.
- Keep final analysis in Chinese unless the user asks otherwise.
- Treat Zabbix as supporting evidence only, not a replacement for Database AI Center evidence.

## Field Semantics
- `business` is the natural-language alias for `service_domain`.
- `contact` matches both `contact_person` and `technical_contact` unless narrowed with `contact_role=application` or `contact_role=technical`.
- `unused_databases` means active non-system rows with `is_in_use=false` — and `is_in_use` is
  **hand-entered, defaulting to true**. It counts what someone marked, never what was observed.
- `inactive_databases` means discovery no longer sees the database or it was marked inactive.
- `unowned_databases` means non-system rows missing **at least one** of application contact /
  technical contact — not "no owner". On `3.79+` it is split: `no_contact_databases` (neither —
  the answer to "哪些库没有负责人"), `missing_technical_contact_only`, `missing_application_contact_only`;
  the three sum to it. Department and both contacts are propagated from the application directory by
  business domain, so a row with no `service_domain` usually lacks all three.
- `stale_discovery_databases` means `last_refreshed_at` is older than the discovery cycle: on `3.79+`
  `database_discovery_refresh_after_hours + 24h` (192h) by default, `72h` on older servers.
  `filters.stale_after_hours` echoes the value actually used.
- **Search found nothing? Read `suggestions` first** (`3.81+`). The search is a plain substring match,
  so a typo and a genuinely absent name both return `total=0`. `suggestions` lists close values the
  platform really holds (`field` + `value`). Ask the user whether they meant one of them — never answer
  "does not exist" while `suggestions` is non-empty. An empty list means nothing close exists either.
- `matched_on` (`3.81+`, per search row) names the fields `--q` matched: a row can be returned for its
  business domain or contact, not its name. Without `--q` it is `null` on `3.82+` (`[]` on 3.81 — which
  means "no q", not "matched nothing").
- `inactive_reason` / `inactive_since` / `inactive_detail` (`3.81+`, on instances): `vendor_absent` =
  the cloud provider no longer lists it; `disabled` = monitoring switched off by a person; `unknown` =
  nothing recorded. Quote the reason instead of guessing why an instance is inactive.
- `instances_with_matched_databases` is the honest name for `total_instances` — instances appearing
  in the matched database rows, **not** the fleet; the fleet denominator is `coverage.instances_in_scope`.
- `backup-method` carries `set_by` / `set_at` (`3.81+`); `null` with `set_note` (`3.82+`) means the
  declaration predates recording — say it cannot be traced, do not substitute another time.
- Backups (`3.82.1+`): `effective_last_success_at` + `last_success_basis` are the success time the verdict
  used — `rman` (the platform's RMAN pull), `reported` (a pushed report's own time) or `report_time`
  (a success reported without a time, dated by the report — say so). Both are null when the verdict did
  not use any local success — including an RMAN snapshot left from before an expdp/external method was
  declared. `summary.last_success_at` stays exactly as the source sent it; do not quote it as the success
  time when `effective_last_success_at` is null.
- Directory (`3.82+`): `owned_database_count` per entry; `0` is a registered entry that owns nothing on
  record, not a sync error (the directory caches the upstream system; ownership is each database's own
  metadata). Inventory (`3.82+`): `coverage.instances_without_environment` and
  `coverage.instances_with_inferred_role` (of `coverage.instances_in_scope`), and
  `counts.databases_without_department` — a count grouped by those fields covers only what was filled
  in; say how many were left out. The department gap overlaps `no_contact_databases` — never add them.
- `created_at` on an instance is when the platform started managing it, not the resource's age.
- **A `total` that is larger than the rows you got is not always truncation** (`3.84+`). On
  `/ai/diagnoses` the rows are *folded*: repeat firings of the same (instance, rule) collapse into one
  row that carries the group, so `items` below `total` is the normal shape — `truncated` is what says
  rows were withheld. Report the thread count from `total`, and say the list is grouped.
- **`main-chain` reports an assembled sample, not a census** (`3.87+`). `total` is how many events were
  assembled across its eleven sources and does not move with `limit`; each source contributes at most
  `per_source_cap` of its newest rows, `by_source` gives the split, and **`sources_at_cap` names the
  sources that hit the cap — those have older events that were never assembled.** Never read `total` as
  "this is everything that happened in the window"; if `sources_at_cap` is non-empty, say so.
- **ELK log reads say when they are partial** (`3.87+`): `/elk/search` and the per-instance log view
  carry `truncated`. `total` is Elasticsearch's hit count and **caps at 10000** when the index does not
  track more — treat a flat `10000` as "at least", never as a log volume. `truncated=false` with a null
  `total` means the count was unavailable, not that you saw everything (`available` / `note` say why).
- **An empty `replication_status` now explains itself** (`3.85+`): the probe only answers *"am I
  replicating from someone"*, never *"is anyone replicating from me"* — a primary feeding three replicas
  returns zero rows too. Read the `note`: it distinguishes downstream replicas seen, binlog off (a
  standalone), **cannot tell** (the account only sees its own sessions, or the instance is cloud-managed
  and its vendor-run standby never appears in `PROCESSLIST`), and a cloud single-node class that has no
  standby by design. Quote the note's distinction; never turn a zero-row result into "replication is
  fine" or "the standby is gone".
- **Cluster binding leaves a trace** (`3.84+`): after a member is attached, `cluster.extra.database_reclaim`
  records whether the inventory was collapsed onto the owner (`status`, rows removed) or why it failed.
  A member holding no database rows is normal — the owner holds them; check
  `database_inventory_coverage` before calling it a discovery gap.

## Output Guidance
For statistics or lookup questions, return:

```json
{
  "summary": "中文结论",
  "filters": {},
  "counts": {},
  "items": [],
  "data_quality": [],
  "freshness": {}
}
```

For alert or diagnostic analysis, return:

```json
{
  "scope": {},
  "analysis": {
    "summary": "中文摘要",
    "severity": "low|medium|high|critical",
    "root_cause": "中文根因",
    "evidence": [],
    "recommendations": []
  },
  "freshness": {},
  "diagnostics": []
}
```

Include caveats when evidence is stale, diagnostics are skipped, host evidence is unavailable, or the API returns partial data.

## Failure Handling
- Operation-order POST errors carry `request_status`, `http_status`, `error_code`,
  `invalid_fields`, `retryable=false` and `order_status=unknown` on stderr with a nonzero exit.
  4xx is a rejected request; network/invalid response/5xx is unknown. Neither proves whether
  the original command ran. Read the original order when its ID is known; without an ID,
  ask the DBA to check. Keep the original target and evidence; do not automatically retry,
  replace or re-propose. Upstream error text and inputs are not returned.
- If required config is missing, stop and say which variable is missing.
- If `resolve` returns no matches, say no matching instance/database/alert was found and show the filters used.
- If `context` or `alert-evidence` fails, return whatever earlier evidence is available and mark the result degraded.
- If freshness is stale, lower confidence and include the stale evidence labels.
- If `diagnostics-run` is not authorized or a check is skipped, keep the analysis and report the skipped check separately.
- **A field you expected is not there? Two checks, in this order** (`3.88+`).
  **First confirm the request itself succeeded** — an error body has a different shape, and reading
  it as "the platform has no such field" is reading the wrong object. Then ask `ai-endpoints` for
  that path's `response_fields` (top-level names, derived from the route, so they cannot drift).
  **A field that is absent and a field that is empty are not the same thing**, and `.get()` collapses
  both into `None`: use `"key" in obj`. Real case: `main-chain` puts its rows in `timeline`, not
  `items` — a caller read `.get("items")`, got `None`, and reported "0 rows" next to `total: 855`
  without stopping at the contradiction. **Two numbers that cannot both be true are a signal to
  doubt your own reading first.**
