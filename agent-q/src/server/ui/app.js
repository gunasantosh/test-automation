const state = {
    reports: [],
    selectedRunId: null,
};

const elements = {
    form: document.getElementById("test-form"),
    testName: document.getElementById("test-name"),
    headless: document.getElementById("headless"),
    steps: document.getElementById("steps"),
    submitButton: document.getElementById("submit-button"),
    refreshButton: document.getElementById("refresh-button"),
    runMessage: document.getElementById("run-message"),
    reportList: document.getElementById("report-list"),
    reportCount: document.getElementById("report-count"),
    serverStatus: document.getElementById("server-status"),
    reportEmpty: document.getElementById("report-empty"),
    reportView: document.getElementById("report-view"),
    detailName: document.getElementById("detail-name"),
    detailStatus: document.getElementById("detail-status"),
    detailMeta: document.getElementById("detail-meta"),
    detailResult: document.getElementById("detail-result"),
    detailScreenshot: document.getElementById("detail-screenshot"),
    detailScreenshotLink: document.getElementById("detail-screenshot-link"),
    detailSteps: document.getElementById("detail-steps"),
};

function setStatusPill(node, status, fallbackText) {
    node.className = "status-pill";
    const normalized = (status || "neutral").toLowerCase();
    if (normalized === "passed") {
        node.classList.add("status-passed");
    } else if (normalized === "failed") {
        node.classList.add("status-failed");
    } else {
        node.classList.add("status-neutral");
    }
    node.textContent = fallbackText || normalized;
}

function setRunMessage(message, kind) {
    elements.runMessage.className = `run-message ${kind}`;
    elements.runMessage.textContent = message;
    elements.runMessage.classList.remove("hidden");
}

function clearRunMessage() {
    elements.runMessage.className = "run-message hidden";
    elements.runMessage.textContent = "";
}

function formatDate(value) {
    if (!value) {
        return "N/A";
    }
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function buildMetaPill(label, value) {
    return `<span class="meta-pill">${label}: ${value || "N/A"}</span>`;
}

function getStepLines() {
    return elements.steps.value
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean);
}

async function checkHealth() {
    try {
        const response = await fetch("/health");
        if (!response.ok) {
            throw new Error("Health check failed");
        }
        setStatusPill(elements.serverStatus, "passed", "Server ready");
    } catch (error) {
        setStatusPill(elements.serverStatus, "failed", "Server offline");
    }
}

function renderReportList() {
    elements.reportCount.textContent = `${state.reports.length} run${state.reports.length === 1 ? "" : "s"}`;

    if (!state.reports.length) {
        elements.reportList.innerHTML = `<div class="empty-state"><h3>No reports yet</h3><p>Run a test from the left panel and it will show up here.</p></div>`;
        return;
    }

    elements.reportList.innerHTML = state.reports.map((report) => `
        <button class="report-item ${report.run_id === state.selectedRunId ? "active" : ""}" data-run-id="${report.run_id}">
            <div class="report-item-title">${escapeHtml(report.name)}</div>
            <div class="report-item-meta">${escapeHtml(report.status)} · ${escapeHtml(formatDate(report.started_at))}</div>
        </button>
    `).join("");

    elements.reportList.querySelectorAll(".report-item").forEach((node) => {
        node.addEventListener("click", () => selectReport(node.dataset.runId));
    });
}

function renderReportDetail(report) {
    if (!report) {
        elements.reportEmpty.classList.remove("hidden");
        elements.reportView.classList.add("hidden");
        return;
    }

    elements.reportEmpty.classList.add("hidden");
    elements.reportView.classList.remove("hidden");
    elements.detailName.textContent = report.name;
    setStatusPill(elements.detailStatus, report.status);
    elements.detailMeta.innerHTML = [
        buildMetaPill("Run ID", escapeHtml(report.run_id)),
        buildMetaPill("Headless", report.headless ? "Yes" : "No"),
        buildMetaPill("Started", escapeHtml(formatDate(report.started_at))),
        buildMetaPill("Finished", escapeHtml(formatDate(report.finished_at))),
        buildMetaPill("Page title", escapeHtml(report.final_page_title || "N/A")),
    ].join("");
    elements.detailResult.textContent = normalizeDisplayText(report.final_result || report.error || "No final result recorded.");

    if (report.screenshot_url) {
        elements.detailScreenshot.src = report.screenshot_url;
        elements.detailScreenshot.style.display = "block";
        elements.detailScreenshotLink.href = report.screenshot_url;
        elements.detailScreenshotLink.classList.remove("hidden");
    } else {
        elements.detailScreenshot.removeAttribute("src");
        elements.detailScreenshot.style.display = "none";
        elements.detailScreenshotLink.classList.add("hidden");
    }

    elements.detailSteps.innerHTML = report.steps.map((step) => `
        <div class="step-card ${step.status === "failed" ? "failed" : ""}">
            <div class="step-title">
                <span>Step ${step.step_number}</span>
                <span>${escapeHtml(step.status)}</span>
            </div>
            <div class="step-body">${escapeHtml(step.instruction)}</div>
            ${step.output ? `<div class="step-body"><strong>Output:</strong> ${escapeHtml(normalizeDisplayText(step.output))}</div>` : ""}
            ${step.error ? `<div class="step-body"><strong>Error:</strong> ${escapeHtml(normalizeDisplayText(step.error))}</div>` : ""}
        </div>
    `).join("");
}

