from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class TestRunRequest(BaseModel):
    name: str = Field(..., min_length=1, description="Human-readable test name")
    headless: bool = Field(default=False, description="Run the browser in headless mode")
    steps: List[str] = Field(..., min_length=1, description="Ordered natural-language steps for the agent")


class StepResult(BaseModel):
    step_number: int
    instruction: str
    status: str
    output: Optional[str] = None
    error: Optional[str] = None
    observability: Optional[Dict[str, Any]] = None


class TestRunReport(BaseModel):
    run_id: str
    name: str
    headless: bool
    status: str
    started_at: str
    finished_at: str
    steps: List[StepResult]
    final_result: Optional[str] = None
    final_page_title: Optional[str] = None
    error: Optional[str] = None
    screenshot_path: Optional[str] = None
    screenshot_url: Optional[str] = None
    observability_summary: Optional[Dict[str, Any]] = None


class TestRunSummary(BaseModel):
    run_id: str
    name: str
    status: str
    started_at: str
    finished_at: str
    screenshot_url: Optional[str] = None
