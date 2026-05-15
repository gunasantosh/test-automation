"""
AI Test Automation Platform — FastAPI Backend
=============================================
4-Phase pipeline per test case:
  Phase 0: exploring  → DOM Explorer sub-agent live-walks the website
  Phase 1: generating → Script Writer main-agent produces .spec.ts from DOM trace
  Phase 2: executing  → npx playwright test runs the script
  Phase 3: result     → pass/fail + stats sent to frontend
"""

import logging
import os
import time
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, File, Form, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

import logging_config

logging_config.configure_logging()
log = logging.getLogger(__name__)

from aws_errors import augment_error_message, is_aws_credential_or_token_error
from dom_explorer import explore, parse_steps
from executor import PlaywrightExecutor
from script_writer import ScriptWriter

app = FastAPI(title="AI Test Automation Agent")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

Path("static").mkdir(exist_ok=True)
Path("uploads").mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")

# ── Singleton executor (no cloud credentials) ───────────────────────────────────
_executor: PlaywrightExecutor | None = None


def get_executor() -> PlaywrightExecutor:
    global _executor
    if _executor is None:
        _executor = PlaywrightExecutor()
    return _executor


# ── Routes ─────────────────────────────────────────────────────────────────────


@app.get("/", response_class=HTMLResponse)
async def root():
    html_path = Path("static/index.html")
    if html_path.exists():
        return HTMLResponse(content=html_path.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>static/index.html not found</h1>", status_code=404)


@app.post("/api/upload")
async def upload_file(url: str = Form(...), file: UploadFile = File(...)):
    """Parse uploaded Excel and return test case list."""
    log.info("phase=upload filename=%s url=%s", file.filename, url)
    try:
        content = await file.read()
        save_path = Path("uploads") / file.filename
        save_path.write_bytes(content)

        df = pd.read_excel(save_path)

        required_cols = {
            "Test Case ID",
            "Description",
            "Detailed and Clear Steps",
            "Expected Result",
        }
        missing = required_cols - set(df.columns)
        if missing:
            log.warning("phase=upload missing_columns=%s", missing)
            return {"error": f"Missing columns: {', '.join(missing)}"}

        df = df.fillna("")
        test_cases = df[list(required_cols)].to_dict(orient="records")

        log.info("phase=upload ok rows=%s", len(test_cases))
        return {"test_cases": test_cases, "url": url, "count": len(test_cases)}

    except Exception as e:
        log.exception("phase=upload failed")
        return {"error": str(e)}


# ── WebSocket: main test pipeline ──────────────────────────────────────────────


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    # Fresh ScriptWriter per run → new boto3.Session + Bedrock client (picks up refreshed SSO)
    writer = ScriptWriter()
    executor = get_executor()

    try:
        data = await websocket.receive_json()
        test_cases: list[dict] = data.get("test_cases", [])
        url: str = data.get("url", "")
        headless: bool = data.get("headless", True)

        log.info(
            "ws_run start cases=%s url=%s headless=%s cwd=%s",
            len(test_cases),
            url,
            headless,
            os.getcwd(),
        )
        run_t0 = time.monotonic()

        results = []

        for tc in test_cases:
            tc_id = str(tc.get("Test Case ID", "UNKNOWN"))
            desc = str(tc.get("Description", ""))
            steps_text = str(tc.get("Detailed and Clear Steps", ""))
            expected = str(tc.get("Expected Result", ""))

            # ── Phase 0: Explore ───────────────────────────────────────────────
            await websocket.send_json(
                {
                    "type": "progress",
                    "tc_id": tc_id,
                    "phase": "exploring",
                    "message": f"[{tc_id}] 🔍 Sub-agent opening browser and exploring the page…",
                }
            )

            dom_trace = {}
            try:
                step_list = parse_steps(steps_text)
                log.info("[%s] phase=exploring parsed_steps=%s", tc_id, len(step_list))
                dom_trace = explore(
                    url=url,
                    tc_id=tc_id,
                    steps=step_list,
                    headless=headless,
                )
                explore_status = dom_trace.get("status", "unknown")
                steps_done = dom_trace.get("steps_completed", 0)
                total = dom_trace.get("total_steps", 0)

                await websocket.send_json(
                    {
                        "type": "progress",
                        "tc_id": tc_id,
                        "phase": "exploring",
                        "message": (
                            f"[{tc_id}] ✅ Exploration {explore_status}: "
                            f"{steps_done}/{total} steps captured"
                            + (
                                f" — stopped at step {dom_trace.get('failure_step')}"
                                if explore_status == "partial"
                                else ""
                            )
                        ),
                        "dom_trace_summary": {
                            "status": explore_status,
                            "steps_completed": steps_done,
                            "total_steps": total,
                        },
                    }
                )

            except Exception as e:
                log.exception("[%s] phase=exploring outer_exception", tc_id)
                err = f"DOM exploration crashed: {e}"
                await websocket.send_json(
                    {
                        "type": "progress",
                        "tc_id": tc_id,
                        "phase": "exploring",
                        "message": f"[{tc_id}] ⚠️ {err} — proceeding with empty trace",
                    }
                )
                dom_trace = {
                    "url": url,
                    "tc_id": tc_id,
                    "status": "failed",
                    "steps": [],
                    "steps_completed": 0,
                    "total_steps": 0,
                    "failure_error": err,
                    "failure_dom": "",
                }

            # ── Phase 1: Generate ──────────────────────────────────────────────
            await websocket.send_json(
                {
                    "type": "progress",
                    "tc_id": tc_id,
                    "phase": "generating",
                    "message": f"[{tc_id}] 🤖 Generating Playwright script from DOM trace…",
                }
            )

            script_content = ""
            try:
                script_content = writer.generate_script(
                    url=url,
                    tc_id=tc_id,
                    desc=desc,
                    steps_text=steps_text,
                    expected=expected,
                    dom_trace=dom_trace,
                )
                executor.save_script(tc_id, script_content)
                log.info("[%s] phase=generating saved spec chars=%s", tc_id, len(script_content))

            except Exception as e:
                if is_aws_credential_or_token_error(e):
                    log.warning(
                        "[%s] phase=generating credential_error retrying_with_new_writer",
                        tc_id,
                    )
                    try:
                        writer = ScriptWriter()
                        script_content = writer.generate_script(
                            url=url,
                            tc_id=tc_id,
                            desc=desc,
                            steps_text=steps_text,
                            expected=expected,
                            dom_trace=dom_trace,
                        )
                        executor.save_script(tc_id, script_content)
                        log.info(
                            "[%s] phase=generating ok_after_writer_recreate chars=%s",
                            tc_id,
                            len(script_content),
                        )
                    except Exception as e2:
                        log.exception("[%s] phase=generating failed_after_retry", tc_id)
                        err = augment_error_message(e2)
                        err = f"Script generation failed: {err}"
                        results.append(
                            {
                                "tc_id": tc_id,
                                "description": desc,
                                "status": "error",
                                "script": "",
                                "error": err,
                                "stats": {},
                            }
                        )
                        await websocket.send_json(
                            {"type": "result", "tc_id": tc_id, "status": "error", "error": err}
                        )
                        continue
                else:
                    log.exception("[%s] phase=generating failed", tc_id)
                    err = augment_error_message(e)
                    err = f"Script generation failed: {err}"
                    results.append(
                        {
                            "tc_id": tc_id,
                            "description": desc,
                            "status": "error",
                            "script": "",
                            "error": err,
                            "stats": {},
                        }
                    )
                    await websocket.send_json(
                        {"type": "result", "tc_id": tc_id, "status": "error", "error": err}
                    )
                    continue

            # ── Phase 2: Execute ───────────────────────────────────────────────
            await websocket.send_json(
                {
                    "type": "progress",
                    "tc_id": tc_id,
                    "phase": "executing",
                    "message": f"[{tc_id}] ▶️ Running Playwright test…",
                    "script": script_content,
                }
            )

            exec_t0 = time.monotonic()
            exec_result = executor.execute_test(tc_id)
            log.info(
                "[%s] phase=executing done status=%s elapsed_s=%.2f",
                tc_id,
                exec_result.get("status"),
                time.monotonic() - exec_t0,
            )
            status = exec_result.get("status", "error")
            error = exec_result.get("error", "")
            stats = exec_result.get("stats", {})

            results.append(
                {
                    "tc_id": tc_id,
                    "description": desc,
                    "status": status,
                    "script": script_content,
                    "error": error,
                    "stats": stats,
                    "dom_trace": {
                        "status": dom_trace.get("status"),
                        "steps_completed": dom_trace.get("steps_completed"),
                        "total_steps": dom_trace.get("total_steps"),
                    },
                }
            )
            await websocket.send_json(
                {
                    "type": "result",
                    "tc_id": tc_id,
                    "status": status,
                    "error": error,
                    "stats": stats,
                }
            )

        # ── Consolidated report ────────────────────────────────────────────────
        total = len(results)
        passed = sum(1 for r in results if r["status"] == "passed")
        failed = total - passed

        log.info(
            "ws_run complete elapsed_s=%.2f total=%s passed=%s failed=%s",
            time.monotonic() - run_t0,
            total,
            passed,
            failed,
        )

        await websocket.send_json(
            {
                "type": "complete",
                "results": results,
                "summary": {"total": total, "passed": passed, "failed": failed},
            }
        )

    except WebSocketDisconnect:
        log.info("WebSocket client disconnected.")
    except Exception:
        log.exception("WebSocket pipeline error")
        try:
            await websocket.send_json(
                {
                    "type": "error",
                    "message": "Server error during test execution.",
                }
            )
        except Exception:
            pass
