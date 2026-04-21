/**
 * Plan Conversion - Wave Orchestrator JavaScript
 * Loads wave plan data, renders dashboard charts, handles status updates and wave moves.
 */

var CHART_COLORS = [
    '#6366f1', '#8b5cf6', '#ec4899', '#f43f5e', '#f97316',
    '#eab308', '#22c55e', '#14b8a6', '#06b6d4', '#3b82f6'
];

var API_BASE = (typeof window !== 'undefined' && window.location && window.location.origin)
    ? window.location.origin + '/api/v1/cobol'
    : '/api/v1/cobol';

var cachedWavePlan = null;
var cachedDashboard = null;
var currentDetailProgram = null;
var progressChartInstance = null;
var costChartInstance = null;
var conversionEngineReachable = false;

// ============================================================
// Helpers
// ============================================================

function getSessionHeaders() {
    var headers = {};
    try {
        var sid = localStorage.getItem('shiftscripts_session_id');
        if (sid) headers['X-Session-ID'] = sid;
    } catch (e) {}
    return headers;
}

function getProjectId() {
    return new URLSearchParams(window.location.search).get('project');
}

function escapeHtml(str) {
    var s = String(str || '');
    return s
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function showToast(message, type) {
    var container = document.getElementById('toast-container');
    if (!container) return;
    var toast = document.createElement('div');
    toast.className = 'toast ' + (type || 'success');
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(function() { toast.remove(); }, 4000);
}

function showError(message) {
    var loading = document.getElementById('loading-indicator');
    var errorContainer = document.getElementById('error-container');
    var errorText = document.getElementById('error-text');
    if (loading) loading.style.display = 'none';
    if (errorText) errorText.textContent = message;
    if (errorContainer) errorContainer.style.display = 'flex';
}

function showSections(ids) {
    ids.forEach(function(id) {
        var el = document.getElementById(id);
        if (el) el.style.display = 'block';
    });
}

function hideSections(ids) {
    ids.forEach(function(id) {
        var el = document.getElementById(id);
        if (el) el.style.display = 'none';
    });
}

// ============================================================
// Core Loading
// ============================================================

async function loadWavePlan() {
    var projectId = getProjectId();
    if (!projectId) { showError('No project ID provided'); return; }

    var sessionHeaders = getSessionHeaders();
    if (!sessionHeaders['X-Session-ID']) {
        window.location.href = '/?redirect=' + encodeURIComponent('/static/plan-conversion.html?project=' + projectId);
        return;
    }

    var loading = document.getElementById('loading-indicator');
    var errorContainer = document.getElementById('error-container');
    if (loading) loading.style.display = 'flex';
    if (errorContainer) errorContainer.style.display = 'none';

    hideSections([
        'generate-section', 'plan-header', 'progress-summary',
        'progress-chart', 'cost-tracking', 'timeline',
        'wave-plan-table', 'strangler-fig', 'conversion-jobs-section'
    ]);

    try {
        var url = API_BASE + '/' + encodeURIComponent(projectId) + '/wave-plan';
        var resp = await fetch(url, {
            method: 'GET',
            headers: sessionHeaders,
            credentials: 'same-origin'
        });

        if (loading) loading.style.display = 'none';

        if (resp.status === 401) {
            try { localStorage.removeItem('shiftscripts_session_id'); } catch (e) {}
            window.location.href = '/?redirect=' + encodeURIComponent('/static/plan-conversion.html?project=' + projectId);
            return;
        }

        if (resp.status === 404) {
            showSections(['generate-section']);
            return;
        }

        if (!resp.ok) throw new Error('HTTP ' + resp.status);

        var data = await resp.json();
        if (data.success === false) throw new Error(data.error || 'Failed to load wave plan');

        cachedWavePlan = data.wave_plan || data;

        showSections([
            'plan-header', 'progress-summary', 'progress-chart',
            'cost-tracking', 'timeline', 'wave-plan-table', 'strangler-fig'
        ]);

        populatePlanHeader(cachedWavePlan);
        populateWaveTable(cachedWavePlan);
        populateStranglerFig(cachedWavePlan);
        updateNavLinks(projectId);

        // Check conversion engine connectivity
        await checkConversionEngineHealth();

        // Load dashboard data for charts
        await refreshDashboard();

    } catch (err) {
        console.error('[PlanConversion] Load error:', err);
        if (loading) loading.style.display = 'none';
        showError('Connection error. Please check your network and try again.');
    }
}

async function generateWavePlan() {
    var projectId = getProjectId();
    if (!projectId) { showError('No project ID provided'); return; }

    var sessionHeaders = getSessionHeaders();
    showToast('Generating wave plan...', 'warning');

    try {
        var url = API_BASE + '/' + encodeURIComponent(projectId) + '/wave-plan/generate';
        var resp = await fetch(url, {
            method: 'POST',
            headers: Object.assign({ 'Content-Type': 'application/json' }, sessionHeaders),
            credentials: 'same-origin'
        });

        if (!resp.ok) {
            var errData = {};
            try { errData = await resp.json(); } catch (e) {}
            throw new Error(errData.detail || 'Generation failed');
        }

        showToast('Wave plan generated successfully', 'success');
        await loadWavePlan();

    } catch (err) {
        showToast('Error: ' + err.message, 'error');
    }
}

async function refreshDashboard() {
    var projectId = getProjectId();
    if (!projectId) return;

    var sessionHeaders = getSessionHeaders();
    try {
        var url = API_BASE + '/' + encodeURIComponent(projectId) + '/wave-plan/dashboard';
        var resp = await fetch(url, {
            method: 'GET',
            headers: sessionHeaders,
            credentials: 'same-origin'
        });

        if (!resp.ok) return;

        var data = await resp.json();
        if (data.success === false) return;

        cachedDashboard = data;

        try { populateProgressSummary(data); } catch (e) { console.error('Progress summary error:', e); }
        try { renderProgressChart(data); } catch (e) { console.error('Progress chart error:', e); }
        try { populateCostTracking(data); } catch (e) { console.error('Cost tracking error:', e); }
        try { renderGanttTimeline(data); } catch (e) { console.error('Gantt error:', e); }

    } catch (err) {
        console.error('[PlanConversion] Dashboard error:', err);
    }
}

// ============================================================
// Populate Functions
// ============================================================

function populatePlanHeader(plan) {
    var meta = plan.metadata || {};
    var nameEl = document.getElementById('plan-project-name');
    if (nameEl) nameEl.textContent = 'Wave Plan: ' + (meta.project_id || 'Unknown');
    var metaEl = document.getElementById('plan-meta');
    if (metaEl) {
        var genAt = meta.generated_at ? new Date(meta.generated_at).toLocaleString() : '--';
        metaEl.textContent = 'Generated: ' + genAt + ' | ' + (meta.total_programs || 0) + ' programs, ' + (meta.total_waves || 0) + ' waves';
    }
}

function populateProgressSummary(data) {
    var progress = data.progress || {};
    var byStatus = progress.programs_by_status || {};

    var statusMap = {
        'NOT_STARTED': 'status-not-started',
        'IN_FLIGHT': 'status-in-flight',
        'CONVERTED': 'status-converted',
        'BLOCKED': 'status-blocked',
        'DEFERRED': 'status-deferred'
    };

    Object.keys(statusMap).forEach(function(key) {
        var el = document.getElementById(statusMap[key]);
        if (el) el.textContent = byStatus[key] || 0;
    });

    var progPct = progress.programs_converted_pct || 0;
    var locPct = progress.loc_converted_pct || 0;

    var progBar = document.getElementById('programs-pct-bar');
    var progVal = document.getElementById('programs-pct-value');
    if (progBar) progBar.style.width = Math.min(progPct, 100) + '%';
    if (progVal) progVal.textContent = progPct.toFixed(1) + '%';

    var locBar = document.getElementById('loc-pct-bar');
    var locVal = document.getElementById('loc-pct-value');
    if (locBar) locBar.style.width = Math.min(locPct, 100) + '%';
    if (locVal) locVal.textContent = locPct.toFixed(1) + '%';

    var waveLabel = document.getElementById('current-wave-label');
    if (waveLabel) waveLabel.textContent = progress.current_wave || 'None';
}

function renderProgressChart(data) {
    var snapshots = data.weekly_snapshots || [];
    if (snapshots.length === 0) return;

    var canvas = document.getElementById('progress-line-chart');
    if (!canvas) return;

    if (progressChartInstance) progressChartInstance.destroy();

    var labels = snapshots.map(function(s) { return s.date || ('Week ' + s.week); });
    var progData = snapshots.map(function(s) { return s.cumulative_programs_converted || 0; });
    var locData = snapshots.map(function(s) { return s.cumulative_loc_converted || 0; });

    progressChartInstance = new Chart(canvas.getContext('2d'), {
        type: 'line',
        data: {
            labels: labels,
            datasets: [
                {
                    label: 'Programs Converted',
                    data: progData,
                    borderColor: '#6366f1',
                    backgroundColor: 'rgba(99, 102, 241, 0.1)',
                    fill: true,
                    tension: 0.3
                },
                {
                    label: 'LOC Converted',
                    data: locData,
                    borderColor: '#22c55e',
                    backgroundColor: 'rgba(34, 197, 94, 0.1)',
                    fill: true,
                    tension: 0.3,
                    yAxisID: 'y1'
                }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            interaction: { mode: 'index', intersect: false },
            scales: {
                y: { beginAtZero: true, title: { display: true, text: 'Programs' } },
                y1: { beginAtZero: true, position: 'right', title: { display: true, text: 'LOC' }, grid: { drawOnChartArea: false } }
            }
        }
    });
}

function populateCostTracking(data) {
    var cost = data.cost || {};

    var estEl = document.getElementById('cost-estimated');
    if (estEl) estEl.textContent = '$' + (cost.total_estimated_cost || 0).toFixed(2);

    var actEl = document.getElementById('cost-actual');
    if (actEl) actEl.textContent = '$' + (cost.cost_to_date || 0).toFixed(2);

    var remEl = document.getElementById('cost-remaining');
    if (remEl) remEl.textContent = '$' + (cost.cost_remaining || 0).toFixed(2);

    // Per-wave cost bar chart
    var perWave = cost.per_wave_cost || [];
    if (perWave.length === 0) return;

    var canvas = document.getElementById('cost-bar-chart');
    if (!canvas) return;

    if (costChartInstance) costChartInstance.destroy();

    var labels = perWave.map(function(w) { return w.wave_id || ''; });
    var estimated = perWave.map(function(w) { return w.estimated_cost || 0; });
    var actual = perWave.map(function(w) { return w.actual_cost || 0; });

    costChartInstance = new Chart(canvas.getContext('2d'), {
        type: 'bar',
        data: {
            labels: labels,
            datasets: [
                { label: 'Estimated', data: estimated, backgroundColor: '#6366f1' },
                { label: 'Actual', data: actual, backgroundColor: '#22c55e' }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            scales: { y: { beginAtZero: true, title: { display: true, text: 'Cost ($)' } } }
        }
    });
}

// ============================================================
// Gantt Timeline (D3.js)
// ============================================================

function renderGanttTimeline(data) {
    var timeline = data.timeline || {};
    var waves = timeline.waves || [];

    var projDateEl = document.getElementById('projected-completion-date');
    if (projDateEl) projDateEl.textContent = timeline.projected_completion_date || '--';

    var velEl = document.getElementById('velocity-value');
    if (velEl) velEl.textContent = timeline.velocity_programs_per_week != null
        ? timeline.velocity_programs_per_week.toFixed(1) : '--';

    if (waves.length === 0) {
        var container = document.getElementById('gantt-container');
        if (container) container.innerHTML = '<p class="no-data-placeholder">No timeline data yet. Complete waves to see the Gantt chart.</p>';
        return;
    }

    // Filter waves with dates
    var dated = waves.filter(function(w) { return w.start_date && w.end_date; });
    if (dated.length === 0) {
        // Show estimated layout based on wave order
        renderEstimatedGantt(waves);
        return;
    }

    renderDatedGantt(dated);
}

function renderDatedGantt(waves) {
    var container = document.getElementById('gantt-container');
    if (!container) return;

    var margin = { top: 20, right: 30, bottom: 40, left: 140 };
    var width = container.clientWidth - margin.left - margin.right;
    var barHeight = 30;
    var barGap = 10;
    var height = waves.length * (barHeight + barGap) + margin.top + margin.bottom;

    container.innerHTML = '';
    var svg = d3.select(container).append('svg')
        .attr('width', width + margin.left + margin.right)
        .attr('height', height)
        .attr('id', 'gantt-svg');

    var g = svg.append('g').attr('transform', 'translate(' + margin.left + ',' + margin.top + ')');

    var parseDate = d3.timeParse('%Y-%m-%d');
    var allDates = [];
    waves.forEach(function(w) {
        allDates.push(parseDate(w.start_date));
        allDates.push(parseDate(w.end_date));
    });

    var x = d3.scaleTime()
        .domain([d3.min(allDates), d3.max(allDates)])
        .range([0, width]);

    var y = d3.scaleBand()
        .domain(waves.map(function(w) { return w.label || w.wave_id; }))
        .range([0, waves.length * (barHeight + barGap)])
        .padding(0.2);

    // X axis
    g.append('g')
        .attr('class', 'gantt-axis')
        .attr('transform', 'translate(0,' + (waves.length * (barHeight + barGap)) + ')')
        .call(d3.axisBottom(x).ticks(6).tickFormat(d3.timeFormat('%b %d')));

    // Y axis labels
    g.append('g')
        .attr('class', 'gantt-axis')
        .call(d3.axisLeft(y).tickSize(0))
        .select('.domain').remove();

    var statusColors = {
        'COMPLETED': '#22c55e',
        'IN_PROGRESS': '#3b82f6',
        'PENDING': '#d1d5db'
    };

    // Bars
    g.selectAll('.gantt-bar')
        .data(waves)
        .enter().append('rect')
        .attr('class', 'gantt-bar')
        .attr('x', function(d) { return x(parseDate(d.start_date)); })
        .attr('y', function(d) { return y(d.label || d.wave_id); })
        .attr('width', function(d) {
            return Math.max(x(parseDate(d.end_date)) - x(parseDate(d.start_date)), 4);
        })
        .attr('height', y.bandwidth())
        .attr('fill', function(d) { return statusColors[d.status] || '#d1d5db'; })
        .attr('rx', 4).attr('ry', 4);

    // Program count labels on bars
    g.selectAll('.gantt-count')
        .data(waves)
        .enter().append('text')
        .attr('class', 'gantt-label')
        .attr('x', function(d) { return x(parseDate(d.start_date)) + 6; })
        .attr('y', function(d) { return y(d.label || d.wave_id) + y.bandwidth() / 2 + 4; })
        .text(function(d) { return d.program_count + ' pgms'; })
        .style('fill', '#fff')
        .style('font-size', '11px');

    // ResizeObserver
    if (typeof ResizeObserver !== 'undefined') {
        var ro = new ResizeObserver(function() {
            var newWidth = container.clientWidth - margin.left - margin.right;
            if (Math.abs(newWidth - width) > 20) {
                renderDatedGantt(waves);
            }
        });
        ro.observe(container);
    }
}

function renderEstimatedGantt(waves) {
    var container = document.getElementById('gantt-container');
    if (!container) return;

    var margin = { top: 20, right: 30, bottom: 30, left: 140 };
    var width = container.clientWidth - margin.left - margin.right;
    var barHeight = 30;
    var barGap = 10;
    var height = waves.length * (barHeight + barGap) + margin.top + margin.bottom;

    container.innerHTML = '';
    var svg = d3.select(container).append('svg')
        .attr('width', width + margin.left + margin.right)
        .attr('height', height);

    var g = svg.append('g').attr('transform', 'translate(' + margin.left + ',' + margin.top + ')');

    // Use wave index as x position, total_loc as bar width
    var maxLoc = d3.max(waves, function(w) { return w.total_loc || 1; }) || 1;
    var x = d3.scaleLinear().domain([0, maxLoc]).range([0, width * 0.8]);

    var y = d3.scaleBand()
        .domain(waves.map(function(w) { return w.label || w.wave_id; }))
        .range([0, waves.length * (barHeight + barGap)])
        .padding(0.2);

    g.append('g').attr('class', 'gantt-axis')
        .call(d3.axisLeft(y).tickSize(0)).select('.domain').remove();

    var statusColors = { 'COMPLETED': '#22c55e', 'IN_PROGRESS': '#3b82f6', 'PENDING': '#d1d5db' };

    g.selectAll('.gantt-bar')
        .data(waves)
        .enter().append('rect')
        .attr('class', 'gantt-bar')
        .attr('x', 0)
        .attr('y', function(d) { return y(d.label || d.wave_id); })
        .attr('width', function(d) { return Math.max(x(d.total_loc || 0), 20); })
        .attr('height', y.bandwidth())
        .attr('fill', function(d) { return statusColors[d.status] || '#d1d5db'; })
        .attr('rx', 4).attr('ry', 4);

    g.selectAll('.gantt-count')
        .data(waves)
        .enter().append('text')
        .attr('class', 'gantt-label')
        .attr('x', function(d) { return Math.max(x(d.total_loc || 0), 20) + 6; })
        .attr('y', function(d) { return y(d.label || d.wave_id) + y.bandwidth() / 2 + 4; })
        .text(function(d) { return (d.program_count || 0) + ' pgms, ' + (d.total_loc || 0).toLocaleString() + ' LOC'; })
        .style('font-size', '11px');
}

// ============================================================
// Wave Table (Accordion)
// ============================================================

function populateWaveTable(plan) {
    var waves = plan.waves || [];
    var statuses = plan.conversion_statuses || {};
    var accordion = document.getElementById('wave-accordion');
    if (!accordion) return;

    if (waves.length === 0) {
        accordion.innerHTML = '<p class="no-data-placeholder">No waves in plan</p>';
        return;
    }

    var html = '';
    for (var i = 0; i < waves.length; i++) {
        var wave = waves[i];
        var waveId = wave.wave_id || ('wave_' + (i + 1));
        var metrics = wave.metrics || {};
        var programs = wave.programs || [];
        var waveStatus = (wave.status || 'PENDING').toLowerCase();

        html += '<div class="wave-panel" id="panel-' + escapeHtml(waveId) + '">';
        html += '<div class="wave-panel-header" data-wave-id="' + escapeHtml(waveId) + '">';
        html += '<h3>' + escapeHtml(wave.label || waveId) + '</h3>';
        html += '<div class="wave-summary">';
        html += '<span class="wave-status-badge wave-status-' + waveStatus + '">' + escapeHtml(wave.status || 'PENDING') + '</span>';
        html += '<span class="wave-stat">' + (metrics.program_count || programs.length) + ' programs</span>';
        html += '<span class="wave-stat">' + (metrics.total_loc || 0).toLocaleString() + ' LOC</span>';
        html += '<span class="wave-stat">' + (metrics.total_effort_weeks != null ? metrics.total_effort_weeks.toFixed(1) : '0') + ' weeks</span>';
        html += '<span class="wave-stat">$' + (metrics.llm_cost_estimate != null ? metrics.llm_cost_estimate.toFixed(2) : '0.00') + '</span>';
        html += '</div>';
        html += '<div class="wave-action-buttons">';
        // Hide convert/dry-run buttons for non-convertible waves (utilities)
        var isConvertible = wave.convertible !== false;
        if (isConvertible) {
            html += '<button class="wave-convert-btn wave-dryrun-btn" data-wave-id="' + escapeHtml(waveId) + '" onclick="event.stopPropagation(); dryRunWave(\'' + escapeHtml(waveId) + '\')" title="Preview programs to convert" disabled>🔍 Dry Run</button>';
            html += '<button class="wave-convert-btn" data-wave-id="' + escapeHtml(waveId) + '" onclick="event.stopPropagation(); convertWave(\'' + escapeHtml(waveId) + '\')" title="Convert this wave" disabled>⚡ Convert</button>';
        } else {
            html += '<span class="wave-info-note" title="These are system-provided utility programs with no user source to convert. They are included for tracking only.">ℹ️ Reference Only</span>';
        }
        html += '</div>';
        html += '<span class="accordion-icon">▼</span>';
        html += '</div>';

        html += '<div class="wave-panel-body" id="body-' + escapeHtml(waveId) + '" style="display: none;">';
        html += '<table class="wave-programs-table"><thead><tr>';
        html += '<th>Program</th><th>Equivalic</th><th>T-Shirt</th><th>LOC</th>';
        html += '<th>Exec Env</th><th>Risk</th><th>Effort</th><th>Status</th>';
        html += '</tr></thead><tbody>';

        if (programs.length === 0) {
            html += '<tr><td colspan="8" class="no-data-placeholder">No programs</td></tr>';
        } else {
            for (var p = 0; p < programs.length; p++) {
                var prog = programs[p];
                var progName = prog.name || '';
                var progStatus = getStatusForProgram(statuses, progName);
                var statusClass = 'status-badge-' + progStatus.toLowerCase().replace(/ /g, '_');

                html += '<tr>';
                html += '<td><span class="program-name-link" data-program-name="' + escapeHtml(progName) + '">' + escapeHtml(progName) + '</span></td>';
                html += '<td>' + (prog.equivalic_score != null ? prog.equivalic_score.toFixed(1) : '--') + '</td>';
                html += '<td>' + escapeHtml(prog.tshirt_size || '--') + '</td>';
                html += '<td>' + (prog.loc || 0).toLocaleString() + '</td>';
                html += '<td>' + escapeHtml(prog.execution_env || '--') + '</td>';
                html += '<td>' + escapeHtml(prog.conversion_risk || '--') + '</td>';
                html += '<td>' + (prog.estimated_effort_weeks != null ? prog.estimated_effort_weeks.toFixed(1) : '--') + '</td>';
                html += '<td><span class="status-badge ' + statusClass + '">' + escapeHtml(progStatus) + '</span></td>';
                html += '</tr>';
            }
        }

        html += '</tbody></table>';
        html += renderDeliveryPreview(wave);
        html += '</div></div>';
    }

    accordion.innerHTML = html;
}

function renderDeliveryPreview(wave) {
    var dp = wave && wave.delivery_preview ? wave.delivery_preview : null;
    if (!dp) return '';

    var jclBundles = Array.isArray(dp.jcl_bundles) ? dp.jcl_bundles : [];
    var cicsBundles = Array.isArray(dp.cics_bundles) ? dp.cics_bundles : [];
    var graph = dp.dependency_graph || {};
    var localEdges = Array.isArray(graph.edges) ? graph.edges : [];
    var incoming = Array.isArray(graph.incoming_from_other_waves) ? graph.incoming_from_other_waves : [];
    var outgoing = Array.isArray(graph.outgoing_to_other_waves) ? graph.outgoing_to_other_waves : [];

    var html = '';
    html += '<div class="delivery-preview-block">';
    html += '<h4 class="delivery-preview-title">Delivery Preview Overlay</h4>';
    html += '<div class="delivery-preview-summary">';
    html += '<span class="delivery-pill">JCL bundles: ' + jclBundles.length + '</span>';
    html += '<span class="delivery-pill">CICS bundles: ' + cicsBundles.length + '</span>';
    html += '<span class="delivery-pill">Local edges: ' + localEdges.length + '</span>';
    html += '<span class="delivery-pill">Incoming deps: ' + incoming.length + '</span>';
    html += '<span class="delivery-pill">Outgoing deps: ' + outgoing.length + '</span>';
    html += '</div>';

    html += '<div class="delivery-grid">';

    html += '<div class="delivery-card">';
    html += '<h5>JCL Bundles</h5>';
    if (jclBundles.length === 0) {
        html += '<div class="delivery-empty">No JCL bundles in this wave.</div>';
    } else {
        html += '<ul class="delivery-list">';
        for (var i = 0; i < jclBundles.length; i++) {
            var jb = jclBundles[i] || {};
            var jMembers = Array.isArray(jb.members) ? jb.members : [];
            var jDirect = Array.isArray(jb.direct_members) ? jb.direct_members : [];
            var jShared = Array.isArray(jb.shared_members) ? jb.shared_members : [];
            html += '<li>';
            html += '<div><strong>' + escapeHtml(jb.bundle_id || 'JCL bundle') + '</strong> ';
            html += '<span class="delivery-tag">' + escapeHtml(jb.bundle_type || 'JCL_JOB') + '</span></div>';
            html += '<div class="delivery-subtext">Members: ' + escapeHtml(jMembers.join(', ') || '--') + '</div>';
            if (jDirect.length > 0) {
                html += '<div class="delivery-subtext">Direct: ' + escapeHtml(jDirect.join(', ')) + '</div>';
            }
            if (jShared.length > 0) {
                html += '<div class="delivery-subtext">Shared: ' + escapeHtml(jShared.join(', ')) + '</div>';
            }
            html += '</li>';
        }
        html += '</ul>';
    }
    html += '</div>';

    html += '<div class="delivery-card">';
    html += '<h5>CICS Bundles</h5>';
    if (cicsBundles.length === 0) {
        html += '<div class="delivery-empty">No CICS bundles in this wave.</div>';
    } else {
        html += '<ul class="delivery-list">';
        for (var j = 0; j < cicsBundles.length; j++) {
            var cb = cicsBundles[j] || {};
            var cMembers = Array.isArray(cb.members) ? cb.members : [];
            var cTx = Array.isArray(cb.transactions) ? cb.transactions : [];
            var cDirect = Array.isArray(cb.direct_members) ? cb.direct_members : [];
            var cShared = Array.isArray(cb.shared_members) ? cb.shared_members : [];
            html += '<li>';
            html += '<div><strong>' + escapeHtml(cb.bundle_id || 'CICS bundle') + '</strong> ';
            html += '<span class="delivery-tag">' + escapeHtml(cb.bundle_type || 'CICS_BUNDLE') + '</span></div>';
            html += '<div class="delivery-subtext">Members: ' + escapeHtml(cMembers.join(', ') || '--') + '</div>';
            html += '<div class="delivery-subtext">Transactions: ' + escapeHtml(cTx.join(', ') || '--') + '</div>';
            if (cDirect.length > 0) {
                html += '<div class="delivery-subtext">Direct: ' + escapeHtml(cDirect.join(', ')) + '</div>';
            }
            if (cShared.length > 0) {
                html += '<div class="delivery-subtext">Shared: ' + escapeHtml(cShared.join(', ')) + '</div>';
            }
            html += '</li>';
        }
        html += '</ul>';
    }
    html += '</div>';

    html += '</div>'; // delivery-grid

    html += '<div class="delivery-graph-card">';
    html += '<h5>Wave Dependency Graph Slice</h5>';
    html += '<div class="delivery-graph-grid">';

    html += '<div>';
    html += '<div class="delivery-subheading">Local edges (inside wave)</div>';
    html += renderEdgeList(localEdges);
    html += '</div>';

    html += '<div>';
    html += '<div class="delivery-subheading">Incoming from other waves</div>';
    html += renderEdgeList(incoming);
    html += '</div>';

    html += '<div>';
    html += '<div class="delivery-subheading">Outgoing to other waves</div>';
    html += renderEdgeList(outgoing);
    html += '</div>';

    html += '</div>'; // delivery-graph-grid
    html += '</div>'; // delivery-graph-card
    html += '</div>'; // delivery-preview-block

    return html;
}

function renderEdgeList(edges) {
    if (!Array.isArray(edges) || edges.length === 0) {
        return '<div class="delivery-empty">None</div>';
    }
    var html = '<ul class="delivery-edge-list">';
    for (var i = 0; i < edges.length; i++) {
        var e = edges[i] || {};
        html += '<li>' + escapeHtml((e.from || '--') + ' -> ' + (e.to || '--')) + '</li>';
    }
    html += '</ul>';
    return html;
}

function getStatusForProgram(statuses, name) {
    var entry = statuses[name];
    if (!entry) return 'NOT_STARTED';
    if (typeof entry === 'string') return entry;
    return entry.status || 'NOT_STARTED';
}

function toggleWavePanel(waveId) {
    var body = document.getElementById('body-' + waveId);
    var panel = document.getElementById('panel-' + waveId);
    if (body) {
        if (body.style.display === 'none') {
            body.style.display = 'block';
            if (panel) panel.classList.add('expanded');
        } else {
            body.style.display = 'none';
            if (panel) panel.classList.remove('expanded');
        }
    }
}

// ============================================================
// Strangler Fig Bridges
// ============================================================

function populateStranglerFig(plan) {
    var bridges = plan.strangler_fig_bridges || [];
    var tbody = document.getElementById('bridges-body');
    if (!tbody) return;

    if (bridges.length === 0) {
        tbody.innerHTML = '<tr><td colspan="6" class="no-data-placeholder">No strangler fig bridges needed</td></tr>';
        return;
    }

    var html = '';
    for (var i = 0; i < bridges.length; i++) {
        var b = bridges[i];
        var dir = (b.direction || '').toUpperCase();
        var dirClass = dir === 'JAVA_TO_COBOL' ? 'direction-java-to-cobol' : 'direction-cobol-to-java';

        html += '<tr>';
        html += '<td>' + escapeHtml(b.caller || '') + '</td>';
        html += '<td>' + escapeHtml(b.callee || '') + '</td>';
        html += '<td><span class="direction-badge ' + dirClass + '">' + escapeHtml(dir) + '</span></td>';
        html += '<td>' + escapeHtml(b.wrapper_type || b.communication_type || '--') + '</td>';
        html += '<td>' + escapeHtml(b.needed_in_wave || '--') + '</td>';
        html += '<td>' + escapeHtml(b.stub_complexity || '--') + '</td>';
        html += '</tr>';
    }

    tbody.innerHTML = html;
}

// ============================================================
// Program Detail Slide-Out
// ============================================================

function showProgramDetail(programName) {
    currentDetailProgram = programName;
    var panel = document.getElementById('program-detail-panel');
    var overlay = document.getElementById('slide-out-overlay');
    if (!panel || !overlay) return;

    panel.style.display = 'block';
    overlay.style.display = 'block';

    var nameEl = document.getElementById('detail-program-name');
    if (nameEl) nameEl.textContent = programName;

    // Find program data from cached plan
    var prog = null;
    var progWaveId = null;
    if (cachedWavePlan && cachedWavePlan.waves) {
        for (var w = 0; w < cachedWavePlan.waves.length; w++) {
            var wave = cachedWavePlan.waves[w];
            var progs = wave.programs || [];
            for (var p = 0; p < progs.length; p++) {
                if (progs[p].name === programName) {
                    prog = progs[p];
                    progWaveId = wave.wave_id;
                    break;
                }
            }
            if (prog) break;
        }
    }

    // Metrics grid
    var metricsEl = document.getElementById('detail-metrics');
    if (metricsEl && prog) {
        metricsEl.innerHTML =
            detailItem('Equivalic', prog.equivalic_score != null ? prog.equivalic_score.toFixed(1) : '--') +
            detailItem('T-Shirt', prog.tshirt_size || '--') +
            detailItem('LOC', (prog.loc || 0).toLocaleString()) +
            detailItem('Exec Env', prog.execution_env || '--') +
            detailItem('Risk', prog.conversion_risk || '--') +
            detailItem('Effort', (prog.estimated_effort_weeks != null ? prog.estimated_effort_weeks.toFixed(1) + ' wks' : '--')) +
            detailItem('Dep Layer', prog.dependency_layer != null ? prog.dependency_layer : '--') +
            detailItem('Wave', progWaveId || '--');
    } else if (metricsEl) {
        metricsEl.innerHTML = '<p>No data available</p>';
    }

    // Status select
    var statusSelect = document.getElementById('detail-status-select');
    var statuses = cachedWavePlan ? cachedWavePlan.conversion_statuses || {} : {};
    var currentStatus = getStatusForProgram(statuses, programName);
    if (statusSelect) statusSelect.value = currentStatus;

    // Show/hide blocked reason
    toggleBlockedReason();

    // Wave select
    var waveSelect = document.getElementById('detail-wave-select');
    if (waveSelect && cachedWavePlan && cachedWavePlan.waves) {
        var opts = '';
        for (var w = 0; w < cachedWavePlan.waves.length; w++) {
            var wv = cachedWavePlan.waves[w];
            var sel = wv.wave_id === progWaveId ? ' selected' : '';
            opts += '<option value="' + escapeHtml(wv.wave_id) + '"' + sel + '>' + escapeHtml(wv.label || wv.wave_id) + '</option>';
        }
        waveSelect.innerHTML = opts;
    }

    // Dependencies / Dependents
    var depsEl = document.getElementById('detail-dependencies');
    var deptsEl = document.getElementById('detail-dependents');
    if (prog) {
        depsEl.textContent = (prog.dependencies && prog.dependencies.length > 0) ? prog.dependencies.join(', ') : 'None';
        deptsEl.textContent = (prog.dependents && prog.dependents.length > 0) ? prog.dependents.join(', ') : 'None';
    }
}

function detailItem(label, value) {
    return '<div class="detail-item"><div class="detail-item-label">' + escapeHtml(label) + '</div><div class="detail-item-value">' + escapeHtml(String(value)) + '</div></div>';
}

function closeProgramDetail() {
    var panel = document.getElementById('program-detail-panel');
    var overlay = document.getElementById('slide-out-overlay');
    if (panel) panel.style.display = 'none';
    if (overlay) overlay.style.display = 'none';
    currentDetailProgram = null;
}

function toggleBlockedReason() {
    var select = document.getElementById('detail-status-select');
    var reasonInput = document.getElementById('detail-blocked-reason');
    if (select && reasonInput) {
        reasonInput.style.display = select.value === 'BLOCKED' ? 'block' : 'none';
    }
}

// ============================================================
// Status Update & Wave Move
// ============================================================

async function applyStatusChange() {
    if (!currentDetailProgram) return;
    var projectId = getProjectId();
    if (!projectId) return;

    var select = document.getElementById('detail-status-select');
    var reasonInput = document.getElementById('detail-blocked-reason');
    var newStatus = select ? select.value : null;
    if (!newStatus) return;

    var body = { status: newStatus };
    if (newStatus === 'BLOCKED') {
        body.blocked_reason = reasonInput ? reasonInput.value : '';
        if (!body.blocked_reason) {
            showToast('Blocked reason is required', 'error');
            return;
        }
    }

    var sessionHeaders = getSessionHeaders();
    try {
        var url = API_BASE + '/' + encodeURIComponent(projectId) + '/wave-plan/programs/' + encodeURIComponent(currentDetailProgram) + '/status';
        var resp = await fetch(url, {
            method: 'PUT',
            headers: Object.assign({ 'Content-Type': 'application/json' }, sessionHeaders),
            credentials: 'same-origin',
            body: JSON.stringify(body)
        });

        var data = await resp.json();

        if (resp.status === 422) {
            showToast(data.detail || 'Validation error', 'error');
            return;
        }

        if (!resp.ok) {
            showToast(data.detail || 'Update failed', 'error');
            return;
        }

        showToast('Status updated to ' + newStatus, 'success');
        if (data.unblocked_programs && data.unblocked_programs.length > 0) {
            showToast('Auto-unblocked: ' + data.unblocked_programs.join(', '), 'success');
        }

        // Reload
        await loadWavePlan();

    } catch (err) {
        showToast('Error: ' + err.message, 'error');
    }
}

async function applyWaveMove() {
    if (!currentDetailProgram) return;
    var projectId = getProjectId();
    if (!projectId) return;

    var waveSelect = document.getElementById('detail-wave-select');
    var targetWave = waveSelect ? waveSelect.value : null;
    if (!targetWave) return;

    var sessionHeaders = getSessionHeaders();

    async function doMove(retryCount) {
        try {
            var url = API_BASE + '/' + encodeURIComponent(projectId) + '/wave-plan/programs/' + encodeURIComponent(currentDetailProgram) + '/wave';
            var resp = await fetch(url, {
                method: 'PUT',
                headers: Object.assign({ 'Content-Type': 'application/json' }, sessionHeaders),
                credentials: 'same-origin',
                body: JSON.stringify({ target_wave_id: targetWave })
            });

            var data = await resp.json();

            if (resp.status === 409) {
                showToast(data.detail || 'Dependency constraint violation', 'error');
                return;
            }

            if (resp.status === 503 && retryCount < 2) {
                showToast('Lock timeout, retrying...', 'warning');
                setTimeout(function() { doMove(retryCount + 1); }, 3000);
                return;
            }

            if (!resp.ok) {
                showToast(data.detail || 'Move failed', 'error');
                return;
            }

            showToast('Moved ' + currentDetailProgram + ' to ' + targetWave, 'success');
            await loadWavePlan();

        } catch (err) {
            showToast('Error: ' + err.message, 'error');
        }
    }

    await doMove(0);
}

// Alias for inline onclick
function updateProgramStatus(name, status) {
    currentDetailProgram = name;
    var select = document.getElementById('detail-status-select');
    if (select) select.value = status;
    applyStatusChange();
}

function moveProgramToWave(name, waveId) {
    currentDetailProgram = name;
    var select = document.getElementById('detail-wave-select');
    if (select) select.value = waveId;
    applyWaveMove();
}

// ============================================================
// Conversion Engine Integration
// ============================================================

async function checkConversionEngineHealth() {
    var projectId = getProjectId();
    if (!projectId) return;

    var sessionHeaders = getSessionHeaders();
    var statusDot = document.getElementById('engine-status-dot');
    var statusText = document.getElementById('engine-status-text');
    var convertAllBtn = document.getElementById('convert-all-btn');

    try {
        var url = API_BASE + '/' + encodeURIComponent(projectId) + '/wave-plan/conversion-engine/health';
        var resp = await fetch(url, {
            method: 'GET',
            headers: sessionHeaders,
            credentials: 'same-origin'
        });

        if (!resp.ok) {
            setEngineStatus(false, 'Conversion engine check failed');
            return;
        }

        var data = await resp.json();
        conversionEngineReachable = data.reachable === true;

        if (conversionEngineReachable) {
            setEngineStatus(true, 'Conversion engine connected (' + (data.base_url || '') + ')');
            if (convertAllBtn) convertAllBtn.disabled = false;
            enableWaveConvertButtons(true);
        } else {
            var errMsg = data.error || 'Unreachable';
            setEngineStatus(false, 'Conversion engine offline: ' + errMsg);
        }
    } catch (err) {
        setEngineStatus(false, 'Cannot check conversion engine');
    }
}

function setEngineStatus(connected, message) {
    var dot = document.getElementById('engine-status-dot');
    var text = document.getElementById('engine-status-text');
    var convertAllBtn = document.getElementById('convert-all-btn');

    if (dot) {
        dot.className = 'engine-status-dot ' + (connected ? 'engine-connected' : 'engine-disconnected');
    }
    if (text) text.textContent = message;
    if (convertAllBtn) convertAllBtn.disabled = !connected;
    conversionEngineReachable = connected;
    enableWaveConvertButtons(connected);
}

function enableWaveConvertButtons(enabled) {
    var buttons = document.querySelectorAll('.wave-convert-btn');
    buttons.forEach(function(btn) { btn.disabled = !enabled; });
}

async function convertWave(waveId) {
    if (!conversionEngineReachable) {
        showToast('Conversion engine is not connected', 'error');
        return;
    }

    var projectId = getProjectId();
    if (!projectId) return;

    var btn = document.querySelector('.wave-convert-btn:not(.wave-dryrun-btn)[data-wave-id="' + waveId + '"]');
    if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ Converting...';
    }

    showToast('Starting conversion for ' + waveId + '...', 'warning');
    var sessionHeaders = getSessionHeaders();

    try {
        var url = API_BASE + '/' + encodeURIComponent(projectId) + '/wave-plan/convert';
        var resp = await fetch(url, {
            method: 'POST',
            headers: Object.assign({ 'Content-Type': 'application/json' }, sessionHeaders),
            credentials: 'same-origin',
            body: JSON.stringify({ wave_id: waveId })
        });

        var data = await resp.json();

        if (!resp.ok) {
            showToast(data.detail || 'Conversion failed', 'error');
            if (btn) { btn.disabled = false; btn.textContent = '⚡ Convert'; }
            return;
        }

        showConversionResult(waveId, data);

        if (data.success === false) {
            showToast(data.error || data.message || 'No convertible programs found', 'warning');
        } else if (data.programs_failed > 0) {
            showToast(waveId + ': ' + (data.programs_converted || 0) + ' converted, ' + data.programs_failed + ' failed', 'warning');
        } else {
            var msg = 'Wave ' + waveId + ' completed!';
            if (data.programs_converted > 0) msg = data.programs_converted + ' programs converted.';
            if (data.programs_skipped > 0) msg += ' ' + data.programs_skipped + ' skipped (copybooks/JCL).';
            showToast(msg, 'success');
        }

        // Reload wave plan to pick up status changes
        await loadWavePlan();

    } catch (err) {
        showToast('Error: ' + err.message, 'error');
        if (btn) { btn.disabled = false; btn.textContent = '⚡ Convert'; }
    }
}

async function convertAllWaves() {
    if (!conversionEngineReachable) {
        showToast('Conversion engine is not connected', 'error');
        return;
    }

    var projectId = getProjectId();
    if (!projectId) return;

    if (!confirm('This will convert ALL waves sequentially. This may take a long time. Continue?')) {
        return;
    }

    var btn = document.getElementById('convert-all-btn');
    if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ Converting All...';
    }

    // §2.1 — Show progress panel and start polling
    _showConversionProgressPanel();

    showToast('Starting conversion of all waves...', 'warning');
    var sessionHeaders = getSessionHeaders();

    try {
        var url = API_BASE + '/' + encodeURIComponent(projectId) + '/wave-plan/convert-all';
        var resp = await fetch(url, {
            method: 'POST',
            headers: Object.assign({ 'Content-Type': 'application/json' }, sessionHeaders),
            credentials: 'same-origin',
            body: JSON.stringify({})
        });

        var data = await resp.json();

        // §2.1 — Hide progress panel
        _hideConversionProgressPanel();

        if (!resp.ok) {
            showToast(data.detail || 'Conversion failed', 'error');
            if (btn) { btn.disabled = false; btn.textContent = '🚀 Convert All Waves'; }
            return;
        }

        showConversionResult('All Waves', data);

        var converted = data.total_converted || 0;
        var failed = data.total_failed || 0;
        if (data.success === false && converted === 0 && failed === 0) {
            showToast(data.error || data.message || 'No convertible programs found', 'warning');
        } else if (failed > 0) {
            showToast('Conversion done: ' + converted + ' converted, ' + failed + ' failed', 'warning');
        } else {
            showToast('All waves converted successfully! (' + converted + ' programs)', 'success');
        }

        // Refresh wave plan data in background (don't hide modal)
        try { await refreshDashboard(); } catch (e) { /* ignore */ }

    } catch (err) {
        _hideConversionProgressPanel();
        showToast('Error: ' + err.message, 'error');
    } finally {
        if (btn) { btn.disabled = false; btn.textContent = '🚀 Convert All Waves'; }
    }
}

async function dryRunWave(waveId) {
    if (!conversionEngineReachable) {
        showToast('Conversion engine is not connected', 'error');
        return;
    }

    var projectId = getProjectId();
    if (!projectId) return;

    showToast('Running dry run for ' + waveId + '...', 'warning');
    var sessionHeaders = getSessionHeaders();

    try {
        var url = API_BASE + '/' + encodeURIComponent(projectId) + '/wave-plan/convert';
        var resp = await fetch(url, {
            method: 'POST',
            headers: Object.assign({ 'Content-Type': 'application/json' }, sessionHeaders),
            credentials: 'same-origin',
            body: JSON.stringify({ wave_id: waveId, dry_run: true })
        });

        var data = await resp.json();

        if (!resp.ok) {
            showToast(data.detail || 'Dry run failed', 'error');
            return;
        }

        if (data.success === false) {
            showToast(data.error || data.message || 'Dry run: no convertible programs', 'warning');
        }

        showConversionResult(waveId + ' (Dry Run)', data);

    } catch (err) {
        showToast('Error: ' + err.message, 'error');
    }
}

function showConversionResult(title, data) {
    var modal = document.getElementById('conversion-result-modal');
    var modalTitle = document.getElementById('conversion-modal-title');
    var modalBody = document.getElementById('conversion-modal-body');

    if (!modal || !modalBody) return;

    modalTitle.textContent = 'Conversion Result: ' + title;

    var html = '<div class="conversion-result-grid">';

    if (data.success === false && data.error) {
        html += resultCard('Status', data.error, 'warning');
    }
    if (data.message) {
        html += resultCard('Message', data.message, 'info');
    }
    if (data.programs_converted !== undefined) {
        html += resultCard('Programs Converted', data.programs_converted, 'success');
    }
    if (data.programs_failed !== undefined) {
        html += resultCard('Programs Failed', data.programs_failed, data.programs_failed > 0 ? 'error' : 'success');
    }
    if (data.programs_skipped !== undefined && data.programs_skipped > 0) {
        html += resultCard('Programs Skipped', data.programs_skipped, 'warning');
    }
    if (data.total_converted !== undefined) {
        html += resultCard('Total Converted', data.total_converted, 'success');
    }
    if (data.total_failed !== undefined) {
        html += resultCard('Total Failed', data.total_failed, data.total_failed > 0 ? 'error' : 'success');
    }
    if (data.waves_processed !== undefined) {
        html += resultCard('Waves Processed', data.waves_processed, 'info');
    }
    if (data.total_duration_seconds !== undefined) {
        html += resultCard('Duration', data.total_duration_seconds.toFixed(1) + 's', 'info');
    }
    if (data.output_dir) {
        html += resultCard('Output', data.output_dir, 'info');
    }

    // Skipped programs list
    if (data.skipped_programs && data.skipped_programs.length > 0) {
        html += '</div>';
        html += '<div class="conversion-result-programs">';
        html += '<h4>Skipped Programs (copybooks/JCL/utilities)</h4>';
        html += '<ul>';
        data.skipped_programs.forEach(function(p) {
            html += '<li>' + escapeHtml(p) + '</li>';
        });
        html += '</ul>';
        html += '</div>';
        html += '<div class="conversion-result-grid">';
    }

    // Dry run: show program list
    if (data.dry_run && data.programs) {
        html += '</div>';
        html += '<div class="conversion-result-programs">';
        html += '<h4>Programs to Convert (' + data.count + ')</h4>';
        html += '<ul>';
        data.programs.forEach(function(p) {
            html += '<li>' + escapeHtml(p) + '</li>';
        });
        html += '</ul>';
        html += '</div>';
    } else {
        html += '</div>';
    }

    // Wave results (convert-all)
    if (data.wave_results && data.wave_results.length > 0) {
        html += '<div class="conversion-wave-results">';
        html += '<h4>Per-Wave Results</h4>';
        data.wave_results.forEach(function(wr) {
            var statusIcon = wr.success ? '✅' : '❌';
            html += '<div class="wave-result-row">';
            html += '<span>' + statusIcon + ' ' + escapeHtml(wr.wave_id || '') + '</span>';
            html += '<span>' + (wr.programs_converted || 0) + ' converted</span>';
            html += '<span>' + (wr.programs_failed || 0) + ' failed</span>';
            if (wr.total_duration_seconds) html += '<span>' + wr.total_duration_seconds.toFixed(1) + 's</span>';
            html += '</div>';
        });
        html += '</div>';
    }

    modalBody.innerHTML = html;

    // Add shortcut link to Conversion Status page
    var projectId = getProjectId();
    if (projectId) {
        var linkDiv = document.createElement('div');
        linkDiv.style.cssText = 'text-align:center;margin:16px 0 8px;';
        var link = document.createElement('a');
        link.href = '/static/conversion-status.html?project=' + projectId;
        link.textContent = '📊 View Detailed Conversion Status →';
        link.style.cssText = 'display:inline-block;padding:10px 24px;background:linear-gradient(135deg,#667eea,#764ba2);color:#fff;border-radius:8px;text-decoration:none;font-weight:600;font-size:14px;transition:opacity 0.2s;';
        link.onmouseenter = function() { link.style.opacity = '0.85'; };
        link.onmouseleave = function() { link.style.opacity = '1'; };
        modalBody.appendChild(linkDiv);
        linkDiv.appendChild(link);
    }

    modal.style.display = 'flex';

    // Fetch and append the Conversion Health Card below the basic results
    _fetchAndAppendHealthCard(modalBody);
}

function _fetchAndAppendHealthCard(container) {
    var urlParams = new URLSearchParams(window.location.search);
    var projectId = urlParams.get('project');
    if (!projectId) return;

    var headers = {};
    try {
        var sid = localStorage.getItem('shiftscripts_session_id');
        if (sid) headers['X-Session-ID'] = sid;
    } catch (e) {}

    fetch('/api/v1/cobol/' + projectId + '/conversion-health-card', { headers: headers })
        .then(function(resp) { return resp.ok ? resp.json() : null; })
        .then(function(data) {
            if (!data || !data.health_card) return;
            var card = data.health_card;
            var hcDiv = document.createElement('div');
            hcDiv.innerHTML = _buildHealthCardHTML(card);
            container.appendChild(hcDiv);
        })
        .catch(function() { /* silently skip if not available */ });
}

function _buildHealthCardHTML(card) {
    var overall = card.overall_status || 'needs_attention';
    var overallLabel = overall === 'healthy' ? '💚 Healthy' :
                       overall === 'needs_review' ? '🟡 Needs Review' : '🔴 Needs Attention';
    var overallColor = overall === 'healthy' ? '#22c55e' :
                       overall === 'needs_review' ? '#f59e0b' : '#ef4444';
    var summary = card.summary || {};
    var gates = card.gates || [];

    var html = '<div style="margin-top:20px;border-top:2px solid #e2e8f0;padding-top:16px;">';
    html += '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">';
    html += '<h4 style="margin:0;font-size:16px;color:#1e293b;">Conversion Health Card</h4>';
    html += '<span style="background:' + overallColor + ';color:#fff;padding:3px 10px;border-radius:12px;font-size:12px;font-weight:600;">' + overallLabel + '</span>';
    html += '</div>';

    // Summary tiles
    html += '<div style="display:grid;grid-template-columns:repeat(6,1fr);gap:8px;margin-bottom:14px;">';
    html += _hcTile('Programs', summary.programs_converted || 0, '#64748b');
    html += _hcTile('Compile', summary.compile_success ? 'PASS' : 'FAIL', summary.compile_success ? '#22c55e' : '#ef4444');
    html += _hcTile('IR Coverage', (summary.semantic_coverage_pct || 0) + '%', summary.semantic_coverage_pct >= 80 ? '#22c55e' : '#f59e0b');
    html += _hcTile('Tests', summary.tests_passed === true ? 'PASS' : summary.tests_passed === false ? 'FAIL' : 'N/A', summary.tests_passed ? '#22c55e' : '#94a3b8');
    html += _hcTile('LLM Calls', summary.total_llm_calls || 0, '#64748b');
    html += _hcTile('Stubs', summary.total_stubs || 0, summary.total_stubs === 0 ? '#22c55e' : '#f59e0b');
    html += '</div>';

    // Gate rows
    html += '<div style="font-size:12px;font-weight:600;color:#475569;text-transform:uppercase;letter-spacing:0.5px;margin-bottom:6px;">Gate-by-Gate Status</div>';
    gates.forEach(function(g) {
        var icon = g.status === 'pass' ? '✅' : g.status === 'warning' ? '⚠️' : g.status === 'fail' ? '❌' : '⏭️';
        html += '<div style="display:flex;align-items:center;gap:8px;padding:5px 0;border-bottom:1px solid #f1f5f9;font-size:13px;">';
        html += '<span>' + icon + '</span>';
        html += '<span style="font-weight:600;color:#1e293b;min-width:180px;">' + escapeHtml(g.gate) + '</span>';
        html += '<span style="color:#64748b;flex:1;">' + escapeHtml(g.detail || '') + '</span>';
        html += '</div>';

        // Show detail items if any
        if (g.items && g.items.length) {
            g.items.slice(0, 5).forEach(function(item) {
                html += '<div style="font-size:11px;color:#92400e;padding:2px 0 2px 32px;">' +
                    escapeHtml(typeof item === 'string' ? item : JSON.stringify(item)) + '</div>';
            });
        }

        // Show per-program details if any
        if (g.programs && g.programs.length) {
            g.programs.slice(0, 8).forEach(function(p) {
                var name = p.program || '?';
                var info = '';
                if (p.stubs) info = p.stubs + ' stub(s): ' + (p.stubbed_methods || []).join(', ');
                else if (p.status) info = p.status + ' — ' + (p.errors || 0) + ' error(s)';
                else if (p.coverage_pct !== undefined) info = 'coverage ' + p.coverage_pct + '%';
                html += '<div style="display:flex;justify-content:space-between;font-size:12px;padding:2px 0 2px 32px;">';
                html += '<span style="font-weight:500;color:#334155;">' + escapeHtml(name) + '</span>';
                html += '<span style="color:#64748b;">' + escapeHtml(info) + '</span>';
                html += '</div>';

                // Error messages
                if (p.error_messages && p.error_messages.length) {
                    p.error_messages.slice(0, 3).forEach(function(msg) {
                        html += '<div style="font-size:11px;color:#dc2626;padding:1px 0 1px 48px;font-family:monospace;">⛔ ' + escapeHtml(msg) + '</div>';
                    });
                }

                // Missing operations (semantic)
                if (p.missing && p.missing.length) {
                    p.missing.slice(0, 5).forEach(function(op) {
                        html += '<div style="font-size:11px;color:#d97706;padding:1px 0 1px 48px;">📋 Missing: ' + escapeHtml(op) + '</div>';
                    });
                }
            });
        }
    });

    html += '</div>';
    return html;
}

function _hcTile(label, value, color) {
    return '<div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;padding:8px 4px;text-align:center;">' +
        '<div style="font-size:18px;font-weight:700;color:' + color + ';">' + escapeHtml(String(value)) + '</div>' +
        '<div style="font-size:10px;color:#64748b;margin-top:2px;text-transform:uppercase;">' + escapeHtml(label) + '</div>' +
        '</div>';
}

function resultCard(label, value, type) {
    return '<div class="conversion-result-card conversion-result-' + type + '">' +
        '<div class="conversion-result-label">' + escapeHtml(label) + '</div>' +
        '<div class="conversion-result-value">' + escapeHtml(String(value)) + '</div>' +
        '</div>';
}

function closeConversionModal() {
    var modal = document.getElementById('conversion-result-modal');
    if (modal) modal.style.display = 'none';
}

// ============================================================
// Navigation
// ============================================================

function updateNavLinks(projectId) {
    if (!projectId) return;
    var links = {
        '/static/index.html': '/static/index.html?project=' + projectId + '&page=analytics',
        '/static/conversion-status.html': '/static/conversion-status.html?project=' + projectId,
        '/static/project-dna.html': '/static/project-dna.html?project=' + projectId,
        '/static/risk-assessment.html': '/static/risk-assessment.html?project=' + projectId,
        '/static/plan-conversion.html': '/static/plan-conversion.html?project=' + projectId
    };
    Object.keys(links).forEach(function(href) {
        var el = document.querySelector('a[href="' + href + '"]');
        if (el) el.href = links[href];
    });
}

// ============================================================
// Init
// ============================================================

document.addEventListener('DOMContentLoaded', function() {
    // Wire up status select change
    var sel = document.getElementById('detail-status-select');
    if (sel) sel.addEventListener('change', toggleBlockedReason);

    // Event delegation for wave accordion (replaces inline onclick handlers)
    var accordion = document.getElementById('wave-accordion');
    if (accordion) {
        accordion.addEventListener('click', function(e) {
            // Skip clicks on convert/dryrun buttons (handled by their own onclick)
            if (e.target.closest('.wave-convert-btn')) return;

            // Wave panel header toggle
            var header = e.target.closest('.wave-panel-header[data-wave-id]');
            if (header) {
                toggleWavePanel(header.getAttribute('data-wave-id'));
                return;
            }
            // Program name link click
            var progLink = e.target.closest('.program-name-link[data-program-name]');
            if (progLink) {
                showProgramDetail(progLink.getAttribute('data-program-name'));
                return;
            }
        });
    }

    // Close conversion modal on outside click
    var conversionModal = document.getElementById('conversion-result-modal');
    if (conversionModal) {
        conversionModal.addEventListener('click', function(e) {
            if (e.target === conversionModal) closeConversionModal();
        });
    }

    loadWavePlan();
});

// ============================================================
// §2.1 — Real-Time Conversion Progress Panel
// ============================================================

var _conversionProgressInterval = null;
var _conversionStartTime = null;

function _showConversionProgressPanel() {
    var panel = document.getElementById('conversion-progress-panel');
    var content = document.getElementById('conversion-progress-content');
    var elapsed = document.getElementById('conversion-progress-elapsed');
    if (!panel) return;

    panel.style.display = 'block';
    if (content) content.textContent = 'Conversion in progress...';
    if (elapsed) elapsed.textContent = '';

    _conversionStartTime = Date.now();

    // Poll engine health every 5 seconds to show elapsed time
    _conversionProgressInterval = setInterval(function() {
        var elapsedSec = Math.round((Date.now() - _conversionStartTime) / 1000);
        var min = Math.floor(elapsedSec / 60);
        var sec = elapsedSec % 60;
        var timeStr = min > 0 ? min + 'm ' + sec + 's' : sec + 's';

        if (elapsed) {
            elapsed.textContent = '⏱ Elapsed: ' + timeStr;
        }
        if (content) {
            content.textContent = 'Conversion pipeline running... (' + timeStr + ' elapsed)';
        }

        // Best-effort health check to confirm engine is still alive
        var projectId = getProjectId();
        if (projectId) {
            var sessionHeaders = getSessionHeaders();
            fetch(API_BASE + '/' + encodeURIComponent(projectId) + '/wave-plan/conversion-engine/health', {
                method: 'GET',
                headers: sessionHeaders,
                credentials: 'same-origin'
            }).then(function(resp) {
                if (!resp.ok && content) {
                    content.textContent = 'Conversion running... (engine health check failed, retrying)';
                }
            }).catch(function() {
                // Ignore — engine may be busy
            });
        }
    }, 5000);
}

function _hideConversionProgressPanel() {
    var panel = document.getElementById('conversion-progress-panel');
    if (panel) panel.style.display = 'none';

    if (_conversionProgressInterval) {
        clearInterval(_conversionProgressInterval);
        _conversionProgressInterval = null;
    }
    _conversionStartTime = null;
}
