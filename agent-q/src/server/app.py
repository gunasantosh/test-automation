import os

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from src.server.report_store import REPORTS_DIR, ensure_report_dirs, list_reports, load_report
from src.server.schemas import TestRunReport, TestRunRequest, TestRunSummary
from src.server.test_runner import run_web_test


app = FastAPI(title="Agent Q Server", version="1.0.0")
UI_DIR = os.path.join(os.path.dirname(__file__), "ui")

test_router = APIRouter(prefix="/api/tests", tags=["tests"])
reports_router = APIRouter(prefix="/api/reports", tags=["reports"])


@app.get("/")
def dashboard() -> FileResponse:
    return FileResponse(os.path.join(UI_DIR, "index.html"))


@app.get("/observability")
def observability_dashboard() -> FileResponse:
    return FileResponse(os.path.join(UI_DIR, "observability.html"))


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@test_router.post("/runs", response_model=TestRunReport)
def create_test_run(test_request: TestRunRequest) -> TestRunReport:
    return run_web_test(test_request)


@reports_router.get("", response_model=list[TestRunSummary])
def get_reports() -> list[TestRunSummary]:
    return list_reports()


@reports_router.get("/{run_id}", response_model=TestRunReport)
def get_report(run_id: str) -> TestRunReport:
    report = load_report(run_id)
    if report is None:
        raise HTTPException(status_code=404, detail=f"Report '{run_id}' was not found")
    return report


ensure_report_dirs()
app.include_router(test_router)
app.include_router(reports_router)
app.mount("/ui", StaticFiles(directory=UI_DIR), name="ui")
app.mount("/artifacts", StaticFiles(directory=REPORTS_DIR), name="artifacts")
