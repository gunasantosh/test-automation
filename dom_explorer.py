"""
DOM Explorer Sub-Agent
======================
A Strands-based sub-agent that operates a real Chromium browser to walk through
test case steps, capturing live DOM snapshots and ARIA data at each point.

Architecture:
  - Uses ThreadSafePage (from agent-q) for thread-safe Playwright operations
  - Each step is given to a fresh WebAgent which sees the current page HTML before acting
  - On step failure, the main agent receives a "retry hint" back, tries up to MAX_RETRIES=3
  - After 3 failures on same step, exploration stops with partial trace

Returns a DOMTrace dict consumed by the script-writing Main Agent.
"""

import logging
import re
import sys
import os
import time
from dataclasses import dataclass, field, asdict

import boto3
from strands import Agent
from strands.models.bedrock import BedrockModel

# ── Make agent-q importable ────────────────────────────────────────────────────
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "agent-q"))

from src.agent.web_agent.thread_safe_page import ThreadSafePage
from src.agent.web_agent.web_tools import (
    goto_url, get_page_html, fill_element, click_element,
    select_option, get_aria_snapshot, count_elements,
    is_element_visible, get_element_inner_text,
    ctx as web_ctx,
)
from src.agent.web_agent.sanitizer import sanitize_html

log = logging.getLogger(__name__)

MAX_RETRIES = 3  # per step

# ── Data model for a single explored step ─────────────────────────────────────

@dataclass
class StepTrace:
    step_number: int
    instruction: str
    status: str            # "success" | "failed" | "skipped"
    dom_before: str = ""   # sanitized HTML before action
    dom_after: str = ""    # sanitized HTML after action
    aria_before: str = ""  # ARIA snapshot before action
    aria_after: str = ""   # ARIA snapshot after action
    selectors_used: list = field(default_factory=list)   # extracted from agent output
    agent_output: str = ""
    error: str = ""
    retry_count: int = 0
    retry_hint: str = ""   # suggestion from main agent on what to try instead


@dataclass
class DOMTrace:
    url: str
    tc_id: str
    steps_completed: int
    total_steps: int
    status: str            # "complete" | "partial" | "failed"
    failure_step: int = -1
    failure_dom: str = ""  # DOM at the point of failure (for main agent context)
    failure_error: str = ""
    steps: list = field(default_factory=list)  # list of StepTrace dicts


# ── Selector extraction helper ─────────────────────────────────────────────────

_SELECTOR_PATTERNS = [
    # CSS selectors the agent tends to emit in tool arguments
    r"['\"]([#.\[][\w\-\[\]='\". >:]+)['\"]",
    # role-based
    r"['\"]internal:role=[\w\[\]=\" ]+['\"]",
    # text selector
    r"['\"]text=[^'\"]+['\"]",
    # aria-label
    r"aria-label=['\"][^'\"]+['\"]",
    # id
    r'id=["\'][^"\']+["\']',
    # name attr
    r'name=["\'][^"\']+["\']',
    # data-testid
    r'data-testid=["\'][^"\']+["\']',
]

def _extract_selectors(text: str) -> list[str]:
    found = set()
    for pattern in _SELECTOR_PATTERNS:
        for m in re.findall(pattern, text):
            cleaned = m.strip("'\"")
            if len(cleaned) > 2:
                found.add(cleaned)
    return list(found)


# ── Sub-agent system prompt ────────────────────────────────────────────────────

_SUB_AGENT_SYSTEM = """You are a Web Automation Expert operating a live Chromium browser.

Your job: execute ONE test step instruction on the current page and report exactly what you did.

RULES:
1. Before acting, observe the current DOM (already provided as context).
2. Use the available browser tools: goto_url, fill_element, click_element, select_option, 
   is_element_visible, count_elements, get_element_inner_text, get_aria_snapshot.
3. Prefer selectors in this priority order:
   a. data-testid / data-test-id attributes
   b. aria-label (use: [aria-label="..."])
   c. ARIA role (use: internal:role=button[name="Submit"])
   d. id attribute (use: #element-id)
   e. name attribute (use: [name="fieldname"])
   f. visible text (use: text=Submit)
4. For React SPAs: after clicking navigation elements, call get_aria_snapshot to confirm 
   the new page state before reporting done.
5. For <select> dropdowns ALWAYS use select_option tool, never fill_element.
6. NEVER fabricate results. If you cannot complete the step, report exactly what failed 
   and what DOM state you see.
7. End your response with:
   DONE: <one-line summary of what was accomplished>
   OR
   FAILED: <exact error> | DOM_CLUE: <the relevant HTML snippet that may help>
"""


