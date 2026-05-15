"""
Script Writer Agent (Main Agent)
=================================
Uses the DOMTrace produced by the sub-agent (dom_explorer.py) to generate
a precise Playwright TypeScript test script.

Because it receives REAL selectors, ARIA data, and DOM state from each step,
the generated scripts are grounded in what actually exists on the page.
"""

import logging
import re
import time

import boto3
from strands import Agent
from strands.models.bedrock import BedrockModel

log = logging.getLogger(__name__)


# ── System prompt ──────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """\
You are a world-class Test Automation Engineer specializing in Playwright TypeScript.

You receive a structured DOM Trace — a record of a live browser session where each test
step was actually executed and its DOM/ARIA state was captured. Use this evidence to write
a precise, robust Playwright TypeScript test script.

STRICT RULES:
1. Import ONLY `{ test, expect }` from `@playwright/test`.
2. Start with `await page.goto('<TARGET_URL>')`.
3. Use EXACT selectors from the DOMTrace wherever available — do NOT invent selectors.
4. For steps where exploration failed (status=failed/skipped), use the best selector 
   you can infer from the failure_dom, with a comment: // Inferred — exploration failed here
5. For React/SPA pages: after each navigation click, use:
   await page.waitForLoadState('domcontentloaded');
   await page.locator('body').waitFor({ state: 'visible' });
6. For <select> elements ALWAYS use page.selectOption(), never page.fill().
7. Add `await page.waitForLoadState('networkidle')` only for full page navigations.
8. Use expect() assertions to verify expected results.
9. Wrap everything in a SINGLE test() block.
10. Output ONLY raw TypeScript — no markdown, no backticks, no explanation.

SELECTOR PRIORITY (use in this order from DOMTrace evidence):
  data-testid → aria-label → ARIA role → id → name → text → CSS
"""


class ScriptWriter:
    def __init__(self):
        # Fresh boto session + Bedrock client per writer instance so renewed
        # SSO / env credentials are visible without restarting the API process.
        _session = boto3.Session()
        _model = BedrockModel(boto_session=_session)
        self._agent = Agent(
            model=_model,
            system_prompt=SYSTEM_PROMPT,
            callback_handler=None,
        )
        log.info(
            "ScriptWriter initialized region=%s profile=%s",
            _session.region_name or "(default)",
            _session.profile_name or "(default)",
        )

    def generate_script(
        self,
        url: str,
        tc_id: str,
        desc: str,
        steps_text: str,
        expected: str,
        dom_trace: dict,
    ) -> str:
        """
        Generate a Playwright TypeScript script from a DOM trace.

        Args:
            url: Target URL
            tc_id: Test case ID
            desc: Human-readable description
            steps_text: Raw steps text from Excel
            expected: Expected result description
            dom_trace: DOMTrace dict from dom_explorer.explore()

        Returns:
            Raw TypeScript code string
        """
        trace_summary = _format_trace_for_prompt(dom_trace)

        prompt = f"""Generate the Playwright TypeScript test script for this test case.

Target URL: {url}
Test Case ID: {tc_id}
Description: {desc}

Original Steps (from Excel):
{steps_text}

Expected Result:
{expected}

=== DOM TRACE (Live Browser Evidence) ===
Exploration status: {dom_trace.get('status', 'unknown')}
Steps completed: {dom_trace.get('steps_completed', 0)} / {dom_trace.get('total_steps', 0)}
{trace_summary}
{'=== FAILURE CONTEXT ===' if dom_trace.get('failure_step', -1) >= 0 else ''}
{'Exploration stopped at step: ' + str(dom_trace.get('failure_step')) if dom_trace.get('failure_step', -1) >= 0 else ''}
{'Error: ' + dom_trace.get('failure_error', '') if dom_trace.get('failure_error') else ''}
{'DOM at failure point: ' + dom_trace.get('failure_dom', '')[:1500] if dom_trace.get('failure_dom') else ''}

Output ONLY valid TypeScript code that can be saved directly as a .spec.ts file.
"""
        t0 = time.monotonic()
        log.info(
            "[%s] phase=generating prompt_chars=%s trace_steps=%s",
            tc_id,
            len(prompt),
            len(dom_trace.get("steps") or []),
        )
        try:
            response = self._agent(prompt)
        except Exception:
            log.exception("[%s] phase=generating Bedrock/Agent call failed", tc_id)
            raise
        raw = str(response).strip()
        elapsed = time.monotonic() - t0
        log.info("[%s] phase=generating done response_chars=%s elapsed_s=%.2f", tc_id, len(raw), elapsed)

        # Strip any markdown fences the model adds despite instructions
        match = re.search(r"```(?:typescript|ts)?\s*(.*?)```", raw, re.DOTALL)
        if match:
            return match.group(1).strip()

        return raw


def _format_trace_for_prompt(dom_trace: dict) -> str:
    """Convert DOMTrace into a compact, LLM-friendly text block."""
    lines = []
    for step in dom_trace.get("steps", []):
        sn = step.get("step_number", "?")
        instr = step.get("instruction", "")
        status = step.get("status", "?")
        selectors = step.get("selectors_used", [])
        agent_out = step.get("agent_output", "")[:300]
        aria_after = step.get("aria_after", "")[:600]
        dom_after_snippet = step.get("dom_after", "")[:800]

        lines.append(f"--- Step {sn} [{status.upper()}] ---")
        lines.append(f"Instruction: {instr}")
        if selectors:
            lines.append(f"Selectors used: {', '.join(selectors)}")
        if agent_out:
            lines.append(f"Agent output: {agent_out}")
        if aria_after:
            lines.append(f"ARIA after action:\n{aria_after}")
        if dom_after_snippet:
            lines.append(f"DOM after action (partial):\n{dom_after_snippet}")
        if step.get("retry_count", 0) > 0:
            lines.append(f"(Required {step['retry_count']} retries)")
        if step.get("retry_hint"):
            lines.append(f"Retry hint used: {step['retry_hint']}")
        lines.append("")

    return "\n".join(lines)
