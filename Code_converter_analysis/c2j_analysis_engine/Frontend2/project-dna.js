/**
 * Project DNA Dashboard JavaScript
 * Loads and displays executive summary with business metrics
 */

// Get project ID from URL
const urlParams = new URLSearchParams(window.location.search);
const projectId = urlParams.get('project');

if (!projectId) {
    alert('No project ID specified');
    window.location.href = 'app.html';
}

// API base URL (relative so same-origin and session is sent)
const API_BASE = (typeof window !== 'undefined' && window.location && window.location.origin)
    ? window.location.origin + '/api/v1/cobol'
    : '/api/v1/cobol';

// Update navigation links with project context
function updateNavigationLinks() {
    const urlParams = new URLSearchParams(window.location.search);
    const projectId = urlParams.get('project');
    
    if (projectId) {
        // Update Code Wiki link
        const codeWikiLink = document.querySelector('a[href="/static/index.html"]');
        if (codeWikiLink) {
            codeWikiLink.href = `/static/index.html?project=${projectId}&page=analytics`;
        }
        
        // Update Conversion Status link
        const conversionLink = document.querySelector('a[href="/static/conversion-status.html"]');
        if (conversionLink) {
            conversionLink.href = `/static/conversion-status.html?project=${projectId}`;
        }
    }
}

// Get session header for API calls (standalone page)
function getSessionHeaders() {
    const headers = {};
    try {
        const sessionId = localStorage.getItem('shiftscripts_session_id');
        if (sessionId) headers['X-Session-ID'] = sessionId;
    } catch (e) {}
    return headers;
}

// Load Project DNA data (requires session)
async function loadProjectDNA() {
    var sessionHeaders = getSessionHeaders();
    var sessionId = sessionHeaders['X-Session-ID'];
    if (!sessionId) {
        window.location.href = '/?redirect=' + encodeURIComponent('/static/project-dna.html?project=' + (projectId || ''));
        return;
    }
    try {
        var url = API_BASE + '/' + encodeURIComponent(projectId) + '/project-dna';
        var response = await fetch(url, {
            method: 'GET',
            headers: { 'X-Session-ID': sessionId },
            credentials: 'same-origin'
        });
        var status = Number(response.status);
        if (status === 401) {
            try { localStorage.removeItem('shiftscripts_session_id'); } catch (e) {}
            window.location.href = '/?redirect=' + encodeURIComponent('/static/project-dna.html?project=' + (projectId || ''));
            return;
        }
        if (!response.ok) {
            throw new Error('HTTP error! status: ' + response.status);
        }
        
        var data = await response.json();
        
        if (!data.success) {
            throw new Error(data.error || 'Failed to load Project DNA');
        }
        
        populateHeroMetrics(data.hero_metrics);
        populateSystemAnatomy(data.system_anatomy);
        populateDependencyGraph(data.dependency_graph);
        populateBusinessImpact(data.business_impact);
        
        document.getElementById('project-name').textContent = data.project_name;
        document.getElementById('generated-at').textContent = new Date(data.generated_at).toLocaleString();
        
    } catch (error) {
        if (error && error.message && error.message.indexOf('401') !== -1) {
            try { localStorage.removeItem('shiftscripts_session_id'); } catch (e) {}
            window.location.href = '/?redirect=' + encodeURIComponent('/static/project-dna.html?project=' + (projectId || ''));
            return;
        }
        console.error('Error loading Project DNA:', error);
        alert('Failed to load Project DNA: ' + (error.message || String(error)));
    }
}

