/**
 * Risk Assessment Dashboard JavaScript
 * Loads and displays risk metrics, complexity analysis, migration roadmap,
 * classification summary, dependency health, and per-program metrics.
 */

// Chart color palette (matching project-dna.js)
var CHART_COLORS = [
    '#6366f1', '#8b5cf6', '#ec4899', '#f43f5e', '#f97316',
    '#eab308', '#22c55e', '#14b8a6', '#06b6d4', '#3b82f6',
    '#6b7280'
];

// API base URL
var API_BASE = (typeof window !== 'undefined' && window.location && window.location.origin)
    ? window.location.origin + '/api/v1/cobol'
    : '/api/v1/cobol';

// Module-level state for program table sorting/pagination
var allProgramMetrics = [];
var unfilteredProgramMetrics = [];
var currentPage = 1;
var pageSize = 20;
var currentSortColumn = null;
var currentSortDirection = 'asc';
var activeDrillDown = null;
var cachedRiskData = null;

// ============================================================
// Shared Helpers
// ============================================================

function getSessionHeaders() {
    var headers = {};
    try {
        var sessionId = localStorage.getItem('shiftscripts_session_id');
        if (sessionId) headers['X-Session-ID'] = sessionId;
    } catch (e) {}
    return headers;
}

function getRiskColor(level) {
    if (!level) return '#6b7280';
    var upper = String(level).toUpperCase();
    if (upper === 'LOW') return '#22c55e';
    if (upper === 'MEDIUM') return '#f59e0b';
    if (upper === 'HIGH') return '#ef4444';
    return '#6b7280';
}

function getRiskClass(level) {
    if (!level) return '';
    var upper = String(level).toUpperCase();
    if (upper === 'LOW') return 'risk-low';
    if (upper === 'MEDIUM') return 'risk-medium';
    if (upper === 'HIGH') return 'risk-high';
    return '';
}

