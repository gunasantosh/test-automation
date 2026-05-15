import json
import os
from typing import List, Optional

from definitions import root_dir
from src.server.schemas import TestRunReport, TestRunSummary


REPORTS_DIR = os.path.join(root_dir, "reports")
SCREENSHOTS_DIR = os.path.join(REPORTS_DIR, "screenshots")


def ensure_report_dirs() -> None:
    os.makedirs(REPORTS_DIR, exist_ok=True)
    os.makedirs(SCREENSHOTS_DIR, exist_ok=True)


def get_report_path(run_id: str) -> str:
    ensure_report_dirs()
    return os.path.join(REPORTS_DIR, f"{run_id}.json")


def get_screenshot_path(run_id: str) -> str:
    ensure_report_dirs()
    return os.path.join(SCREENSHOTS_DIR, f"{run_id}.png")


def save_report(report: TestRunReport) -> None:
    ensure_report_dirs()
    with open(get_report_path(report.run_id), "w", encoding="utf-8") as file:
        json.dump(report.model_dump(), file, indent=4)


def load_report(run_id: str) -> Optional[TestRunReport]:
    report_path = get_report_path(run_id)
    if not os.path.exists(report_path):
        return None
    with open(report_path, "r", encoding="utf-8") as file:
        return TestRunReport(**json.load(file))


def list_reports() -> List[TestRunSummary]:
    ensure_report_dirs()
    summaries: List[TestRunSummary] = []
    for file_name in os.listdir(REPORTS_DIR):
        if not file_name.endswith(".json"):
            continue
        run_id = file_name[:-5]
        report = load_report(run_id)
        if report is None:
            continue
        summaries.append(
            TestRunSummary(
                run_id=report.run_id,
                name=report.name,
                status=report.status,
                started_at=report.started_at,
                finished_at=report.finished_at,
                screenshot_url=report.screenshot_url,
            )
        )
    summaries.sort(key=lambda item: item.started_at, reverse=True)
    return summaries

