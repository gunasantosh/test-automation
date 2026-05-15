/* ─── app.js ─────────────────────────────────────────────────────────────────
   4-phase pipeline: Upload → Explore → Generate → Execute → Report
   Headless toggle sends headless: true/false to backend via WebSocket.
──────────────────────────────────────────────────────────────────────────── */

// ── Pipeline step helpers (now 5 steps) ─────────────────────────────────────
function setStep(n) {
    for (let i = 1; i <= 5; i++) {
        const s = document.getElementById(`step-${i}`);
        const c = document.querySelectorAll('.pipeline-connector')[i - 1];
        if (!s) continue;
        s.classList.remove('active', 'done');
        if (c) c.classList.remove('done');
        if (i < n)  { s.classList.add('done');   if (c) c.classList.add('done'); }
        if (i === n)  s.classList.add('active');
    }
}

// ── Headless toggle ──────────────────────────────────────────────────────────
const headlessToggle  = document.getElementById('headlessToggle');
const toggleLabel     = document.getElementById('toggleLabel');
const toggleHint      = document.getElementById('toggleHint');

function updateToggleUI() {
    const isHeadless = headlessToggle.checked;
    toggleLabel.textContent = isHeadless
        ? 'Headless (faster, no browser window)'
        : 'Headed  (visible browser — good for debugging)';
    toggleHint.textContent = isHeadless
        ? '🚀 Recommended for CI / server runs'
        : '👁️ Watch the sub-agent explore in real time';
    toggleHint.style.color = isHeadless ? 'var(--accent-cyan)' : 'var(--accent-purple)';
}

headlessToggle.addEventListener('change', updateToggleUI);
updateToggleUI();

// ── File drag-drop ────────────────────────────────────────────────────────────
const fileDrop      = document.getElementById('fileDrop');
const fileInput     = document.getElementById('file');
const fileDropInner = document.getElementById('fileDropInner');

fileInput.addEventListener('change', () => {
    if (fileInput.files.length) {
        fileDropInner.innerHTML = `
            <svg viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M9 12l2 2 4-4m7 2a9 9 0 11-18 0 9 9 0 0118 0z"/>
            </svg>
            <p class="file-selected">✔ ${fileInput.files[0].name}</p>
        `;
    }
});

fileDrop.addEventListener('dragover', (e) => { e.preventDefault(); fileDrop.classList.add('dragging'); });
fileDrop.addEventListener('dragleave', () => fileDrop.classList.remove('dragging'));
fileDrop.addEventListener('drop', (e) => {
    e.preventDefault();
    fileDrop.classList.remove('dragging');
    if (e.dataTransfer.files.length) {
        const dt = new DataTransfer();
        dt.items.add(e.dataTransfer.files[0]);
        fileInput.files = dt.files;
        fileInput.dispatchEvent(new Event('change'));
    }
});

// ── Upload form ───────────────────────────────────────────────────────────────
document.getElementById('uploadForm').addEventListener('submit', async (e) => {
    e.preventDefault();

    const btn = document.getElementById('submitBtn');
    btn.disabled = true;
    btn.innerHTML = `<span class="spinner blue"></span> Uploading…`;

    const formData = new FormData(e.target);

    try {
        const res  = await fetch('/api/upload', { method: 'POST', body: formData });
        const data = await res.json();

        if (data.error) throw new Error(data.error);

        document.getElementById('uploadPanel').classList.add('hidden');
        document.getElementById('progressPanel').classList.remove('hidden');
        setStep(2); // Explore phase starts

        runWebSocket(data.test_cases, data.url, headlessToggle.checked);
    } catch (err) {
        alert('Upload failed: ' + err.message);
        btn.disabled = false;
        btn.innerHTML = `
            <svg viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-8.707l-3-3a1 1 0 00-1.414 0l-3 3a1 1 0 001.414 1.414L9 9.414V13a1 1 0 102 0V9.414l1.293 1.293a1 1 0 001.414-1.414z" clip-rule="evenodd"/></svg>
            Explore &amp; Run Tests`;
    }
});