def _build_sub_agent(page: ThreadSafePage) -> Agent:
    """Create a fresh sub-agent bound to the given page."""
    # Bind the page into the web_tools module context
    web_ctx["page"] = page

    session = boto3.Session()
    model = BedrockModel(boto_session=session)
    return Agent(
        model=model,
        system_prompt=_SUB_AGENT_SYSTEM,
        tools=[
            goto_url, get_page_html, fill_element, click_element,
            select_option, get_aria_snapshot, count_elements,
            is_element_visible, get_element_inner_text,
        ],
        callback_handler=None,  # silent — we capture output programmatically
    )


# ── Main Orchestrator Agent (retry advisor) ───────────────────────────────────

_RETRY_ADVISOR_SYSTEM = """You are a Playwright Test Automation Advisor.

A browser sub-agent failed to execute a test step. 
You receive:
- The original step instruction
- The error it encountered
- The DOM HTML at the point of failure
- The retry attempt number

Your job: suggest a DIFFERENT, more robust approach for the sub-agent to try.
Be specific. Suggest an exact alternative Playwright selector or action approach.

Output format (plain text, no markdown):
RETRY_INSTRUCTION: <revised step instruction with specific alternative selector/approach>
"""

def _ask_for_retry_hint(
    advisor: Agent,
    instruction: str,
    error: str,
    failure_dom: str,
    attempt: int,
    tc_id: str,
    step_num: int,
) -> str:
    """Ask the retry advisor for an alternative approach."""
    prompt = f"""
Step instruction: {instruction}
Error encountered: {error}
Retry attempt: {attempt} of {MAX_RETRIES}
DOM at failure point (truncated):
{failure_dom[:3000]}

Suggest a better approach.
"""
    t0 = time.monotonic()
    log.info(
        "[%s] phase=exploring step=%s retry_advisor_call attempt=%s",
        tc_id,
        step_num,
        attempt,
    )
    try:
        result = advisor(prompt)
        text = str(result).strip()
        elapsed = time.monotonic() - t0
        log.info(
            "[%s] phase=exploring step=%s retry_advisor_ok elapsed_s=%.2f chars=%s",
            tc_id,
            step_num,
            elapsed,
            len(text),
        )
        # Extract the RETRY_INSTRUCTION line
        match = re.search(r"RETRY_INSTRUCTION:\s*(.+)", text, re.IGNORECASE)
        if match:
            return match.group(1).strip()
        return text[:500]  # fallback: return raw
    except Exception as e:
        log.exception(
            "[%s] phase=exploring step=%s retry_advisor_failed attempt=%s",
            tc_id,
            step_num,
            attempt,
        )
        return f"(advisor error: {e})"


# ── Core exploration logic ────────────────────────────────────────────────────

