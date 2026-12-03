"""Inspection report and schedule read-only commands; invoked through the CLI adapter."""

from __future__ import annotations

import argparse
from typing import Any


def cmd_inspection_reports(args: argparse.Namespace, runtime: dict[str, Any]) -> Any:
    """List generated inspection reports (v3.172+ trigger_source/push_error included)."""
    return runtime["_request"](
        "GET",
        "/reports/inspection",
        params={
            "limit": args.limit,
            "offset": args.offset,
        },
    )


def cmd_inspection_report(args: argparse.Namespace, runtime: dict[str, Any]) -> Any:
    """Get one full inspection report by id."""
    return runtime["_request"]("GET", f"/reports/inspection/{args.report_id}")


def cmd_inspection_schedule(args: argparse.Namespace, runtime: dict[str, Any]) -> Any:
    """Read active weekly inspection schedule, push target, and next run time (v3.172+)."""
    return runtime["_request"]("GET", "/reports/inspection/schedule")


def _add_inspection_commands(sub, runtime: dict[str, Any]) -> None:
    """巡检周报与自动推送排期。"""
    ireps = sub.add_parser(
        "inspection-reports",
        help="List inspection reports with status, narrative, and push metadata",
    )
    ireps.add_argument("--limit", type=runtime["_positive_int"], default=50)
    ireps.add_argument("--offset", type=int)
    ireps.set_defaults(func=runtime["cmd_inspection_reports"])

    irep = sub.add_parser(
        "inspection-report",
        help="Read one full inspection report including facts and narrative",
    )
    irep.add_argument("--report-id", type=runtime["_positive_int"], required=True)
    irep.set_defaults(func=runtime["cmd_inspection_report"])

    isch = sub.add_parser(
        "inspection-schedule",
        help="Read configured weekly inspection schedule, webhook target, and next run (v3.172+)",
    )
    isch.set_defaults(func=runtime["cmd_inspection_schedule"])