// Populate Hero Metrics (6 cards)
function populateHeroMetrics(metrics) {
    try {
        // Total Programs
        document.getElementById('total-programs').textContent = metrics.total_programs;
        const progBreakdown = metrics.program_breakdown || {};
        document.getElementById('program-breakdown').textContent = 
            `${progBreakdown.batch || 0} Batch • ${progBreakdown.cics || 0} CICS • ${progBreakdown.mixed || 0} Mixed`;
        
        // Total LOC
        document.getElementById('total-loc').textContent = (metrics.total_loc || 0).toLocaleString();
        document.getElementById('loc-breakdown').textContent = 
            `${metrics.active_loc_pct || 0}% Active • ${metrics.dead_code_pct || 0}% Dead`;
        
        // Complexity Score
        document.getElementById('complexity-score').textContent = metrics.complexity_score != null ? metrics.complexity_score : 0;
        const compDist = metrics.complexity_distribution || {};
        document.getElementById('complexity-breakdown').textContent = 
            `${compDist.low || 0} Low • ${compDist.medium || 0} Med • ${compDist.high || 0} High`;
        
        // Copybooks
        const copybookCount = metrics.copybook_count || 0;
        document.getElementById('copybook-count').textContent = copybookCount;
        document.getElementById('copybook-breakdown').textContent = 
            copybookCount === 1 ? '1 shared data definition' : `${copybookCount} shared data definitions`;
        
        // BMS Maps
        const bmsCount = metrics.bms_count || 0;
        document.getElementById('bms-count').textContent = bmsCount;
        document.getElementById('bms-breakdown').textContent = 
            bmsCount === 1 ? '1 screen layout' : `${bmsCount} screen layouts`;
        
        // JCL Scripts
        const jclCount = metrics.jcl_count || 0;
        document.getElementById('jcl-count').textContent = jclCount;
        document.getElementById('jcl-breakdown').textContent = 
            jclCount === 1 ? '1 job definition' : `${jclCount} job definitions`;
    } catch (err) {
        console.error('Error populating hero metrics:', err, 'metrics:', metrics);
    }
}

// Populate System Anatomy (4 charts including All Files Breakdown)
function populateSystemAnatomy(anatomy) {
    // All Files Breakdown Pie Chart (DYNAMIC - based on actual file extensions)
    const fileBreakdown = anatomy.file_breakdown || {};
    
    // Convert file breakdown object to arrays for chart
    const fileExtensions = Object.keys(fileBreakdown);
    const fileCounts = Object.values(fileBreakdown);
    
    // Generate colors dynamically based on number of file types
    const colors = generateColors(fileExtensions.length);
    
    // Format labels to show extension in uppercase (e.g., .cbl → CBL, .jcl → JCL)
    const labels = fileExtensions.map(ext => ext.toUpperCase());
    
    if (fileExtensions.length > 0) {
        createPieChart('all-files-breakdown-chart', labels, fileCounts, colors);
    } else {
        // Fallback: Show "No files" message
        const canvas = document.getElementById('all-files-breakdown-chart');
        const ctx = canvas.getContext('2d');
        ctx.font = '16px Arial';
        ctx.fillStyle = '#6b7280';
        ctx.textAlign = 'center';
        ctx.fillText('No files found', canvas.width / 2, canvas.height / 2);
    }
    
    // Program Breakdown Pie Chart
    createPieChart('program-breakdown-chart', 
        ['Batch', 'CICS', 'IMS', 'Mixed'],
        [
            anatomy.program_breakdown.batch,
            anatomy.program_breakdown.cics,
            anatomy.program_breakdown.ims || 0,
            anatomy.program_breakdown.mixed
        ],
        ['#3b82f6', '#8b5cf6', '#10b981', '#f59e0b']
    );
    
    // Complexity Distribution Bar Chart
    createBarChart('complexity-chart',
        ['Low', 'Medium', 'High'],
        [
            anatomy.complexity_distribution.low,
            anatomy.complexity_distribution.medium,
            anatomy.complexity_distribution.high
        ],
        ['#10b981', '#f59e0b', '#ef4444']
    );
    
    // Data Access Patterns Pie Chart
    createPieChart('data-access-chart',
        ['SQL Heavy', 'File Heavy', 'Mixed', 'None'],
        [
            anatomy.data_access_patterns.sql_heavy,
            anatomy.data_access_patterns.file_heavy,
            anatomy.data_access_patterns.mixed,
            anatomy.data_access_patterns.none
        ],
        ['#3b82f6', '#8b5cf6', '#f59e0b', '#6b7280']
    );
}