function createPieChart(canvasId, labels, data, colors) {
    var canvas = document.getElementById(canvasId);
    if (!canvas) return;
    var ctx = canvas.getContext('2d');
    new Chart(ctx, {
        type: 'pie',
        data: {
            labels: labels,
            datasets: [{
                data: data,
                backgroundColor: colors
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            plugins: {
                legend: {
                    position: 'bottom'
                }
            }
        }
    });
}

function createBarChart(canvasId, labels, data, colors) {
    var canvas = document.getElementById(canvasId);
    if (!canvas) return;
    var ctx = canvas.getContext('2d');
    new Chart(ctx, {
        type: 'bar',
        data: {
            labels: labels,
            datasets: [{
                data: data,
                backgroundColor: colors
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            plugins: {
                legend: {
                    display: false
                }
            },
            scales: {
                y: {
                    beginAtZero: true
                }
            }
        }
    });
}

function showError(message) {
    var loadingEl = document.getElementById('loading-indicator');
    var errorContainer = document.getElementById('error-container');
    var errorText = document.getElementById('error-text');
    if (loadingEl) loadingEl.style.display = 'none';
    if (errorText) errorText.textContent = message;
    if (errorContainer) errorContainer.style.display = 'flex';
}

function setNoData(elementId, message) {
    var el = document.getElementById(elementId);
    if (el) {
        el.innerHTML = '<p class="no-data-placeholder">No data available</p>';
    }
}

// ============================================================
// Core Loading, Auth, and Error Handling (Task 5)
// ============================================================

async function loadRiskAssessment() {
    var urlParams = new URLSearchParams(window.location.search);
    var projectId = urlParams.get('project');

    if (!projectId) {
        showError('No project ID provided');
        return;
    }

    var sessionHeaders = getSessionHeaders();
    var sessionId = sessionHeaders['X-Session-ID'];
    if (!sessionId) {
        window.location.href = '/?redirect=' + encodeURIComponent('/static/risk-assessment.html?project=' + (projectId || ''));
        return;
    }

    var loadingEl = document.getElementById('loading-indicator');
    var errorContainer = document.getElementById('error-container');
    if (loadingEl) loadingEl.style.display = 'flex';
    if (errorContainer) errorContainer.style.display = 'none';

    // Hide all dashboard sections during loading
    var sections = document.querySelectorAll('.dashboard-section');
    for (var i = 0; i < sections.length; i++) {
        sections[i].style.display = 'none';
    }

    try {
        var url = API_BASE + '/' + encodeURIComponent(projectId) + '/risk-assessment';
        var response = await fetch(url, {
            method: 'GET',
            headers: { 'X-Session-ID': sessionId },
            credentials: 'same-origin'
        });

        var status = Number(response.status);

        if (status === 401) {
            try { localStorage.removeItem('shiftscripts_session_id'); } catch (e) {}
            window.location.href = '/?redirect=' + encodeURIComponent('/static/risk-assessment.html?project=' + (projectId || ''));
            return;
        }

        if (status === 404) {
            var errData = {};
            try { errData = await response.json(); } catch (e) {}
            showError(errData.detail || 'Risk assessment data not found');
            return;
        }

        if (!response.ok) {
            throw new Error('HTTP error! status: ' + response.status);
        }

        var data = await response.json();

        if (!data.success) {
            throw new Error(data.error || 'Failed to load risk assessment');
        }

        // Hide loading, show sections
        if (loadingEl) loadingEl.style.display = 'none';
        for (var i = 0; i < sections.length; i++) {
            sections[i].style.display = 'block';
        }

        // Dispatch to populate functions
        cachedRiskData = data;

        // Debug: log section data availability
        console.log('[RiskAssessment] API response keys:', Object.keys(data));
        console.log('[RiskAssessment] complexity_analysis:', data.complexity_analysis ? 'present (' + Object.keys(data.complexity_analysis).length + ' keys)' : 'EMPTY');
        console.log('[RiskAssessment] classification_summary:', data.classification_summary ? 'present (' + Object.keys(data.classification_summary).length + ' keys)' : 'EMPTY');
        console.log('[RiskAssessment] per_program_metrics:', Array.isArray(data.per_program_metrics) ? data.per_program_metrics.length + ' programs' : 'MISSING');

        // Each populate function is wrapped in try/catch so that a
        // failure in one section does not prevent the rest from rendering.
        var populators = [
            ['RiskOverview', function() { populateRiskOverview(data); }],
            ['Trending', function() { populateTrending(data); }],
            ['ComplexityDistribution', function() { populateComplexityDistribution(data); }],
            ['MigrationRoadmap', function() { populateMigrationRoadmap(data); }],
            ['ClassificationSummary', function() { populateClassificationSummary(data); }],
            ['DependencyHealth', function() { populateDependencyHealth(data); }],
            ['ProgramTable', function() { populateProgramTable(data); }],
            ['WavePlan', function() { populateWavePlan(data); }]
        ];
        for (var p = 0; p < populators.length; p++) {
            try {
                populators[p][1]();
            } catch (sectionErr) {
                console.error('Error populating ' + populators[p][0] + ':', sectionErr);
            }
        }

        // Update nav links with project context
        updateNavLinks(projectId);

        // Load validation framework data (separate API call)
        loadValidationFramework();

    } catch (error) {
        showError('Connection error. Please check your network and try again.');
    }
}

function updateNavLinks(projectId) {
    if (!projectId) return;
    var codeWikiLink = document.querySelector('a[href="/static/index.html"]');
    if (codeWikiLink) codeWikiLink.href = '/static/index.html?project=' + projectId + '&page=analytics';
    var conversionLink = document.querySelector('a[href="/static/conversion-status.html"]');
    if (conversionLink) conversionLink.href = '/static/conversion-status.html?project=' + projectId;
    var dnaLink = document.querySelector('a[href="/static/project-dna.html"]');
    if (dnaLink) dnaLink.href = '/static/project-dna.html?project=' + projectId;
    var riskLink = document.querySelector('a[href="/static/risk-assessment.html"]');
    if (riskLink) riskLink.href = '/static/risk-assessment.html?project=' + projectId;
}

document.addEventListener('DOMContentLoaded', function() {
    loadRiskAssessment();
});

// ============================================================
// Task 6: populateRiskOverview()
// ============================================================

function populateRiskOverview(data) {
    var risk = data.risk_mitigation;
    var readiness = data.modernization_readiness;

    if ((!risk || Object.keys(risk).length === 0) && (!readiness || Object.keys(readiness).length === 0)) {
        var section = document.getElementById('risk-overview');
        if (section) {
            var content = section.querySelector('.overview-top-row');
            if (content) content.innerHTML = '<p class="no-data-placeholder">No data available</p>';
            var grid = section.querySelector('.metric-cards-grid');
            if (grid) grid.innerHTML = '<p class="no-data-placeholder">No data available</p>';
        }
        return;
    }

    // Quality score
    if (readiness) {
        var scoreEl = document.getElementById('quality-score-value');
        if (scoreEl) scoreEl.textContent = readiness.quality_score != null ? Math.round(readiness.quality_score) : '--';

        // Risk level
        var riskLevelEl = document.getElementById('risk-level-value');
        var riskBadge = document.getElementById('risk-level-badge');
        if (riskLevelEl) riskLevelEl.textContent = readiness.risk_level || '--';
        if (riskBadge) {
            riskBadge.className = 'badge-card ' + getRiskClass(readiness.risk_level);
        }

        // Readiness status
        var readinessEl = document.getElementById('readiness-status-value');
        var readinessBadge = document.getElementById('readiness-status-badge');
        if (readinessEl) {
            var statusText = readiness.readiness_status || '--';
            readinessEl.textContent = statusText.replace(/_/g, ' ');
        }
        if (readinessBadge) {
            var statusClass = '';
            var rs = String(readiness.readiness_status || '').toUpperCase();
            if (rs === 'READY') statusClass = 'risk-low';
            else if (rs === 'NEEDS_PREPARATION') statusClass = 'risk-medium';
            else if (rs === 'HIGH_RISK') statusClass = 'risk-high';
            readinessBadge.className = 'badge-card ' + statusClass;
        }
    }

    // Risk mitigation metrics
    if (risk) {
        // Dead code
        var deadPctEl = document.getElementById('dead-code-pct');
        if (deadPctEl) deadPctEl.textContent = risk.dead_code_pct != null ? risk.dead_code_pct.toFixed(1) + '%' : '0%';
        var deadDetailEl = document.getElementById('dead-code-detail');
        if (deadDetailEl) {
            var deadPrograms = risk.dead_programs || [];
            deadDetailEl.textContent = deadPrograms.length + ' dead program' + (deadPrograms.length !== 1 ? 's' : '');
        }

        // Missing dependencies
        var missingCountEl = document.getElementById('missing-deps-count');
        if (missingCountEl) missingCountEl.textContent = risk.missing_dependencies != null ? risk.missing_dependencies : 0;
        var missingDetailEl = document.getElementById('missing-deps-detail');
        if (missingDetailEl) {
            var depsList = risk.missing_deps_list || [];
            var displayList = depsList.slice(0, 10);
            if (displayList.length > 0) {
                var html = '<ul class="missing-deps-list">';
                for (var i = 0; i < displayList.length; i++) {
                    var dep = displayList[i];
                    html += '<li><strong>' + escapeHtml(dep.name || '') + '</strong>';
                    if (dep.referenced_by && dep.referenced_by.length > 0) {
                        html += ' <span class="ref-by">(ref: ' + escapeHtml(dep.referenced_by.join(', ')) + ')</span>';
                    }
                    html += '</li>';
                }
                html += '</ul>';
                missingDetailEl.innerHTML = html;
            } else {
                missingDetailEl.textContent = 'None';
            }
        }

        // Other metric cards
        var highComplexEl = document.getElementById('high-complexity-count');
        if (highComplexEl) highComplexEl.textContent = risk.high_complexity_count != null ? risk.high_complexity_count : 0;

        var cicsEl = document.getElementById('cics-programs-count');
        if (cicsEl) cicsEl.textContent = risk.cics_programs != null ? risk.cics_programs : 0;

        var emptyEl = document.getElementById('empty-files-count');
        if (emptyEl) emptyEl.textContent = risk.empty_files_count != null ? risk.empty_files_count : 0;

        var orphanedEl = document.getElementById('orphaned-paragraphs-count');
        if (orphanedEl) orphanedEl.textContent = risk.orphaned_paragraphs_count != null ? risk.orphaned_paragraphs_count : 0;
    }
}

function escapeHtml(str) {
    var div = document.createElement('div');
    div.appendChild(document.createTextNode(str));
    return div.innerHTML;
}

// ============================================================
// Task 7: populateComplexityDistribution() and populateWavePlan()
// ============================================================

function populateComplexityDistribution(data) {
    var complexity = data.complexity_analysis;
    var metrics = data.per_program_metrics || [];

    // If both sources are empty, show no-data placeholder
    if ((!complexity || Object.keys(complexity).length === 0) && metrics.length === 0) {
        setNoData('complexity-dist', 'No data available');
        return;
    }

    // Bar chart from wave statistics (matches the wave table)
    var waveStats = (complexity && complexity.wave_statistics) || {};
    var waveLabels = ['Automated', 'Standard', 'Complex', 'Critical Risk'];
    var waveKeys = ['wave_1', 'wave_2', 'wave_3', 'wave_4'];
    var waveCounts = [];
    for (var w = 0; w < waveKeys.length; w++) {
        waveCounts.push((waveStats[waveKeys[w]] || {}).count || 0);
    }
    var waveColors = ['#22c55e', '#3b82f6', '#f59e0b', '#ef4444'];

    var totalWave = 0;
    for (var w = 0; w < waveCounts.length; w++) totalWave += waveCounts[w];

    if (totalWave > 0) {
        createBarChart(
            'complexity-bar-chart',
            waveLabels,
            waveCounts,
            waveColors
        );
    }

    // Wave statistics table (from complexity_analysis)
    var tbody = document.getElementById('wave-stats-body');
    if (tbody && complexity) {
        var waveStats = (complexity.wave_statistics) || {};
        var waves = [
            { key: 'wave_1', label: 'Wave 1: Automated' },
            { key: 'wave_2', label: 'Wave 2: Standard' },
            { key: 'wave_3', label: 'Wave 3: Complex' },
            { key: 'wave_4', label: 'Wave 4: Critical Risk' }
        ];
        var html = '';
        for (var i = 0; i < waves.length; i++) {
            var ws = waveStats[waves[i].key] || {};
            html += '<tr>';
            html += '<td>' + escapeHtml(waves[i].label) + '</td>';
            html += '<td>' + (ws.count || 0) + '</td>';
            html += '<td>' + (ws.total_loc || 0).toLocaleString() + '</td>';
            html += '<td>' + (ws.total_effort_weeks != null ? ws.total_effort_weeks.toFixed(1) : '0') + '</td>';
            html += '<td>' + (ws.automation || '0%') + '</td>';
            html += '</tr>';
        }
        tbody.innerHTML = html;
    }
}

function populateWavePlan(data) {
    var complexity = data.complexity_analysis;

    if (!complexity || Object.keys(complexity).length === 0) {
        setNoData('wave-plan', 'No data available');
        return;
    }

    var wavePlan = complexity.wave_plan || {};
    var waveStats = complexity.wave_statistics || {};

    var waveConfig = [
        { id: 'wave-1', key: 'wave_1_automated', statsKey: 'wave_1' },
        { id: 'wave-2', key: 'wave_2_standard', statsKey: 'wave_2' },
        { id: 'wave-3', key: 'wave_3_complex', statsKey: 'wave_3' },
        { id: 'wave-4', key: 'wave_4_critical_risk', statsKey: 'wave_4' }
    ];

    for (var w = 0; w < waveConfig.length; w++) {
        var cfg = waveConfig[w];
        var programs = wavePlan[cfg.key] || [];
        var stats = waveStats[cfg.statsKey] || {};

        // Update summary stats
        var countEl = document.getElementById(cfg.id + '-count');
        if (countEl) countEl.textContent = (stats.count || programs.length) + ' programs';
        var locEl = document.getElementById(cfg.id + '-loc');
        if (locEl) locEl.textContent = (stats.total_loc || 0).toLocaleString() + ' LOC';
        var effortEl = document.getElementById(cfg.id + '-effort');
        if (effortEl) effortEl.textContent = (stats.total_effort_weeks != null ? stats.total_effort_weeks.toFixed(1) : '0') + ' weeks';
        var autoEl = document.getElementById(cfg.id + '-automation');
        if (autoEl) autoEl.textContent = stats.automation || '0%';

        // Populate program rows
        var tbody = document.getElementById(cfg.id + '-programs');
        if (tbody) {
            if (programs.length === 0) {
                tbody.innerHTML = '<tr><td colspan="7" class="no-data-placeholder">No programs in this wave</td></tr>';
            } else {
                var html = '';
                for (var p = 0; p < programs.length; p++) {
                    var prog = programs[p];
                    html += '<tr>';
                    html += '<td>' + escapeHtml(prog.name || '') + '</td>';
                    html += '<td>' + (prog.equivalic_score != null ? prog.equivalic_score.toFixed(1) : '--') + '</td>';
                    html += '<td>' + escapeHtml(prog.tshirt_size || '--') + '</td>';
                    html += '<td>' + (prog.loc || 0).toLocaleString() + '</td>';
                    html += '<td>' + escapeHtml(prog.execution_env || '--') + '</td>';
                    html += '<td>' + escapeHtml(prog.conversion_risk || '--') + '</td>';
                    html += '<td>' + (prog.estimated_effort_weeks != null ? prog.estimated_effort_weeks.toFixed(1) : '--') + '</td>';
                    html += '</tr>';
                }
                tbody.innerHTML = html;
            }
        }
    }

    // Recommended sequence
    var seqContainer = document.getElementById('recommended-sequence');
    if (seqContainer) {
        var sequence = complexity.recommended_sequence || [];
        if (sequence.length > 0) {
            var html = '<h3>Recommended Conversion Sequence</h3><ol class="sequence-list">';
            for (var s = 0; s < sequence.length; s++) {
                var step = sequence[s];
                html += '<li><strong>' + escapeHtml(step.label || step.wave || '') + '</strong>';
                if (step.recommendation) {
                    html += ' — ' + escapeHtml(step.recommendation);
                }
                html += '</li>';
            }
            html += '</ol>';
            seqContainer.innerHTML = html;
        }
    }
}

function toggleWavePanel(waveId) {
    var body = document.getElementById(waveId + '-body');
    var panel = document.getElementById(waveId + '-panel');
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
// Task 8: populateMigrationRoadmap()
// ============================================================

function populateMigrationRoadmap(data) {
    var roadmap = data.migration_roadmap;

    if (!roadmap || Object.keys(roadmap).length === 0) {
        var section = document.getElementById('migration-roadmap');
        if (section) {
            var phases = section.querySelector('.roadmap-phases');
            if (phases) phases.innerHTML = '<p class="no-data-placeholder">No data available</p>';
        }
        return;
    }

    var phases = ['phase1', 'phase2', 'phase3'];
    for (var i = 0; i < phases.length; i++) {
        var phaseKey = phases[i];
        var phase = roadmap[phaseKey];
        if (!phase) continue;

        var card = document.getElementById(phaseKey + '-card');
        if (card) {
            card.className = 'phase-card ' + getRiskClass(phase.risk);
        }

        var nameEl = document.getElementById(phaseKey + '-name');
        if (nameEl) nameEl.textContent = phase.name || ('Phase ' + (i + 1));

        var riskEl = document.getElementById(phaseKey + '-risk');
        if (riskEl) {
            riskEl.textContent = phase.risk || '--';
            riskEl.style.backgroundColor = getRiskColor(phase.risk);
            riskEl.style.color = '#fff';
        }

        var durationEl = document.getElementById(phaseKey + '-duration');
        if (durationEl) durationEl.textContent = phase.duration_months != null ? phase.duration_months + ' months' : '--';

        var programsEl = document.getElementById(phaseKey + '-programs');
        if (programsEl) programsEl.textContent = phase.programs != null ? phase.programs + ' programs' : '--';

        var effortEl = document.getElementById(phaseKey + '-effort');
        if (effortEl) effortEl.textContent = phase.effort_pct != null ? phase.effort_pct + '%' : '--';

        var descEl = document.getElementById(phaseKey + '-description');
        if (descEl) descEl.textContent = phase.description || '';
    }
}

// ============================================================
// Task 9: populateClassificationSummary()
// ============================================================

function populateClassificationSummary(data) {
    var classification = data.classification_summary;

    if (!classification || Object.keys(classification).length === 0) {
        var section = document.getElementById('classification');
        if (section) {
            var charts = section.querySelector('.classification-charts');
            if (charts) charts.innerHTML = '<p class="no-data-placeholder">No classification data available. Ensure classification_report.json exists in the analysis directory.</p>';
        }
        return;
    }

    // Execution environment pie chart
    var execEnv = classification.execution_environment || {};
    var execLabels = Object.keys(execEnv);
    var execData = execLabels.map(function(k) { return execEnv[k]; });
    if (execLabels.length > 0) {
        createPieChart('exec-env-chart', execLabels, execData, CHART_COLORS.slice(0, execLabels.length));
    }

    // Data access pattern pie chart
    var dataAccess = classification.data_access || {};
    var daLabels = Object.keys(dataAccess);
    var daData = daLabels.map(function(k) { return dataAccess[k]; });
    if (daLabels.length > 0) {
        createPieChart('data-access-chart', daLabels, daData, CHART_COLORS.slice(0, daLabels.length));
    }

    // Functional role pie chart
    var funcRole = classification.functional_role || {};
    var frLabels = Object.keys(funcRole);
    var frData = frLabels.map(function(k) { return funcRole[k]; });
    if (frLabels.length > 0) {
        createPieChart('functional-role-chart', frLabels, frData, CHART_COLORS.slice(0, frLabels.length));
    }

    // Hybrid patterns table (conditional)
    var hybridPatterns = classification.hybrid_patterns || {};
    var hybridKeys = Object.keys(hybridPatterns);
    if (hybridKeys.length > 0) {
        var hybridContainer = document.getElementById('hybrid-patterns-container');
        if (hybridContainer) hybridContainer.style.display = 'block';
        var hybridBody = document.getElementById('hybrid-patterns-body');
        if (hybridBody) {
            var html = '';
            for (var i = 0; i < hybridKeys.length; i++) {
                html += '<tr>';
                html += '<td>' + escapeHtml(hybridKeys[i]) + '</td>';
                html += '<td>' + hybridPatterns[hybridKeys[i]] + '</td>';
                html += '</tr>';
            }
            hybridBody.innerHTML = html;
        }
    }

    // Programming model table (conditional)
    var progModel = classification.programming_model || {};
    var modelKeys = Object.keys(progModel);
    if (modelKeys.length > 0) {
        var modelContainer = document.getElementById('programming-model-container');
        if (modelContainer) modelContainer.style.display = 'block';
        var modelBody = document.getElementById('programming-model-body');
        if (modelBody) {
            var html = '';
            for (var i = 0; i < modelKeys.length; i++) {
                html += '<tr>';
                html += '<td>' + escapeHtml(modelKeys[i]) + '</td>';
                html += '<td>' + progModel[modelKeys[i]] + '</td>';
                html += '</tr>';
            }
            modelBody.innerHTML = html;
        }
    }
}

// ============================================================
// Task 10: populateDependencyHealth()
// ============================================================

function populateDependencyHealth(data) {
    var health = data.dependency_health;

    if (!health || Object.keys(health).length === 0) {
        var section = document.getElementById('dependency-health');
        if (section) {
            var stats = section.querySelector('.dep-health-stats');
            if (stats) stats.innerHTML = '<p class="no-data-placeholder">No data available</p>';
            var circContainer = document.getElementById('circular-deps-container');
            if (circContainer) circContainer.style.display = 'none';
            var semContainer = document.getElementById('semantic-validation-container');
            if (semContainer) semContainer.style.display = 'none';
        }
        return;
    }

    // Node and edge counts
    var nodeEl = document.getElementById('node-count');
    if (nodeEl) nodeEl.textContent = health.node_count != null ? health.node_count : 0;

    var edgeEl = document.getElementById('edge-count');
    if (edgeEl) edgeEl.textContent = health.edge_count != null ? health.edge_count : 0;

    // Circular dependencies
    var circDeps = health.circular_dependencies || [];
    var circCountEl = document.getElementById('circular-deps-count');
    if (circCountEl) circCountEl.textContent = circDeps.length;

    var circContainer = document.getElementById('circular-deps-container');
    var circList = document.getElementById('circular-deps-list');

    if (circDeps.length > 0) {
        if (circContainer) circContainer.classList.add('warning-highlight');
        if (circList) {
            var html = '';
            for (var i = 0; i < circDeps.length; i++) {
                var cycle = circDeps[i];
                if (Array.isArray(cycle)) {
                    html += '<li class="circular-dep-item">' + escapeHtml(cycle.join(' → ')) + '</li>';
                } else {
                    html += '<li class="circular-dep-item">' + escapeHtml(String(cycle)) + '</li>';
                }
            }
            circList.innerHTML = html;
        }
    } else {
        if (circList) circList.innerHTML = '<li class="no-deps">No circular dependencies detected</li>';
    }

    // Semantic validation
    var semContent = document.getElementById('semantic-validation-content');
    if (semContent) {
        var validation = health.semantic_validation || {};
        var html = '<div class="validation-grid">';

        // Copybook consistency
        var copybook = validation.copybook_consistency || {};
        html += '<div class="validation-card">';
        html += '<h4>Copybook Consistency</h4>';
        html += '<div class="validation-status ' + (copybook.status === 'PASS' ? 'status-pass' : 'status-fail') + '">';
        html += copybook.status || 'N/A';
        html += '</div>';
        if (copybook.copybooks_validated != null) {
            html += '<p>Copybooks validated: ' + copybook.copybooks_validated + '</p>';
        }
        if (copybook.fields_validated != null) {
            html += '<p>Fields validated: ' + copybook.fields_validated + '</p>';
        }
        html += '</div>';

        // CALL-LINKAGE matching
        var linkage = validation.call_linkage_matching || {};
        html += '<div class="validation-card">';
        html += '<h4>CALL-LINKAGE Matching</h4>';
        if (linkage.matched != null) {
            html += '<p>Matched: <strong>' + linkage.matched + '</strong></p>';
        }
        if (linkage.unmatched != null) {
            html += '<p>Unmatched: <strong>' + linkage.unmatched + '</strong></p>';
        }
        html += '</div>';

        html += '</div>';
        semContent.innerHTML = html;
    }
}

// ============================================================
// Task 11: populateProgramTable() with sorting and pagination
// ============================================================

function populateProgramTable(data) {
    var metrics = data.per_program_metrics;

    if (!metrics || metrics.length === 0) {
        var tbody = document.getElementById('program-metrics-body');
        if (tbody) tbody.innerHTML = '<tr><td colspan="11" class="no-data-placeholder">No data available</td></tr>';
        var pagination = document.getElementById('pagination-controls');
        if (pagination) pagination.style.display = 'none';
        return;
    }

    // Store in module-level variable
    allProgramMetrics = metrics.slice();
    unfilteredProgramMetrics = metrics.slice();
    currentPage = 1;
    currentSortColumn = null;
    currentSortDirection = 'asc';
    activeDrillDown = null;

    renderProgramTable();
    setupSortHandlers();
    setupPaginationHandlers();
}

function renderProgramTable() {
    var tbody = document.getElementById('program-metrics-body');
    if (!tbody) return;

    var totalPages = Math.ceil(allProgramMetrics.length / pageSize);
    if (currentPage > totalPages) currentPage = totalPages;
    if (currentPage < 1) currentPage = 1;

    var start = (currentPage - 1) * pageSize;
    var end = Math.min(start + pageSize, allProgramMetrics.length);
    var pageData = allProgramMetrics.slice(start, end);

    var html = '';
    for (var i = 0; i < pageData.length; i++) {
        var prog = pageData[i];
        var complexityClass = getComplexityClass(prog.complexity);
        html += '<tr>';
        html += '<td>' + escapeHtml(prog.program_name || '') + '</td>';
        html += '<td>' + (prog.lines_of_code || 0).toLocaleString() + '</td>';
        html += '<td>' + (prog.cyclomatic_complexity != null ? prog.cyclomatic_complexity : '--') + '</td>';
        html += '<td>' + (prog.equivalic_score != null ? prog.equivalic_score.toFixed(1) : '--') + '</td>';
        html += '<td>' + escapeHtml(prog.tshirt_size || '--') + '</td>';
        html += '<td><span class="' + complexityClass + '">' + escapeHtml(prog.complexity || '--') + '</span></td>';
        html += '<td>' + escapeHtml(prog.execution_environment || '--') + '</td>';
        html += '<td>' + escapeHtml(prog.data_access_pattern || '--') + '</td>';
        html += '<td>' + (prog.sql_statement_count || 0) + '</td>';
        html += '<td>' + (prog.file_operation_count || 0) + '</td>';
        html += '<td>' + (prog.dependency_count || 0) + '</td>';
        html += '</tr>';
    }
    tbody.innerHTML = html;

    // Update pagination
    updatePagination();
}

function getComplexityClass(level) {
    if (!level) return '';
    var upper = String(level).toUpperCase();
    if (upper === 'LOW') return 'complexity-low';
    if (upper === 'MEDIUM') return 'complexity-medium';
    if (upper === 'HIGH') return 'complexity-high';
    return '';
}

function updatePagination() {
    var totalPages = Math.ceil(allProgramMetrics.length / pageSize);
    if (totalPages < 1) totalPages = 1;

    var indicator = document.getElementById('page-indicator');
    if (indicator) indicator.textContent = 'Page ' + currentPage + ' of ' + totalPages;

    var prevBtn = document.getElementById('prev-page-btn');
    if (prevBtn) prevBtn.disabled = (currentPage <= 1);

    var nextBtn = document.getElementById('next-page-btn');
    if (nextBtn) nextBtn.disabled = (currentPage >= totalPages);

    var pagination = document.getElementById('pagination-controls');
    if (pagination) pagination.style.display = allProgramMetrics.length > pageSize ? 'flex' : 'none';
}

function setupPaginationHandlers() {
    var prevBtn = document.getElementById('prev-page-btn');
    if (prevBtn) {
        prevBtn.onclick = function() {
            if (currentPage > 1) {
                currentPage--;
                renderProgramTable();
            }
        };
    }

    var nextBtn = document.getElementById('next-page-btn');
    if (nextBtn) {
        nextBtn.onclick = function() {
            var totalPages = Math.ceil(allProgramMetrics.length / pageSize);
            if (currentPage < totalPages) {
                currentPage++;
                renderProgramTable();
            }
        };
    }
}

function setupSortHandlers() {
    var headers = document.querySelectorAll('.sortable');
    for (var i = 0; i < headers.length; i++) {
        (function(header) {
            header.style.cursor = 'pointer';
            header.onclick = function() {
                var column = header.getAttribute('data-column');
                if (currentSortColumn === column) {
                    currentSortDirection = currentSortDirection === 'asc' ? 'desc' : 'asc';
                } else {
                    currentSortColumn = column;
                    currentSortDirection = 'asc';
                }
                sortTable(column, currentSortDirection);

                // Update sort indicators
                var allHeaders = document.querySelectorAll('.sortable');
                for (var j = 0; j < allHeaders.length; j++) {
                    var ind = allHeaders[j].querySelector('.sort-indicator');
                    if (ind) ind.textContent = '⇅';
                    allHeaders[j].setAttribute('data-sort', 'none');
                }
                var indicator = header.querySelector('.sort-indicator');
                if (indicator) indicator.textContent = currentSortDirection === 'asc' ? '▲' : '▼';
                header.setAttribute('data-sort', currentSortDirection);
            };
        })(headers[i]);
    }
}

function sortTable(column, direction) {
    var numericColumns = ['lines_of_code', 'cyclomatic_complexity', 'sql_statement_count', 'file_operation_count', 'dependency_count', 'equivalic_score'];
    var isNumeric = numericColumns.indexOf(column) !== -1;

    allProgramMetrics.sort(function(a, b) {
        var valA = a[column];
        var valB = b[column];

        if (valA == null) valA = isNumeric ? 0 : '';
        if (valB == null) valB = isNumeric ? 0 : '';

        if (isNumeric) {
            valA = Number(valA) || 0;
            valB = Number(valB) || 0;
        } else {
            valA = String(valA).toLowerCase();
            valB = String(valB).toLowerCase();
        }

        var result = 0;
        if (valA < valB) result = -1;
        else if (valA > valB) result = 1;

        return direction === 'desc' ? -result : result;
    });

    currentPage = 1;
    renderProgramTable();
}


// ============================================================
// Equivalic Validation Framework
// ============================================================

function loadValidationFramework() {
    var urlParams = new URLSearchParams(window.location.search);
    var projectId = urlParams.get('project');
    if (!projectId) return;

    var sessionHeaders = getSessionHeaders();
    var sessionId = sessionHeaders['X-Session-ID'];
    if (!sessionId) return;

    var url = API_BASE + '/' + encodeURIComponent(projectId) + '/risk-assessment/validation-framework';
    fetch(url, {
        method: 'GET',
        headers: { 'X-Session-ID': sessionId },
        credentials: 'same-origin'
    })
    .then(function(response) {
        if (!response.ok) throw new Error('HTTP ' + response.status);
        return response.json();
    })
    .then(function(data) {
        if (data.success) {
            populateCurrentWeights(data.current_weights);
            populateABVariants(data.ab_test_variants, data.current_weights);
            populateScoreBreakdown(data.score_breakdown);
        }
    })
    .catch(function() {
        var section = document.getElementById('validation-framework');
        if (section) {
            var layout = section.querySelector('.vf-layout');
            if (layout) layout.innerHTML = '<p class="no-data-placeholder">Unable to load validation framework data</p>';
        }
    });
}

function populateCurrentWeights(weights) {
    var container = document.getElementById('current-weights');
    if (!container || !weights) return;

    var labels = {
        cyclomatic: 'Cyclomatic',
        halstead: 'Halstead',
        heuristic: 'Heuristic',
        anti_pattern_penalty: 'Anti-Pattern'
    };

    var html = '';
    var keys = Object.keys(weights);
    for (var i = 0; i < keys.length; i++) {
        var key = keys[i];
        var pct = Math.round(weights[key] * 100);
        html += '<div class="weight-item">';
        html += '<span class="weight-label">' + escapeHtml(labels[key] || key) + '</span>';
        html += '<div class="weight-bar-container">';
        html += '<div class="weight-bar" style="width: ' + pct + '%">';
        html += '<span class="weight-value">' + pct + '%</span>';
        html += '</div></div></div>';
    }
    container.innerHTML = html;
}

function populateABVariants(variants, currentWeights) {
    var container = document.getElementById('ab-variants');
    if (!container || !variants) return;

    var html = '';
    var variantKeys = Object.keys(variants);
    for (var i = 0; i < variantKeys.length; i++) {
        var name = variantKeys[i];
        var v = variants[name];
        var isActive = _isActiveVariant(v, currentWeights);

        html += '<div class="variant-card">';
        html += '<div class="variant-header">';
        html += '<span class="variant-name">' + escapeHtml(name.replace(/_/g, ' ')) + '</span>';
        if (isActive) html += '<span class="variant-active">ACTIVE</span>';
        html += '</div>';
        if (v.hypothesis) {
            html += '<div class="variant-hypothesis">' + escapeHtml(v.hypothesis) + '</div>';
        }
        html += '<div class="variant-weights">';
        var wKeys = Object.keys(v);
        for (var j = 0; j < wKeys.length; j++) {
            if (wKeys[j] === 'hypothesis') continue;
            html += '<span class="variant-weight-chip">' + escapeHtml(wKeys[j]) + ': ' + v[wKeys[j]] + '</span>';
        }
        html += '</div></div>';
    }
    container.innerHTML = html;
}

function _isActiveVariant(variant, currentWeights) {
    if (!currentWeights) return false;
    var match = true;
    if (variant.cyclomatic != null && Math.abs(variant.cyclomatic - (currentWeights.cyclomatic || 0)) > 0.01) match = false;
    if (variant.halstead != null && Math.abs(variant.halstead - (currentWeights.halstead || 0)) > 0.01) match = false;
    if (variant.heuristic != null && Math.abs(variant.heuristic - (currentWeights.heuristic || 0)) > 0.01) match = false;
    if (variant.anti_pattern != null && Math.abs(variant.anti_pattern - (currentWeights.anti_pattern_penalty || 0)) > 0.01) match = false;
    return match;
}

function populateScoreBreakdown(breakdown) {
    var tbody = document.getElementById('score-breakdown-body');
    if (!tbody) return;

    if (!breakdown || breakdown.length === 0) {
        tbody.innerHTML = '<tr><td colspan="9" class="no-data-placeholder">No data available</td></tr>';
        return;
    }

    var html = '';
    for (var i = 0; i < breakdown.length; i++) {
        var prog = breakdown[i];
        html += '<tr>';
        html += '<td>' + escapeHtml(prog.program_name || '') + '</td>';
        html += '<td>' + (prog.equivalic_score != null ? prog.equivalic_score.toFixed(1) : '--') + '</td>';
        html += '<td>' + escapeHtml(prog.tshirt_size || '--') + '</td>';
        html += '<td>' + (prog.cyclomatic_normalized != null ? prog.cyclomatic_normalized.toFixed(1) : '--') + '</td>';
        html += '<td>' + (prog.halstead_normalized != null ? prog.halstead_normalized.toFixed(1) : '--') + '</td>';
        html += '<td>' + (prog.heuristic_normalized != null ? prog.heuristic_normalized.toFixed(1) : '--') + '</td>';
        html += '<td>' + (prog.anti_pattern_penalty != null ? prog.anti_pattern_penalty.toFixed(1) : '--') + '</td>';
        html += '<td>' + (prog.maintainability_index != null ? prog.maintainability_index.toFixed(1) : '--') + '</td>';
        html += '<td>' + (prog.cics_db2_hybrid ? '<span class="hybrid-yes">HYBRID ×' + prog.hybrid_multiplier.toFixed(2) + '</span>' : '<span class="hybrid-no">—</span>') + '</td>';
        html += '</tr>';
    }
    tbody.innerHTML = html;
}


// ============================================================
// Gap #6: Assessment Trending Visualization
// ============================================================

function populateTrending(data) {
    var history = data.assessment_history || [];
    var section = document.getElementById('trending-section');

    if (!section) return;

    if (history.length < 2) {
        var content = section.querySelector('.trending-content');
        if (content) content.innerHTML = '<p class="no-data-placeholder">Trending requires at least 2 assessment snapshots. Re-run the assessment later to see trends.</p>';
        return;
    }

    // Build trending line chart
    var labels = [];
    var scores = [];
    var highComplexity = [];
    var circularDeps = [];

    for (var i = 0; i < history.length; i++) {
        var snap = history[i];
        var ts = snap.timestamp || '';
        // Format timestamp to short date
        var dateLabel = ts.substring(0, 10);
        labels.push(dateLabel);
        scores.push(snap.quality_score != null ? snap.quality_score : null);
        highComplexity.push(snap.high_complexity_count != null ? snap.high_complexity_count : 0);
        circularDeps.push(snap.circular_deps_count != null ? snap.circular_deps_count : 0);
    }

    var canvas = document.getElementById('trending-chart');
    if (canvas) {
        var ctx = canvas.getContext('2d');
        new Chart(ctx, {
            type: 'line',
            data: {
                labels: labels,
                datasets: [
                    {
                        label: 'Quality Score',
                        data: scores,
                        borderColor: '#6366f1',
                        backgroundColor: 'rgba(99, 102, 241, 0.1)',
                        fill: true,
                        tension: 0.3,
                        yAxisID: 'y'
                    },
                    {
                        label: 'High Complexity',
                        data: highComplexity,
                        borderColor: '#ef4444',
                        backgroundColor: 'transparent',
                        borderDash: [5, 5],
                        tension: 0.3,
                        yAxisID: 'y1'
                    },
                    {
                        label: 'Circular Deps',
                        data: circularDeps,
                        borderColor: '#f59e0b',
                        backgroundColor: 'transparent',
                        borderDash: [3, 3],
                        tension: 0.3,
                        yAxisID: 'y1'
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: true,
                interaction: { mode: 'index', intersect: false },
                plugins: { legend: { position: 'bottom' } },
                scales: {
                    y: {
                        type: 'linear',
                        position: 'left',
                        title: { display: true, text: 'Quality Score' },
                        min: 0,
                        max: 100
                    },
                    y1: {
                        type: 'linear',
                        position: 'right',
                        title: { display: true, text: 'Count' },
                        min: 0,
                        grid: { drawOnChartArea: false }
                    }
                }
            }
        });
    }

    // Comparison card: latest vs previous
    var latest = history[history.length - 1];
    var previous = history[history.length - 2];
    var compContainer = document.getElementById('trending-comparison');
    if (compContainer && latest && previous) {
        var scoreDelta = (latest.quality_score || 0) - (previous.quality_score || 0);
        var complexDelta = (latest.high_complexity_count || 0) - (previous.high_complexity_count || 0);
        var circDelta = (latest.circular_deps_count || 0) - (previous.circular_deps_count || 0);
        var deadDelta = (latest.dead_code_pct || 0) - (previous.dead_code_pct || 0);

        var html = '<div class="comparison-card">';
        html += '<h3>Latest vs Previous</h3>';
        html += '<div class="comparison-grid">';
        html += _trendingDeltaItem('Quality Score', scoreDelta, true);
        html += _trendingDeltaItem('High Complexity', complexDelta, false);
        html += _trendingDeltaItem('Circular Deps', circDelta, false);
        html += _trendingDeltaItem('Dead Code %', deadDelta, false);
        html += '</div></div>';
        compContainer.innerHTML = html;
    }
}

function _trendingDeltaItem(label, delta, higherIsGood) {
    var sign = delta > 0 ? '+' : '';
    var cls = '';
    if (delta !== 0) {
        var improved = higherIsGood ? delta > 0 : delta < 0;
        cls = improved ? 'delta-good' : 'delta-bad';
    }
    var displayVal = typeof delta === 'number' ? (Number.isInteger(delta) ? delta : delta.toFixed(1)) : delta;
    return '<div class="comparison-item">' +
        '<span class="comparison-label">' + label + '</span>' +
        '<span class="comparison-delta ' + cls + '">' + sign + displayVal + '</span>' +
        '</div>';
}

// ============================================================
// Gap #5: Drill-Down from Overview Cards
// ============================================================

function drillDown(filterType) {
    if (!cachedRiskData) return;

    var risk = cachedRiskData.risk_mitigation || {};
    var filtered = [];

    if (filterType === 'high_complexity') {
        filtered = unfilteredProgramMetrics.filter(function(p) {
            return String(p.complexity || '').toUpperCase() === 'HIGH';
        });
    } else if (filterType === 'cics') {
        filtered = unfilteredProgramMetrics.filter(function(p) {
            return String(p.execution_environment || '').toUpperCase().indexOf('CICS') !== -1;
        });
    } else if (filterType === 'dead_code') {
        var deadPrograms = risk.dead_programs || [];
        var deadSet = {};
        for (var i = 0; i < deadPrograms.length; i++) {
            deadSet[String(deadPrograms[i]).toUpperCase()] = true;
        }
        filtered = unfilteredProgramMetrics.filter(function(p) {
            return deadSet[String(p.program_name || '').toUpperCase()];
        });
    } else if (filterType === 'missing_deps') {
        var depsList = risk.missing_deps_list || [];
        var referencedPrograms = {};
        for (var i = 0; i < depsList.length; i++) {
            var refs = depsList[i].referenced_by || [];
            for (var j = 0; j < refs.length; j++) {
                referencedPrograms[String(refs[j]).toUpperCase()] = true;
            }
        }
        filtered = unfilteredProgramMetrics.filter(function(p) {
            return referencedPrograms[String(p.program_name || '').toUpperCase()];
        });
    }

    activeDrillDown = filterType;
    allProgramMetrics = filtered;
    currentPage = 1;
    renderProgramTable();

    // Show filter indicator
    var indicator = document.getElementById('filter-indicator');
    var filterLabel = document.getElementById('filter-label');
    if (indicator) indicator.style.display = 'flex';

    var labelMap = {
        high_complexity: 'High Complexity Programs',
        cics: 'CICS Programs',
        dead_code: 'Dead Code Programs',
        missing_deps: 'Programs with Missing Dependencies'
    };
    if (filterLabel) filterLabel.textContent = 'Showing: ' + (labelMap[filterType] || filterType) + ' (' + filtered.length + ')';

    // Scroll to program table
    var tableSection = document.getElementById('program-table');
    if (tableSection) tableSection.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function clearDrillDown() {
    activeDrillDown = null;
    allProgramMetrics = unfilteredProgramMetrics.slice();
    currentPage = 1;
    renderProgramTable();

    var indicator = document.getElementById('filter-indicator');
    if (indicator) indicator.style.display = 'none';
}

// ============================================================
// Gap #3: CSV Export
// ============================================================

function exportTableCSV() {
    var data = allProgramMetrics;
    if (!data || data.length === 0) return;

    var columns = [
        { key: 'program_name', label: 'Program Name' },
        { key: 'lines_of_code', label: 'LOC' },
        { key: 'cyclomatic_complexity', label: 'Cyclomatic Complexity' },
        { key: 'equivalic_score', label: 'Equivalic Score' },
        { key: 'tshirt_size', label: 'T-Shirt Size' },
        { key: 'complexity', label: 'Complexity' },
        { key: 'execution_environment', label: 'Execution Environment' },
        { key: 'data_access_pattern', label: 'Data Access Pattern' },
        { key: 'sql_statement_count', label: 'SQL Count' },
        { key: 'file_operation_count', label: 'File Ops' },
        { key: 'dependency_count', label: 'Dependency Count' }
    ];

    _downloadCSV(data, columns, 'risk_assessment_programs.csv');
}

function exportScoreBreakdownCSV() {
    var tbody = document.getElementById('score-breakdown-body');
    if (!tbody) return;

    var rows = tbody.querySelectorAll('tr');
    if (rows.length === 0) return;

    var headers = ['Program', 'Equivalic', 'T-Shirt', 'Cyclomatic (norm)', 'Halstead (norm)', 'Heuristic (norm)', 'Anti-Pattern', 'MI', 'Hybrid'];
    var csvLines = [headers.join(',')];

    for (var i = 0; i < rows.length; i++) {
        var cells = rows[i].querySelectorAll('td');
        var rowData = [];
        for (var j = 0; j < cells.length; j++) {
            var text = (cells[j].textContent || '').trim();
            // Escape commas and quotes
            if (text.indexOf(',') !== -1 || text.indexOf('"') !== -1) {
                text = '"' + text.replace(/"/g, '""') + '"';
            }
            rowData.push(text);
        }
        csvLines.push(rowData.join(','));
    }

    _triggerDownload(csvLines.join('\n'), 'score_breakdown.csv');
}

function _downloadCSV(data, columns, filename) {
    var headerRow = columns.map(function(c) { return c.label; }).join(',');
    var csvLines = [headerRow];

    for (var i = 0; i < data.length; i++) {
        var row = [];
        for (var j = 0; j < columns.length; j++) {
            var val = data[i][columns[j].key];
            if (val == null) val = '';
            var str = String(val);
            if (str.indexOf(',') !== -1 || str.indexOf('"') !== -1) {
                str = '"' + str.replace(/"/g, '""') + '"';
            }
            row.push(str);
        }
        csvLines.push(row.join(','));
    }

    _triggerDownload(csvLines.join('\n'), filename);
}

function _triggerDownload(csvContent, filename) {
    var blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    var url = URL.createObjectURL(blob);
    var link = document.createElement('a');
    link.setAttribute('href', url);
    link.setAttribute('download', filename);
    link.style.display = 'none';
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
}

// ============================================================
// Plan Conversion Navigation
// ============================================================

function navigateToPlanConversion() {
    var urlParams = new URLSearchParams(window.location.search);
    var projectId = urlParams.get('project');
    if (projectId) {
        window.location.href = '/static/plan-conversion.html?project=' + encodeURIComponent(projectId);
    } else {
        alert('No project selected. Please select a project first.');
    }
}
