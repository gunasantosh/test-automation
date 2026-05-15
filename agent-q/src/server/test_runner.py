import os
import re
import traceback
import uuid
from datetime import datetime, timezone
from typing import List

from src.agent.web_agent.thread_safe_page import ThreadSafePage
from src.agent.web_agent.web_agent import WebAgent
from src.server.report_store import get_screenshot_path, save_report
from src.server.schemas import StepResult, TestRunReport, TestRunRequest


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _to_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return _clean_agent_text(value)
    if isinstance(value, dict):
        text = _extract_text_from_dict(value)
        return _clean_agent_text(text or str(value))
    if isinstance(value, list):
        parts = [_to_text(item) for item in value]
        return _clean_agent_text("\n".join(part for part in parts if part))
    return _clean_agent_text(str(value))


def _extract_text_from_dict(value: dict) -> str:
    if "content" in value and isinstance(value["content"], list):
        parts = []
        for item in value["content"]:
            if isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
        if parts:
            return "\n".join(parts)
    if "text" in value:
        return str(value["text"])
    return ""


def _clean_agent_text(text: str) -> str:
    if not text:
        return ""

    cleaned = text.replace("\r\n", "\n").strip()

    if cleaned.startswith("{'role':") or cleaned.startswith('{"role":'):
        extracted = _extract_legacy_text_blob(cleaned)
        if extracted:
            cleaned = extracted

    cleaned = re.sub(r"```[\s\S]*?```", "", cleaned)
    cleaned = re.sub(r"\n### [\s\S]*$", "", cleaned)
    cleaned = re.sub(r"\n---[\s\S]*$", "", cleaned)
    cleaned = re.sub(r"\n>[\s\S]*$", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    marker = "Here is the verified"
    if marker in cleaned:
        cleaned = cleaned.split(marker, 1)[0].strip()

    marker = "Here is the final"
    if marker in cleaned:
        cleaned = cleaned.split(marker, 1)[0].strip()

    return cleaned


def _extract_legacy_text_blob(text: str) -> str:
    patterns = [
        r"'text': '([\s\S]*?)'}], 'metadata'",
        r'"text": "([\s\S]*?)"}], "metadata"',
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            raw = match.group(1)
            raw = raw.replace("\\n", "\n").replace("\\'", "'").replace('\\"', '"')
            return raw
    return text


def _extract_observability(agent_result: object) -> dict:
    if agent_result is None or not hasattr(agent_result, "metrics"):
        return {}

    try:
        summary = agent_result.metrics.get_summary()
    except Exception as exc:
        return {"error": f"Unable to extract metrics: {exc}"}

    return summary if isinstance(summary, dict) else {"summary": summary}


def _build_report_observability(step_results: List[StepResult]) -> dict:
    totals = {
        "inputTokens": 0,
        "outputTokens": 0,
        "totalTokens": 0,
        "latencyMs": 0,
        "total_cycles": 0,
        "total_duration": 0,
        "step_count": len(step_results),
        "steps_with_observability": 0,
    }
    tool_usage = {}
    traces = []

    for step in step_results:
        observability = step.observability or {}
        if not observability:
            continue
        totals["steps_with_observability"] += 1

        usage = observability.get("accumulated_usage", {})
        metrics = observability.get("accumulated_metrics", {})

        totals["inputTokens"] += int(usage.get("inputTokens", 0) or 0)
        totals["outputTokens"] += int(usage.get("outputTokens", 0) or 0)
        totals["totalTokens"] += int(usage.get("totalTokens", 0) or 0)
        totals["latencyMs"] += int(metrics.get("latencyMs", 0) or 0)
        totals["total_cycles"] += int(observability.get("total_cycles", 0) or 0)
        totals["total_duration"] += float(observability.get("total_duration", 0) or 0)

        for tool_name, tool_data in observability.get("tool_usage", {}).items():
            existing = tool_usage.setdefault(
                tool_name,
                {
                    "call_count": 0,
                    "success_count": 0,
                    "error_count": 0,
                    "total_time": 0.0,
                }
            )
            stats = tool_data.get("execution_stats", {})
            existing["call_count"] += int(stats.get("call_count", 0) or 0)
            existing["success_count"] += int(stats.get("success_count", 0) or 0)
            existing["error_count"] += int(stats.get("error_count", 0) or 0)
            existing["total_time"] += float(stats.get("total_time", 0) or 0)

        traces.append(
            {
                "step_number": step.step_number,
                "instruction": step.instruction,
                "traces": observability.get("traces", []),
            }
        )

    return {
        "totals": totals,
        "tool_usage": tool_usage,
        "step_traces": traces,
    }


def _observability_indicates_failure(observability: dict) -> bool:
    tool_usage = observability.get("tool_usage", {})
    if not tool_usage:
        return False

    success_count = 0
    error_count = 0
    for tool_data in tool_usage.values():
        stats = tool_data.get("execution_stats", {})
        success_count += int(stats.get("success_count", 0) or 0)
        error_count += int(stats.get("error_count", 0) or 0)

    return error_count > 0 and success_count == 0


def run_web_test(test_request: TestRunRequest) -> TestRunReport:
    run_id = str(uuid.uuid4())
    started_at = _utc_now()
    step_results: List[StepResult] = []
    screenshot_path = get_screenshot_path(run_id)
    page = None
    final_result = None
    final_page_title = None
    status = "passed"
    error_message = None

    try:
        page = ThreadSafePage(headless=test_request.headless)
        for index, instruction in enumerate(test_request.steps, start=1):
            try:
                agent = WebAgent(page, enable_code_store=False)
                agent.init_agent()
                task_result = agent.do_with_result(instruction, force_regenerate=True)
                output = task_result["output"]
                observability = _extract_observability(task_result.get("agent_result"))
                if _observability_indicates_failure(observability):
                    status = "failed"
                    error_message = "All tool calls failed during step execution"
                    step_results.append(
                        StepResult(
                            step_number=index,
                            instruction=instruction,
                            status="failed",
                            output=_to_text(output),
                            error=error_message,
                            observability=observability or None,
                        )
                    )
                    break
                step_results.append(
                    StepResult(
                        step_number=index,
                        instruction=instruction,
                        status="passed",
                        output=_to_text(output),
                        observability=observability or None,
                    )
                )
                final_result = _to_text(output) or final_result
            except Exception as exc:
                status = "failed"
                error_message = f"{type(exc).__name__}: {exc}"
                step_results.append(
                    StepResult(
                        step_number=index,
                        instruction=instruction,
                        status="failed",
                        error=error_message,
                    )
                )
                break

        try:
            final_page_title = page.title()
        except Exception:
            final_page_title = None

        try:
            if page is not None:
                page.screenshot(screenshot_path, full_page=True)
        except Exception as exc:
            screenshot_path = None
            if status == "passed":
                status = "failed"
                error_message = f"ScreenshotError: {exc}"

    except Exception as exc:
        status = "failed"
        error_message = f"{type(exc).__name__}: {exc}"
        if not step_results:
            step_results.append(
                StepResult(
                    step_number=0,
                    instruction="Test setup",
                    status="failed",
                    error=f"{error_message}\n{traceback.format_exc()}",
                )
            )
        if page is not None:
            try:
                page.screenshot(screenshot_path, full_page=True)
            except Exception:
                screenshot_path = None
    finally:
        if page is not None:
            page.close()

    finished_at = _utc_now()
    relative_screenshot_path = None
    screenshot_url = None
    if screenshot_path and os.path.exists(screenshot_path):
        relative_screenshot_path = os.path.relpath(screenshot_path)
        screenshot_url = f"/artifacts/screenshots/{os.path.basename(screenshot_path)}"

    report = TestRunReport(
        run_id=run_id,
        name=test_request.name,
        headless=test_request.headless,
        status=status,
        started_at=started_at,
        finished_at=finished_at,
        steps=step_results,
        final_result=final_result,
        final_page_title=final_page_title,
        error=error_message,
        screenshot_path=relative_screenshot_path,
        screenshot_url=screenshot_url,
        observability_summary=_build_report_observability(step_results),
    )
    save_report(report)
    return report
