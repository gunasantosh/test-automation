import re
from strands import Agent


SYSTEM_PROMPT = """You are an expert Test Automation Engineer specializing in Playwright with TypeScript.

Your task is to generate a complete, standalone Playwright TypeScript test script from a given test case.

STRICT RULES:
1. Import ONLY `{ test, expect }` from `@playwright/test`.
2. Always use `await page.goto('<TARGET_URL>')` with the exact URL provided.
3. Translate the numbered steps into sequential Playwright actions.
4. Use `expect(...)` assertions to verify the expected result.
5. Do NOT add `import fs from 'fs'` or any extra imports.
6. Wrap the entire test in a single `test('TC_ID: Description', async ({ page }) => { ... });` block.
7. Use `page.locator()`, `page.fill()`, `page.click()`, `page.selectOption()`, `page.waitForURL()` etc. appropriately.
8. Add `await page.waitForLoadState('networkidle')` after navigation clicks.
9. Keep locators robust — prefer `name`, `id`, or `type` attributes.
10. For URL assertions, use partial URL patterns like `/toHaveURL(/reserve/)` — do NOT hardcode full paths like `.php`.
11. Output ONLY the raw TypeScript code. No markdown, no backticks, no explanation text.
"""


class PlaywrightAgent:
    def __init__(self):
        self.agent = Agent(system_prompt=SYSTEM_PROMPT)

    def generate_script(
        self,
        target_url: str,
        tc_id: str,
        desc: str,
        steps: str,
        expected: str,
    ) -> str:
        prompt = f"""Generate the Playwright TypeScript test script for this test case.

Target URL: {target_url}
Test Case ID: {tc_id}
Description: {desc}

Steps:
{steps}

Expected Result:
{expected}

Output ONLY valid TypeScript code that can be saved directly as a .spec.ts file.
"""
        response = self.agent(prompt)
        raw = str(response).strip()

        # Strip markdown fences if the model wraps them anyway
        match = re.search(r"```(?:typescript|ts)?\s*(.*?)```", raw, re.DOTALL)
        if match:
            return match.group(1).strip()

        return raw