async function loadReports(preserveSelection = true) {
    const response = await fetch("/api/reports");
    if (!response.ok) {
        throw new Error("Failed to load reports");
    }
    state.reports = await response.json();
    if (!preserveSelection || !state.reports.some((item) => item.run_id === state.selectedRunId)) {
        state.selectedRunId = state.reports[0]?.run_id || null;
    }
    renderReportList();
    if (state.selectedRunId) {
        await selectReport(state.selectedRunId);
    } else {
        renderReportDetail(null);
    }
}

async function selectReport(runId) {
    state.selectedRunId = runId;
    renderReportList();
    const response = await fetch(`/api/reports/${runId}`);
    if (!response.ok) {
        throw new Error("Failed to load report details");
    }
    const report = await response.json();
    renderReportDetail(report);
}

async function submitRun(event) {
    event.preventDefault();
    clearRunMessage();

    const steps = getStepLines();
    if (!steps.length) {
        setRunMessage("Add at least one step before starting a run.", "error");
        return;
    }

    elements.submitButton.disabled = true;

    try {
        const response = await fetch("/api/tests/runs", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify({
                name: elements.testName.value.trim(),
                headless: elements.headless.checked,
                steps,
            }),
        });

        if (!response.ok) {
            const error = await response.text();
            throw new Error(error || "Test run failed");
        }

        const report = await response.json();
        setRunMessage(`Run completed with status: ${report.status}`, report.status === "passed" ? "success" : "error");
        state.selectedRunId = report.run_id;
        await loadReports(true);
    } catch (error) {
        setRunMessage(error.message || "Unable to submit test run.", "error");
    } finally {
        elements.submitButton.disabled = false;
    }
}

function escapeHtml(value) {
    return String(value)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll("\"", "&quot;")
        .replaceAll("'", "&#39;");
}

function normalizeDisplayText(value) {
    if (!value) {
        return "";
    }

    let text = String(value).trim();
    const extracted = extractLegacyPayloadText(text);
    if (extracted) {
        text = extracted;
    }

    text = text.replace(/```[\s\S]*?```/g, "");
    text = text.replace(/\n### [\s\S]*$/m, "");
    text = text.replace(/\n---[\s\S]*$/m, "");
    text = text.replace(/\n>[\s\S]*$/m, "");

    const markers = ["Here is the verified", "Here is the final", "Here is the reusable"];
    for (const marker of markers) {
        if (text.includes(marker)) {
            text = text.split(marker)[0].trim();
        }
    }

    return text.replace(/\s+/g, " ").trim();
}

function extractLegacyPayloadText(text) {
    if (!(text.startsWith("{'role':") || text.startsWith('{"role":'))) {
        return "";
    }

    const patterns = [
        /'text': '([\s\S]*?)'}], 'metadata'/,
        /"text": "([\s\S]*?)"}], "metadata"/,
    ];

    for (const pattern of patterns) {
        const match = text.match(pattern);
        if (match) {
            return match[1]
                .replaceAll("\\n", "\n")
                .replaceAll("\\'", "'")
                .replaceAll('\\"', '"');
        }
    }

    return "";
}

elements.form.addEventListener("submit", submitRun);
elements.refreshButton.addEventListener("click", async () => {
    clearRunMessage();
    try {
        await loadReports(true);
    } catch (error) {
        setRunMessage(error.message || "Unable to refresh reports.", "error");
    }
});

async function bootstrap() {
    await checkHealth();
    try {
        await loadReports(false);
    } catch (error) {
        setRunMessage(error.message || "Unable to load reports.", "error");
    }
}

bootstrap();
