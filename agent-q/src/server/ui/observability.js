const state = {
    reports: [],
    selectedRunId: null,
};

const elements = {
    runList: document.getElementById("observability-run-list"),
    count: document.getElementById("observability-count"),
    empty: document.getElementById("observability-empty"),
    view: document.getElementById("observability-view"),
    detailName: document.getElementById("obs-detail-name"),
    detailStatus: document.getElementById("obs-detail-status"),
    detailMeta: document.getElementById("obs-detail-meta"),
    metricGrid: document.getElementById("obs-metric-grid"),
    toolUsage: document.getElementById("obs-tool-usage"),
    stepMetrics: document.getElementById("obs-step-metrics"),
    traces: document.getElementById("obs-traces"),
    refresh: document.getElementById("refresh-observability"),
};

function escapeHtml(value) {
    return String(value)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll("\"", "&quot;")
        .replaceAll("'", "&#39;");
}

function formatDate(value) {
    if (!value) {
        return "N/A";
    }
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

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

function buildMetaPill(label, value) {
    return `<span class="meta-pill">${label}: ${escapeHtml(value || "N/A")}</span>`;
}

function renderRunList() {
    elements.count.textContent = `${state.reports.length} run${state.reports.length === 1 ? "" : "s"}`;

    if (!state.reports.length) {
        elements.runList.innerHTML = `<div class="empty-state"><h3>No observability data yet</h3><p>Run a test first, then metrics will appear here.</p></div>`;
        return;
    }

    elements.runList.innerHTML = state.reports.map((report) => `
        <button class="report-item ${report.run_id === state.selectedRunId ? "active" : ""}" data-run-id="${report.run_id}">
            <div class="report-item-title">${escapeHtml(report.name)}</div>
            <div class="report-item-meta">${escapeHtml(report.status)} · ${escapeHtml(formatDate(report.started_at))}</div>
        </button>
    `).join("");

    elements.runList.querySelectorAll(".report-item").forEach((node) => {
        node.addEventListener("click", () => selectRun(node.dataset.runId));
    });
}

function renderObservability(report) {
    if (!report) {
        elements.empty.classList.remove("hidden");
        elements.view.classList.add("hidden");
        return;
    }

    const summary = report.observability_summary || {};
    const totals = summary.totals || {};
    const tools = summary.tool_usage || {};
    const stepMetrics = report.steps || [];

    elements.empty.classList.add("hidden");
    elements.view.classList.remove("hidden");
    elements.detailName.textContent = report.name;
    setStatusPill(elements.detailStatus, report.status);
    elements.detailMeta.innerHTML = [
        buildMetaPill("Run ID", report.run_id),
        buildMetaPill("Started", formatDate(report.started_at)),
        buildMetaPill("Finished", formatDate(report.finished_at)),
        buildMetaPill("Page title", report.final_page_title || "N/A"),
    ].join("");

    const metrics = [
        ["Input tokens", totals.inputTokens ?? 0],
        ["Output tokens", totals.outputTokens ?? 0],
        ["Total tokens", totals.totalTokens ?? 0],
        ["Latency ms", totals.latencyMs ?? 0],
        ["Cycles", totals.total_cycles ?? 0],
        ["Duration s", Number(totals.total_duration ?? 0).toFixed(2)],
    ];

    elements.metricGrid.innerHTML = metrics.map(([label, value]) => `
        <div class="metric">
            <span class="metric-label">${escapeHtml(label)}</span>
            <span class="metric-value">${escapeHtml(value)}</span>
        </div>
    `).join("");

    const toolNames = Object.keys(tools);
    elements.toolUsage.innerHTML = toolNames.length
        ? toolNames.map((toolName) => {
            const tool = tools[toolName];
            return `
                <div class="step-card">
                    <div class="step-title">
                        <span>${escapeHtml(toolName)}</span>
                        <span>${escapeHtml(tool.call_count || 0)} calls</span>
                    </div>
                    <div class="step-body">Success: ${escapeHtml(tool.success_count || 0)} | Errors: ${escapeHtml(tool.error_count || 0)} | Total time: ${escapeHtml(Number(tool.total_time || 0).toFixed(4))}s</div>
                </div>
            `;
        }).join("")
        : `<div class="step-card"><div class="step-body">No tool usage captured.</div></div>`;

    elements.stepMetrics.innerHTML = stepMetrics.map((step) => {
        const obs = step.observability || {};
        const usage = obs.accumulated_usage || {};
        const metricsBlock = obs.accumulated_metrics || {};
        return `
            <div class="step-card ${step.status === "failed" ? "failed" : ""}">
                <div class="step-title">
                    <span>Step ${escapeHtml(step.step_number)}</span>
                    <span>${escapeHtml(step.status)}</span>
                </div>
                <div class="step-body">${escapeHtml(step.instruction)}</div>
                <div class="step-body">Input: ${escapeHtml(usage.inputTokens || 0)} | Output: ${escapeHtml(usage.outputTokens || 0)} | Total: ${escapeHtml(usage.totalTokens || 0)}</div>
                <div class="step-body">Latency: ${escapeHtml(metricsBlock.latencyMs || 0)}ms | Cycles: ${escapeHtml(obs.total_cycles || 0)} | Duration: ${escapeHtml(Number(obs.total_duration || 0).toFixed(4))}s</div>
            </div>
        `;
    }).join("");

    elements.traces.textContent = JSON.stringify(summary.step_traces || [], null, 2);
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
    renderRunList();
    if (state.selectedRunId) {
        await selectRun(state.selectedRunId);
    } else {
        renderObservability(null);
    }
}

async function selectRun(runId) {
    state.selectedRunId = runId;
    renderRunList();
    const response = await fetch(`/api/reports/${runId}`);
    if (!response.ok) {
        throw new Error("Failed to load run details");
    }
    const report = await response.json();
    renderObservability(report);
}

elements.refresh.addEventListener("click", async () => {
    await loadReports(true);
});

loadReports(false);