// Generate colors dynamically for file breakdown chart
function generateColors(count) {
    const baseColors = [
        '#3b82f6', // Blue
        '#8b5cf6', // Purple
        '#f59e0b', // Orange
        '#10b981', // Green
        '#ef4444', // Red
        '#06b6d4', // Cyan
        '#ec4899', // Pink
        '#f97316', // Deep Orange
        '#14b8a6', // Teal
        '#a855f7', // Violet
        '#84cc16', // Lime
        '#f43f5e', // Rose
        '#6366f1', // Indigo
        '#eab308', // Yellow
        '#6b7280'  // Gray
    ];
    
    // If we need more colors than we have, generate them
    if (count <= baseColors.length) {
        return baseColors.slice(0, count);
    }
    
    // Generate additional colors using HSL
    const colors = [...baseColors];
    for (let i = baseColors.length; i < count; i++) {
        const hue = (i * 137.5) % 360; // Golden angle for good distribution
        colors.push(`hsl(${hue}, 70%, 60%)`);
    }
    
    return colors;
}


// Populate Dependency Graph (D3.js visualization with interactive highlighting and zoom)
function populateDependencyGraph(graph) {
    const width = 1000;
    const height = 800;
    
    // Clear any existing SVG
    d3.select('#dependency-viz').selectAll('*').remove();
    
    const svg = d3.select('#dependency-viz')
        .append('svg')
        .attr('width', width)
        .attr('height', height)
        .style('background', '#f9fafb');
    
    // Add click handler to SVG background to reset highlighting
    svg.on('click', function(event) {
        // Only reset if clicking on the SVG background (not on nodes)
        if (event.target === this || event.target.tagName === 'svg') {
            resetGraphHighlight();
        }
    });
    
    // Create a group for zoom/pan
    const g = svg.append('g');
    
    // Add click handler to the zoom group as well
    g.on('click', function(event) {
        // Only reset if clicking on empty space (not on nodes/edges/labels)
        if (event.target === this) {
            resetGraphHighlight();
        }
    });
    
    // Define zoom behavior
    const zoom = d3.zoom()
        .scaleExtent([0.1, 4])  // Min and max zoom levels
        .on('zoom', (event) => {
            g.attr('transform', event.transform);
            window.currentZoomTransform = event.transform;
        });
    
    svg.call(zoom);
    
    // Initialize zoom transform
    window.currentZoomTransform = d3.zoomIdentity;
    
    // Define color scheme
    const colors = {
        'program': '#3b82f6',    // Blue
        'copybook': '#8b5cf6',   // Purple
        'jcl': '#f59e0b'         // Orange
    };
    
    // Add legend (outside zoom group)
    const legend = svg.append('g')
        .attr('transform', 'translate(20, 20)');
    
    const legendData = [
        { type: 'program', label: 'Programs', color: colors.program },
        { type: 'copybook', label: 'Copybooks', color: colors.copybook },
        { type: 'jcl', label: 'JCL Scripts', color: colors.jcl }
    ];
    
    legendData.forEach((item, i) => {
        const legendRow = legend.append('g')
            .attr('transform', `translate(0, ${i * 25})`);
        
        legendRow.append('circle')
            .attr('r', 6)
            .attr('fill', item.color);
        
        legendRow.append('text')
            .attr('x', 15)
            .attr('y', 5)
            .attr('font-size', 12)
            .attr('font-weight', 500)
            .text(item.label);
    });
    
    // Create force simulation
    const simulation = d3.forceSimulation(graph.nodes)
        .force('link', d3.forceLink(graph.edges).id(d => d.id).distance(80))
        .force('charge', d3.forceManyBody().strength(-150))
        .force('center', d3.forceCenter(width / 2, height / 2))
        .force('collision', d3.forceCollide().radius(30));
    
    // Draw edges (in zoom group)
    const link = g.append('g')
        .selectAll('line')
        .data(graph.edges)
        .enter().append('line')
        .attr('class', 'graph-edge')
        .attr('stroke', '#cbd5e1')
        .attr('stroke-width', 2)
        .attr('stroke-opacity', 0.6);
    
    // Draw nodes (in zoom group)
    const node = g.append('g')
        .selectAll('circle')
        .data(graph.nodes)
        .enter().append('circle')
        .attr('class', 'graph-node')
        .attr('r', 12)
        .attr('fill', d => colors[d.type] || '#6b7280')
        .attr('stroke', '#fff')
        .attr('stroke-width', 2)
        .style('cursor', 'pointer')
        .call(d3.drag()
            .on('start', dragstarted)
            .on('drag', dragged)
            .on('end', dragended))
        .on('mouseover', function(event, d) {
            d3.select(this)
                .attr('r', 16)
                .attr('stroke-width', 3);
        })
        .on('mouseout', function(event, d) {
            if (!d3.select(this).classed('node-highlighted')) {
                d3.select(this)
                    .attr('r', 12)
                    .attr('stroke-width', 2);
            }
        })
        .on('click', function(event, d) {
            event.stopPropagation();  // Prevent event from bubbling to background
            highlightConnections(d, graph.edges);
        });
    
    // Add labels (in zoom group)
    const label = g.append('g')
        .selectAll('text')
        .data(graph.nodes)
        .enter().append('text')
        .attr('class', 'graph-label')
        .text(d => d.label || d.id)
        .attr('font-size', 13)
        .attr('font-weight', 600)
        .attr('fill', '#1f2937')
        .attr('dx', 16)
        .attr('dy', 5)
        .style('pointer-events', 'none');
    
    // Update positions on tick
    simulation.on('tick', () => {
        link
            .attr('x1', d => d.source.x)
            .attr('y1', d => d.source.y)
            .attr('x2', d => d.target.x)
            .attr('y2', d => d.target.y);
        
        node
            .attr('cx', d => d.x)
            .attr('cy', d => d.y);
        
        label
            .attr('x', d => d.x)
            .attr('y', d => d.y);
    });

    // Zoom-to-fit after simulation settles
    simulation.on('end', () => {
        var xs = graph.nodes.map(d => d.x);
        var ys = graph.nodes.map(d => d.y);
        var minX = Math.min.apply(null, xs) - 40;
        var maxX = Math.max.apply(null, xs) + 100;
        var minY = Math.min.apply(null, ys) - 40;
        var maxY = Math.max.apply(null, ys) + 40;
        var graphW = maxX - minX || 1;
        var graphH = maxY - minY || 1;
        var scale = Math.min(width / graphW, height / graphH, 1.5) * 0.9;
        var tx = (width - graphW * scale) / 2 - minX * scale;
        var ty = (height - graphH * scale) / 2 - minY * scale;
        var t = d3.zoomIdentity.translate(tx, ty).scale(scale);
        svg.transition().duration(750).call(zoom.transform, t);
    });
    
    // Drag functions
    function dragstarted(event, d) {
        if (!event.active) simulation.alphaTarget(0.3).restart();
        d.fx = d.x;
        d.fy = d.y;
    }
    
    function dragged(event, d) {
        d.fx = event.x;
        d.fy = event.y;
    }
    
    function dragended(event, d) {
        if (!event.active) simulation.alphaTarget(0);
        d.fx = null;
        d.fy = null;
    }
    
    // Highlight connections function
    function highlightConnections(selectedNode, edges) {
        // Check if already highlighted - if so, reset
        const isHighlighted = d3.select('.node-highlighted').size() > 0;
        
        if (isHighlighted) {
            resetGraphHighlight();
            return;
        }
        
        // Find connected nodes
        const connectedNodeIds = new Set();
        connectedNodeIds.add(selectedNode.id);
        
        const connectedEdges = edges.filter(edge => {
            if (edge.source.id === selectedNode.id || edge.target.id === selectedNode.id) {
                connectedNodeIds.add(edge.source.id);
                connectedNodeIds.add(edge.target.id);
                return true;
            }
            return false;
        });
        
        // Dim all nodes and edges first
        node.classed('node-dimmed', true);
        link.classed('edge-dimmed', true);
        label.style('opacity', 0.2);
        
        // Highlight connected nodes
        node.filter(d => connectedNodeIds.has(d.id))
            .classed('node-dimmed', false)
            .classed('node-highlighted', d => d.id === selectedNode.id)
            .attr('r', d => d.id === selectedNode.id ? 16 : 12)
            .attr('stroke-width', d => d.id === selectedNode.id ? 4 : 2);
        
        // Highlight connected edges
        link.filter(d => 
            (d.source.id === selectedNode.id || d.target.id === selectedNode.id)
        )
            .classed('edge-dimmed', false)
            .classed('edge-highlighted', true);
        
        // Highlight connected labels
        label.filter(d => connectedNodeIds.has(d.id))
            .style('opacity', 1)
            .style('font-weight', d => d.id === selectedNode.id ? 'bold' : 500);
    }
    
    // Store references for zoom and reset functions
    window.graphSvg = svg;
    window.graphZoom = zoom;
    window.graphSimulation = simulation;
}