// ── WebSocket runner ──────────────────────────────────────────────────────────
function runWebSocket(testCases, url, headless) {
    const ws       = new WebSocket(`ws://${window.location.host}/ws`);
    const cards    = document.getElementById('testCards');
    const subtitle = document.getElementById('progressSubtitle');

    ws.onopen = () => {
        subtitle.textContent = `🔍 Sub-agent exploring ${testCases.length} test case${testCases.length !== 1 ? 's' : ''}…`;
        ws.send(JSON.stringify({ test_cases: testCases, url, headless }));
    };

    ws.onmessage = ({ data }) => {
        const msg = JSON.parse(data);

        if (msg.type === 'progress') {
            upsertCard(cards, msg);
            // Advance pipeline step based on phase
            if (msg.phase === 'exploring')  setStep(2);
            if (msg.phase === 'generating') setStep(3);
            if (msg.phase === 'executing')  setStep(4);
            subtitle.textContent = msg.message || subtitle.textContent;

        } else if (msg.type === 'result') {
            updateCard(cards, msg);

        } else if (msg.type === 'complete') {
            renderReport(msg);

        } else if (msg.type === 'error') {
            alert('Agent error: ' + msg.message);
        }
    };

    ws.onerror = () => alert('WebSocket connection failed.');
}

// ── Progress card helpers ─────────────────────────────────────────────────────
function cardId(tcId) { return `card-${tcId.replace(/[^a-z0-9]/gi, '_')}`; }

// Phase metadata
const PHASE_META = {
    exploring:  { color: 'purple', spinnerClass: 'purple', label: 'Exploring site…',    badgeLabel: 'exploring' },
    generating: { color: 'warn',   spinnerClass: 'warn',   label: 'Writing script…',    badgeLabel: 'generating' },
    executing:  { color: 'blue',   spinnerClass: 'blue',   label: 'Running test…',      badgeLabel: 'executing' },
};

function upsertCard(container, msg) {
    let card = document.getElementById(cardId(msg.tc_id));
    if (!card) {
        card = document.createElement('div');
        card.id = cardId(msg.tc_id);
        container.appendChild(card);
    }

    const phase = msg.phase || 'generating';
    const meta  = PHASE_META[phase] || PHASE_META.generating;

    // If we have a dom_trace_summary, show it
    let exploreInfo = '';
    if (msg.dom_trace_summary) {
        const dt = msg.dom_trace_summary;
        const statusEmoji = dt.status === 'complete' ? '✅' : dt.status === 'partial' ? '⚠️' : '❌';
        exploreInfo = `<span class="explore-badge">${statusEmoji} ${dt.steps_completed}/${dt.total_steps} steps explored</span>`;
    }

    card.className = `test-card ${phase}`;
    card.innerHTML = `
        <span class="spinner ${meta.spinnerClass}"></span>
        <span class="tc-id">${msg.tc_id}</span>
        <span class="tc-desc">${meta.label}${exploreInfo}</span>
        <span class="tc-badge badge-${phase}">${meta.badgeLabel}</span>
    `;
}

function updateCard(container, msg) {
    let card = document.getElementById(cardId(msg.tc_id));
    if (!card) {
        card = document.createElement('div');
        card.id = cardId(msg.tc_id);
        container.appendChild(card);
    }

    const s        = msg.status; // passed | failed | error
    const isPassed = s === 'passed';
    const iconHtml = isPassed
        ? `<svg class="ri-icon pass" viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z" clip-rule="evenodd"/></svg>`
        : `<svg class="ri-icon fail" viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zM8.707 7.293a1 1 0 00-1.414 1.414L8.586 10l-1.293 1.293a1 1 0 101.414 1.414L10 11.414l1.293 1.293a1 1 0 001.414-1.414L11.414 10l1.293-1.293a1 1 0 00-1.414-1.414L10 8.586 8.707 7.293z" clip-rule="evenodd"/></svg>`;

    card.className = `test-card ${s}`;
    card.innerHTML = `
        ${iconHtml}
        <span class="tc-id">${msg.tc_id}</span>
        <span class="tc-desc">${isPassed ? 'Test passed ✅' : (msg.error ? truncate(msg.error, 80) : 'Test failed')}</span>
        <span class="tc-badge badge-${isPassed ? 'passed' : 'failed'}">${s}</span>
    `;
}