def explore(
    url: str,
    tc_id: str,
    steps: list[str],
    headless: bool = True,
) -> dict:
    """
    Main entry point. Opens a browser, walks each step using the sub-agent,
    returns a DOMTrace dict.

    Args:
        url: Target URL to test
        tc_id: Test case ID (for logging)
        steps: List of natural-language step instructions
        headless: Whether to run the browser headlessly

    Returns:
        DOMTrace as a plain dict (JSON-serializable)
    """
    trace = DOMTrace(
        url=url,
        tc_id=tc_id,
        steps_completed=0,
        total_steps=len(steps),
        status="complete",
    )

    page = None
    explore_t0 = time.monotonic()
    try:
        adv_session = boto3.Session()
        retry_model = BedrockModel(boto_session=adv_session)
        retry_advisor = Agent(
            model=retry_model,
            system_prompt=_RETRY_ADVISOR_SYSTEM,
            callback_handler=None,
        )
        log.info(
            "[%s] phase=exploring start headless=%s steps=%s bedrock_region=%s",
            tc_id,
            headless,
            len(steps),
            adv_session.region_name or os.environ.get("AWS_REGION", "(env default)"),
        )

        page = ThreadSafePage(headless=headless)

        # Navigate to target URL first
        page.goto(url)
        log.info("[%s] phase=exploring navigated url=%s", tc_id, url)

        for step_num, instruction in enumerate(steps, start=1):
            step_trace = StepTrace(
                step_number=step_num,
                instruction=instruction,
                status="pending",
            )

            success = False
            for attempt in range(1, MAX_RETRIES + 1):
                step_trace.retry_count = attempt - 1

                # If we have a retry hint from a previous failed attempt, modify the instruction
                effective_instruction = instruction
                if step_trace.retry_hint:
                    effective_instruction = step_trace.retry_hint
                    log.info(f"[{tc_id}] Step {step_num} retry {attempt}: using hint: {effective_instruction[:100]}")

                try:
                    # Capture DOM + ARIA *before* the action
                    dom_before = sanitize_html(page.content())
                    try:
                        aria_before = page.aria_snapshot()
                    except Exception:
                        aria_before = ""

                    if attempt == 1:
                        step_trace.dom_before = dom_before
                        step_trace.aria_before = aria_before

                    # Run the sub-agent on this step
                    sub_agent = _build_sub_agent(page)
                    context_prompt = (
                        f"Current page DOM:\n{dom_before[:4000]}\n\n"
                        f"Step to execute: {effective_instruction}"
                    )
                    step_t0 = time.monotonic()
                    log.info(
                        "[%s] phase=exploring step=%s/%s sub_agent_invoke attempt=%s dom_before_chars=%s",
                        tc_id,
                        step_num,
                        len(steps),
                        attempt,
                        len(dom_before),
                    )
                    agent_result = sub_agent(context_prompt)
                    agent_output = str(agent_result).strip()
                    log.info(
                        "[%s] phase=exploring step=%s sub_agent_done elapsed_s=%.2f output_chars=%s",
                        tc_id,
                        step_num,
                        time.monotonic() - step_t0,
                        len(agent_output),
                    )

                    # Check if the agent reported failure
                    if re.search(r"^FAILED:", agent_output, re.IGNORECASE | re.MULTILINE):
                        raise RuntimeError(agent_output)

                    # Capture DOM + ARIA *after* the action
                    dom_after = sanitize_html(page.content())
                    try:
                        aria_after = page.aria_snapshot()
                    except Exception:
                        aria_after = ""

                    step_trace.dom_after = dom_after
                    step_trace.aria_after = aria_after
                    step_trace.agent_output = agent_output
                    step_trace.selectors_used = _extract_selectors(agent_output)
                    step_trace.status = "success"
                    success = True
                    log.info(f"[{tc_id}] Step {step_num} succeeded on attempt {attempt}")
                    break  # exit retry loop

                except Exception as exc:
                    err_msg = str(exc)
                    log.warning(f"[{tc_id}] Step {step_num} attempt {attempt} FAILED: {err_msg[:200]}")

                    # Capture failure DOM
                    try:
                        failure_dom = sanitize_html(page.content())
                    except Exception:
                        failure_dom = "(could not capture DOM)"

                    step_trace.error = err_msg
                    step_trace.retry_count = attempt

                    if attempt < MAX_RETRIES:
                        # Ask the retry advisor for a better approach
                        hint = _ask_for_retry_hint(
                            retry_advisor,
                            instruction=instruction,
                            error=err_msg,
                            failure_dom=failure_dom,
                            attempt=attempt,
                            tc_id=tc_id,
                            step_num=step_num,
                        )
                        step_trace.retry_hint = hint
                        log.info(f"[{tc_id}] Retry hint for step {step_num}: {hint[:120]}")
                    else:
                        # Exhausted retries — record and stop exploration
                        step_trace.status = "failed"
                        try:
                            final_dom = sanitize_html(page.content())
                        except Exception:
                            final_dom = "(could not capture DOM)"

                        trace.status = "partial"
                        trace.failure_step = step_num
                        trace.failure_dom = final_dom
                        trace.failure_error = err_msg
                        trace.steps.append(asdict(step_trace))
                        log.error(f"[{tc_id}] Step {step_num} exhausted {MAX_RETRIES} retries. Stopping exploration.")
                        # Return partial trace immediately
                        trace.steps_completed = step_num - 1
                        return asdict(trace)

            if success:
                trace.steps.append(asdict(step_trace))
                trace.steps_completed = step_num

        log.info(
            "[%s] phase=exploring complete steps=%s/%s elapsed_s=%.2f",
            tc_id,
            trace.steps_completed,
            trace.total_steps,
            time.monotonic() - explore_t0,
        )

    except Exception as exc:
        log.exception("[%s] phase=exploring crashed elapsed_s=%.2f", tc_id, time.monotonic() - explore_t0)
        trace.status = "failed"
        trace.failure_error = str(exc)
        trace.failure_step = 0

    finally:
        if page is not None:
            try:
                page.close()
            except Exception:
                pass

    return asdict(trace)


def parse_steps(steps_text: str) -> list[str]:
    """
    Parse a numbered-step block (from Excel) into a list of step strings.
    Handles formats like:
      1. Click the login button
      2. Enter email in the field
    Or newline-separated plain steps.
    """
    lines = steps_text.strip().splitlines()
    parsed = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        # Strip leading numbering like "1." or "1)"
        cleaned = re.sub(r"^\d+[\.\)]\s*", "", line)
        if cleaned:
            parsed.append(cleaned)
    return parsed if parsed else [steps_text.strip()]