// Zoom in function
function zoomIn() {
    const svg = window.graphSvg;
    const zoom = window.graphZoom;
    
    if (svg && zoom) {
        svg.transition()
            .duration(300)
            .call(zoom.scaleBy, 1.3);  // Zoom in by 30%
    }
}

// Zoom out function
function zoomOut() {
    const svg = window.graphSvg;
    const zoom = window.graphZoom;
    
    if (svg && zoom) {
        svg.transition()
            .duration(300)
            .call(zoom.scaleBy, 0.7);  // Zoom out by 30%
    }
}

// Scroll graph up
function scrollGraphUp() {
    const container = document.getElementById('dependency-viz-container');
    container.scrollBy({
        top: -150,
        behavior: 'smooth'
    });
}

// Scroll graph down
function scrollGraphDown() {
    const container = document.getElementById('dependency-viz-container');
    container.scrollBy({
        top: 150,
        behavior: 'smooth'
    });
}

// Reset graph highlighting only
function resetGraphHighlight() {
    d3.selectAll('.graph-node')
        .classed('node-highlighted', false)
        .classed('node-dimmed', false)
        .attr('r', 12)
        .attr('stroke-width', 2);
    
    d3.selectAll('.graph-edge')
        .classed('edge-highlighted', false)
        .classed('edge-dimmed', false);
    
    d3.selectAll('.graph-label')
        .style('opacity', 1)
        .style('font-weight', 500);
}