// ── Final report renderer ─────────────────────────────────────────────────────
function renderReport(msg) {
    setStep(5); // Report step
    document.getElementById('progressPanel').classList.add('hidden');
    document.getElementById('reportPanel').classList.remove('hidden');

    const { results, summary } = msg;

    document.getElementById('reportSubtitle').textContent =
        `${summary.passed} of ${summary.total} tests passed`;

    // Summary bar
    const bar = document.getElementById('summaryBar');
    const pct = summary.total ? Math.round((summary.passed / summary.total) * 100) : 0;
    bar.innerHTML = `
        <div class="stat-item"><span class="stat-label">Total</span><span class="stat-value stat-total">${summary.total}</span></div>
        <div class="stat-item"><span class="stat-label">Passed</span><span class="stat-value stat-pass">${summary.passed}</span></div>
        <div class="stat-item"><span class="stat-label">Failed</span><span class="stat-value stat-fail">${summary.failed}</span></div>
        <div class="stat-item"><span class="stat-label">Pass rate</span><span class="stat-value stat-${pct === 100 ? 'pass' : (pct > 0 ? 'total' : 'fail')}">${pct}%</span></div>
    `;

    // Per-test results
    const list = document.getElementById('reportList');
    list.innerHTML = '';

    results.forEach((r) => {
        const s        = r.status;
        const isPassed = s === 'passed';
        const div      = document.createElement('div');
        div.className  = `report-item ${isPassed ? 'passed' : 'failed'}`;

        const passIcon = `<svg class="ri-icon pass" viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z" clip-rule="evenodd"/></svg>`;
        const failIcon = `<svg class="ri-icon fail" viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zM8.707 7.293a1 1 0 00-1.414 1.414L8.586 10l-1.293 1.293a1 1 0 101.414 1.414L10 11.414l1.293 1.293a1 1 0 001.414-1.414L11.414 10l1.293-1.293a1 1 0 00-1.414-1.414L10 8.586 8.707 7.293z" clip-rule="evenodd"/></svg>`;

        // DOM trace summary badge
        const dt           = r.dom_trace || {};
        const dtStatus     = dt.status || 'unknown';
        const dtEmoji      = dtStatus === 'complete' ? '✅' : dtStatus === 'partial' ? '⚠️' : '❓';
        const dtBadge      = dt.total_steps
            ? `<span class="dt-badge">${dtEmoji} DOM explored: ${dt.steps_completed}/${dt.total_steps} steps</span>`
            : '';

        div.innerHTML = `
            <div class="report-item-header" onclick="toggleItem(this)">
                <span class="ri-tc-id">${r.tc_id}</span>
                <span class="ri-desc">${r.description}${dtBadge}</span>
                <span class="ri-status">
                    ${isPassed ? passIcon : failIcon}
                    <span class="tc-badge badge-${isPassed ? 'passed' : 'failed'}">${s}</span>
                </span>
                <svg class="chevron" viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M7.293 14.707a1 1 0 010-1.414L10.586 10 7.293 6.707a1 1 0 011.414-1.414l4 4a1 1 0 010 1.414l-4 4a1 1 0 01-1.414 0z" clip-rule="evenodd"/></svg>
            </div>
            <div class="report-item-body">
                ${r.error ? `<div class="error-box">${escapeHtml(r.error)}</div>` : ''}
                <div class="script-toggle" onclick="toggleScript(this)">
                    <svg viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M12.316 3.051a1 1 0 01.633 1.265l-4 12a1 1 0 11-1.898-.632l4-12a1 1 0 011.265-.633zM5.707 6.293a1 1 0 010 1.414L3.414 10l2.293 2.293a1 1 0 11-1.414 1.414l-3-3a1 1 0 010-1.414l3-3a1 1 0 011.414 0zm8.586 0a1 1 0 011.414 0l3 3a1 1 0 010 1.414l-3 3a1 1 0 11-1.414-1.414L16.586 10l-2.293-2.293a1 1 0 010-1.414z" clip-rule="evenodd"/></svg>
                    View Generated Playwright Script (${r.tc_id}.spec.ts)
                </div>
                <div class="code-block">${escapeHtml(r.script)}</div>
            </div>
        `;

        list.appendChild(div);
    });
}

// ── Utility functions ─────────────────────────────────────────────────────────
function toggleItem(header)  { header.parentElement.classList.toggle('open'); }

function toggleScript(el) {
    el.nextElementSibling.classList.toggle('visible');
}

function escapeHtml(str) {
    if (!str) return '';
    return str.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function truncate(str, len) {
    return str.length > len ? str.slice(0, len) + '…' : str;
}
