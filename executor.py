import json
import logging
import os
import subprocess
import time
from pathlib import Path

log = logging.getLogger(__name__)


class PlaywrightExecutor:
    def __init__(self, base_dir: str = "playwright_tests"):
        self.base_dir = Path(base_dir).resolve()
        self.tests_dir = self.base_dir / "tests"
        self.tests_dir.mkdir(parents=True, exist_ok=True)

    def save_script(self, tc_id: str, script_content: str) -> Path:
        filepath = self.tests_dir / f"{tc_id}.spec.ts"
        filepath.write_text(script_content, encoding="utf-8")
        log.info("[%s] phase=generating wrote %s bytes=%s", tc_id, filepath, len(script_content))
        return filepath

    def execute_test(self, tc_id: str) -> dict:
        spec_file = f"tests/{tc_id}.spec.ts"
        report_file = self.base_dir / f"report_{tc_id}.json"

        env = os.environ.copy()
        env["PLAYWRIGHT_JSON_OUTPUT_NAME"] = str(report_file)

        cmd = f'npx playwright test "{spec_file}" --reporter=json'

        try:
            log.info("[%s] phase=executing cmd=%s cwd=%s", tc_id, cmd, self.base_dir)
            t0 = time.monotonic()
            result = subprocess.run(
                cmd,
                cwd=str(self.base_dir),
                env=env,
                capture_output=True,
                text=True,
                shell=True,
                timeout=120,
            )
            elapsed = time.monotonic() - t0
            log.info(
                "[%s] phase=executing subprocess returncode=%s elapsed_s=%.2f stderr_chars=%s stdout_chars=%s",
                tc_id,
                result.returncode,
                elapsed,
                len(result.stderr or ""),
                len(result.stdout or ""),
            )
            if result.stderr:
                log.debug("[%s] phase=executing stderr_tail=%s", tc_id, (result.stderr[-1500:]))

            if report_file.exists():
                data = json.loads(report_file.read_text(encoding="utf-8"))

                stats = data.get("stats", {})
                expected_count = stats.get("expected", 0)
                unexpected_count = stats.get("unexpected", 0)

                # Determine status from stats (most reliable)
                passed = expected_count > 0 and unexpected_count == 0

                # Extract error message from the first failed test result
                error_msg = ""
                if not passed:
                    try:
                        suites = data.get("suites", [])
                        if suites:
                            for spec in suites[0].get("specs", []):
                                for test in spec.get("tests", []):
                                    for res in test.get("results", []):
                                        if res.get("status") not in ("passed", "expected"):
                                            errors = res.get("errors", [])
                                            if errors:
                                                error_msg = errors[0].get("message", "")
                                            break
                    except Exception:
                        error_msg = "Could not parse error details."

                out = {
                    "status": "passed" if passed else "failed",
                    "stats": stats,
                    "error": error_msg,
                    "stdout": result.stdout[-2000:] if result.stdout else "",
                }
                log.info("[%s] phase=executing result status=%s stats=%s", tc_id, out["status"], stats)
                return out
            else:
                err_tail = (
                    result.stderr or result.stdout or "No report generated. Playwright may not be installed."
                )[-2000:]
                log.warning("[%s] phase=executing no_json_report returncode=%s", tc_id, result.returncode)
                return {
                    "status": "error",
                    "stats": {},
                    "error": err_tail,
                    "stdout": "",
                }

        except subprocess.TimeoutExpired:
            log.error("[%s] phase=executing timeout", tc_id)
            return {
                "status": "error",
                "stats": {},
                "error": "Test execution timed out after 120 seconds.",
                "stdout": "",
            }
        except Exception as e:
            log.exception("[%s] phase=executing exception", tc_id)
            return {
                "status": "error",
                "stats": {},
                "error": str(e),
                "stdout": "",
            }