// Reset graph (zoom and highlighting)
function resetGraph() {
    // Reset highlighting
    resetGraphHighlight();
    
    // Reset zoom
    const svg = window.graphSvg;
    const zoom = window.graphZoom;
    
    if (svg && zoom) {
        svg.transition()
            .duration(500)
            .call(zoom.transform, d3.zoomIdentity);
    }
    
    // Reset scroll position
    const container = document.getElementById('dependency-viz-container');
    container.scrollTo({
        top: 0,
        behavior: 'smooth'
    });
}

// Populate Business Impact
function populateBusinessImpact(impact) {
    populateRiskMitigation(impact.risk_mitigation);
}




// Risk Mitigation
function populateRiskMitigation(risk) {
    const riskList = document.getElementById('risk-list');
    riskList.innerHTML = '';
    
    // Build dead code description with all components
    let deadCodeDesc = '';
    const deadCodeParts = [];
    
    if (risk.dead_programs && risk.dead_programs.length > 0) {
        deadCodeParts.push(`${risk.dead_programs.length} programs unused`);
    }
    
    if (risk.empty_files_count > 0) {
        deadCodeParts.push(`${risk.empty_files_count} empty/placeholder files`);
    }
    
    if (risk.orphaned_paragraphs_count > 0) {
        deadCodeParts.push(`${risk.orphaned_paragraphs_count} unused paragraphs`);
    }
    
    deadCodeDesc = deadCodeParts.length > 0 ? deadCodeParts.join(', ') : '0 programs unused';
    
    const risks = [
        {
            icon: '⚠️',
            title: `Dead Code: ${risk.dead_code_pct}%`,
            desc: deadCodeDesc,
            action: 'Action: Remove dead code to reduce scope'
        },
        {
            icon: '🔗',
            title: `Missing Dependencies: ${risk.missing_dependencies}`,
            desc: `${risk.missing_dependencies} programs call non-existent modules`,
            action: 'Action: Locate missing programs or stub'
        },
        {
            icon: '🎯',
            title: `High Complexity: ${risk.high_complexity_count} programs`,
            desc: `${((risk.high_complexity_count / (risk.high_complexity_count + 10)) * 100).toFixed(0)}% require expert review`,
            action: 'Action: Allocate senior resources'
        },
        {
            icon: '🌐',
            title: `CICS Programs: ${risk.cics_programs}`,
            desc: 'Online programs need REST API conversion',
            action: 'Action: Design API contracts first'
        }
    ];
    
    risks.forEach(risk => {
        const riskItem = document.createElement('div');
        riskItem.className = 'risk-item';
        riskItem.innerHTML = `
            <div class="risk-icon">${risk.icon}</div>
            <div class="risk-content">
                <div class="risk-title">${risk.title}</div>
                <div class="risk-desc">${risk.desc}</div>
                <div class="risk-action">${risk.action}</div>
            </div>
        `;
        riskList.appendChild(riskItem);
    });
}



