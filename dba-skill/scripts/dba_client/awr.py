"""Oracle AWR report read-only commands; invoked through the CLI adapter."""

from __future__ import annotations

import argparse
from typing import Any

_AWR_PARSE_STATUSES = ("ok", "partial")
_AWR_SECTIONS = (
    "findings",
    "top-sql",
    "wait-events",
    "wait-classes",
    "load-profile",
    "time-model",
    "activity",
    "io",
    "segments",
    "sections",
)


def cmd_awr_reports(args: argparse.Namespace, runtime: dict[str, Any]) -> Any:
    """List parsed Oracle AWR reports (v3.171+)."""
    return runtime["_request"](
        "GET",
        "/awr/reports",
        params={
            "instance_id": args.instance_id,
            "dbid": args.dbid,
            "parse_status": args.parse_status,
            "from": args.from_time,
            "to": args.to_time,
            "limit": args.limit,
            "offset": args.offset,
        },
    )


def cmd_awr_report(args: argparse.Namespace, runtime: dict[str, Any]) -> Any:
    """Get one parsed Oracle AWR report or a specific parsed section (v3.171+)."""
    path = f"/awr/reports/{args.report_id}"
    if args.section:
        path = f"{path}/{args.section}"
    return runtime["_request"]("GET", path)


def cmd_awr_compare(args: argparse.Namespace, runtime: dict[str, Any]) -> Any:
    """Compare two parsed Oracle AWR reports (v3.171+)."""
    return runtime["_request"](
        "GET",
        "/awr/reports/compare",
        params={
            "base_id": args.base_id,
            "target_id": args.target_id,
        },
    )


def cmd_awr_diagnoses(args: argparse.Namespace, runtime: dict[str, Any]) -> Any:
    """List AI diagnosis records for one Oracle AWR report (v3.171+)."""
    return runtime["_request"](
        "GET",
        f"/awr/reports/{args.report_id}/diagnoses",
        params={
            "limit": args.limit,
            "offset": args.offset,
        },
    )


def _add_awr_commands(sub, runtime: dict[str, Any]) -> None:
    """Oracle AWR 只读分析。"""
    arep = sub.add_parser(
        "awr-reports",
        help="List parsed Oracle AWR reports with optional instance/dbid/status filters (v3.171+)",
    )
    arep.add_argument("--instance-id", type=runtime["_positive_int"])
    arep.add_argument("--dbid", type=runtime["_positive_int"])
    arep.add_argument("--parse-status", choices=list(_AWR_PARSE_STATUSES))
    arep.add_argument("--from", dest="from_time", help="Lower bound for report end_time (ISO date/datetime)")
    arep.add_argument("--to", dest="to_time", help="Upper bound for report end_time (ISO date/datetime)")
    arep.add_argument("--limit", type=runtime["_positive_int"], default=50)
    arep.add_argument("--offset", type=int)
    arep.set_defaults(func=runtime["cmd_awr_reports"])

    adet = sub.add_parser(
        "awr-report",
        help="Read one parsed Oracle AWR report or a named section (v3.171+)",
    )
    adet.add_argument("--report-id", type=runtime["_positive_int"], required=True)
    adet.add_argument("--section", choices=list(_AWR_SECTIONS))
    adet.set_defaults(func=runtime["cmd_awr_report"])

    acmp = sub.add_parser(
        "awr-compare",
        help="Compare baseline and target Oracle AWR reports side by side (v3.171+)",
    )
    acmp.add_argument("--base-id", type=runtime["_positive_int"], required=True)
    acmp.add_argument("--target-id", type=runtime["_positive_int"], required=True)
    acmp.set_defaults(func=runtime["cmd_awr_compare"])

    adiag = sub.add_parser(
        "awr-diagnoses",
        help="List AI diagnosis records stored for an Oracle AWR report (v3.171+)",
    )
    adiag.add_argument("--report-id", type=runtime["_positive_int"], required=True)
    adiag.add_argument("--limit", type=runtime["_positive_int"], default=20)
    adiag.add_argument("--offset", type=int)
    adiag.set_defaults(func=runtime["cmd_awr_diagnoses"])