// Chart creation helpers
function createPieChart(canvasId, labels, data, colors) {
    const ctx = document.getElementById(canvasId).getContext('2d');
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
    const ctx = document.getElementById(canvasId).getContext('2d');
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

// Navigate to Code Wiki (detailed analysis)
function navigateToCodeWiki() {
    // Get project ID from URL
    const urlParams = new URLSearchParams(window.location.search);
    const projectId = urlParams.get('project');
    
    if (projectId) {
        // Navigate to index.html with project context and page parameter
        window.location.href = `/static/index.html?project=${projectId}&page=analytics`;
    } else {
        // Navigate to index.html without project
        window.location.href = '/static/index.html';
    }
}

// Navigate to Project Summary (Code Wiki overview page)
function navigateToProjectSummary() {
    const projectId = urlParams.get('project') || new URLSearchParams(window.location.search).get('project');
    if (projectId) {
        window.location.href = `/static/index.html?project=${projectId}&page=project-summary`;
    } else {
        alert('No project ID found');
    }
}

// Navigate to Conversion Status
function navigateToConversionStatus() {
    const projectId = urlParams.get('project') || new URLSearchParams(window.location.search).get('project');
    if (projectId) {
        window.location.href = `/static/conversion-status.html?project=${projectId}`;
    } else {
        alert('No project ID found');
    }
}

// Navigate to Risk Assessment
function navigateToRiskAssessment() {
    const projectId = urlParams.get('project') || new URLSearchParams(window.location.search).get('project');
    if (projectId) {
        window.location.href = `/static/risk-assessment.html?project=${projectId}`;
    } else {
        alert('No project ID found');
    }
}

// Open Code Wiki with target architecture preview modal (deep link)
function navigateToTargetArchitecturePreview() {
    const pid = urlParams.get('project') || new URLSearchParams(window.location.search).get('project');
    if (pid) {
        window.location.href = `/static/index.html?project=${encodeURIComponent(pid)}&page=analytics&openTargetPreview=1`;
    } else {
        alert('No project ID found');
    }
}

// Open wave plan / conversion planning page
function navigateToPlanConversion() {
    const pid = urlParams.get('project') || new URLSearchParams(window.location.search).get('project');
    if (pid) {
        window.location.href = `/static/plan-conversion.html?project=${encodeURIComponent(pid)}`;
    } else {
        alert('No project ID found');
    }
}

// Load data on page load
window.addEventListener('DOMContentLoaded', () => {
    updateNavigationLinks();
    loadProjectDNA();
});
