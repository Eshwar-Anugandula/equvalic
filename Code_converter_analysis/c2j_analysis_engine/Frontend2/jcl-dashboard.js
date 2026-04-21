/**
 * JCL Dashboard Visualization
 * Phase 4: Project Overview Dashboard Integration
 * 
 * Provides JCL-specific tabs and visualizations
 */

// ============================================================================
// JCL DETAIL LOADING
// ============================================================================

/**
 * Load JCL details when a JCL file is clicked
 */
async function loadJCLDetails(jclName, projectId) {
    console.log('Loading JCL details for:', jclName, 'projectId:', projectId);
    
    try {
        // Update details panel title to the selected JCL name (not folder)
        const detailsTitle = document.getElementById('details-panel-title');
        if (detailsTitle) {
            detailsTitle.textContent = jclName && jclName !== 'jcl-folder' ? jclName : 'JCL';
        }

        // Show JCL tabs FIRST (before loading data)
        showJCLTabs();
        
        // Show loading state
        showJCLLoadingState();
        
        // Normalize JCL name: API expects name without .jcl for batch_* folder lookup
        const jclNameForApi = (jclName || '').replace(/\.jcl$/i, '');
        const headers = {};
        try {
            const sessionId = localStorage.getItem('shiftscripts_session_id');
            if (sessionId) headers['X-Session-ID'] = sessionId;
        } catch (e) {}
        const response = await fetch(`/api/v1/cobol/${projectId}/jcl/${encodeURIComponent(jclNameForApi)}/metadata`, { headers });
        
        if (response.status === 401) {
            if (typeof updateAuthButtons === 'function') updateAuthButtons();
        }
        if (!response.ok) {
            let message = response.statusText || 'Unknown error';
            try {
                const errBody = await response.json();
                if (errBody.detail) {
                    message = typeof errBody.detail === 'string' ? errBody.detail : JSON.stringify(errBody.detail);
                }
            } catch (_) { /* ignore */ }
            throw new Error(`Failed to load JCL metadata: ${message}`);
        }
        
        const jclData = await response.json();
        console.log('JCL data loaded:', jclData);
        
        // Store JCL data globally for other tabs
        window.currentJCLData = jclData;
        window.currentJCLName = jclName;
        
        // Render Overview tab (default)
        renderJCLOverview(jclData, jclName);
        
    } catch (error) {
        console.error('Error loading JCL details:', error);
        showJCLErrorState(error.message);
    }
}

/**
 * Show loading state while fetching JCL data
 */
function showJCLLoadingState() {
    // Try multiple possible containers
    const overviewContainer = document.getElementById('overview-view-container');
    const overviewContent = document.getElementById('overview-content');
    
    const loadingHTML = `
        <div class="details-placeholder">
            <div class="loading-spinner"></div>
            <p>Loading JCL metadata...</p>
        </div>
    `;
    
    if (overviewContent) {
        overviewContent.innerHTML = loadingHTML;
    } else if (overviewContainer) {
        overviewContainer.innerHTML = loadingHTML;
    }
    
    // Show overview container
    if (overviewContainer) {
        overviewContainer.style.display = 'block';
    }
}

/**
 * Show error state if JCL loading fails
 */
function showJCLErrorState(errorMessage) {
    const overviewContainer = document.getElementById('overview-view-container');
    const overviewContent = document.getElementById('overview-content');
    
    const errorHTML = `
        <div class="details-placeholder">
            <p style="color: #dc2626;">❌ ${errorMessage}</p>
            <button onclick="location.reload()" class="retry-button">Retry</button>
        </div>
    `;
    
    if (overviewContent) {
        overviewContent.innerHTML = errorHTML;
    } else if (overviewContainer) {
        overviewContainer.innerHTML = errorHTML;
    }
    
    // Show overview container
    if (overviewContainer) {
        overviewContainer.style.display = 'block';
    }
}

// ============================================================================
// JCL TAB STRUCTURE
// ============================================================================

/**
 * Show JCL-specific tabs (different from COBOL tabs)
 */
function showJCLTabs() {
    console.log('Showing JCL tabs');
    
    // Hide all existing view containers
    const viewContainers = [
        'summary-view-container',
        'overview-view-container',
        'sql-view-container',
        'tree-view-container',
        'mindmap-container',
        'graph-container',
        'variables-view-container',
        'json-view-container'
    ];
    
    viewContainers.forEach(id => {
        const container = document.getElementById(id);
        if (container) container.style.display = 'none';
    });
    
    // Update tab buttons to show JCL-specific tabs
    const viewToggle = document.getElementById('view-toggle');
    if (!viewToggle) {
        console.error('view-toggle element not found!');
        return;
    }
    
    viewToggle.innerHTML = `
        <button class="view-toggle-btn active" data-view="jcl-overview" onclick="switchJCLView('overview')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <rect x="3" y="3" width="7" height="7"></rect>
                <rect x="14" y="3" width="7" height="7"></rect>
                <rect x="3" y="14" width="7" height="7"></rect>
                <rect x="14" y="14" width="7" height="7"></rect>
            </svg>
            Overview
        </button>
        <button class="view-toggle-btn" data-view="jcl-orchestration" onclick="switchJCLView('orchestration')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <circle cx="12" cy="5" r="2"></circle>
                <circle cx="12" cy="12" r="2"></circle>
                <circle cx="12" cy="19" r="2"></circle>
                <line x1="12" y1="7" x2="12" y2="10"></line>
                <line x1="12" y1="14" x2="12" y2="17"></line>
            </svg>
            Orchestration
        </button>
        <button class="view-toggle-btn" data-view="jcl-datasets" onclick="switchJCLView('datasets')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"></path>
            </svg>
            Datasets
        </button>
        <button class="view-toggle-btn" data-view="jcl-dependencies" onclick="switchJCLView('dependencies')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <circle cx="12" cy="12" r="3"></circle>
                <path d="M12 1v6m0 6v6m8.66-15.66l-5.2 3m-6.92 4l-5.2 3m17.32 0l-5.2-3m-6.92-4l-5.2-3"></path>
            </svg>
            Dependencies
        </button>
        <button class="view-toggle-btn" data-view="jcl-source" onclick="switchJCLView('source')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <polyline points="16 18 22 12 16 6"></polyline>
                <polyline points="8 6 2 12 8 18"></polyline>
            </svg>
            Source
        </button>
        <button class="view-toggle-btn" data-view="jcl-json" onclick="switchJCLView('json')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
                <polyline points="14 2 14 8 20 8"></polyline>
                <line x1="12" y1="18" x2="12" y2="12"></line>
                <line x1="9" y1="15" x2="15" y2="15"></line>
            </svg>
            JSON
        </button>
    `;
    
    console.log('JCL tabs rendered successfully');
}

/**
 * Restore original COBOL tabs (called when clicking COBOL/copybook files)
 */
function restoreOriginalTabs() {
    console.log('Restoring original COBOL tabs');
    
    const viewToggle = document.getElementById('view-toggle');
    if (!viewToggle) {
        console.error('view-toggle element not found!');
        return;
    }
    
    // Restore original COBOL tabs (Summary first, then SQL, Tree, etc. — no Overview; use header "Project Summary" for repo-level)
    viewToggle.innerHTML = `
        <button class="view-toggle-btn active" data-view="summary" onclick="switchDetailView('summary')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"></path>
                <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"></path>
                <line x1="8" y1="7" x2="16" y2="7"></line>
                <line x1="8" y1="11" x2="12" y2="11"></line>
            </svg>
            Summary
        </button>
        <button class="view-toggle-btn" data-view="sql" onclick="switchDetailView('sql')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <ellipse cx="12" cy="5" rx="9" ry="3"></ellipse>
                <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"></path>
                <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"></path>
            </svg>
            SQL
        </button>
        <button class="view-toggle-btn" data-view="tree" onclick="switchDetailView('tree')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <line x1="8" y1="6" x2="21" y2="6"></line>
                <line x1="8" y1="12" x2="21" y2="12"></line>
                <line x1="8" y1="18" x2="21" y2="18"></line>
                <line x1="3" y1="6" x2="3.01" y2="6"></line>
                <line x1="3" y1="12" x2="3.01" y2="12"></line>
                <line x1="3" y1="18" x2="3.01" y2="18"></line>
            </svg>
            Tree
        </button>
        <button class="view-toggle-btn" data-view="mindmap" onclick="switchDetailView('mindmap')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <circle cx="12" cy="12" r="3"></circle>
                <path d="M12 1v6m0 6v6m8.66-15.66l-5.2 3m-6.92 4l-5.2 3m17.32 0l-5.2-3m-6.92-4l-5.2-3"></path>
            </svg>
            Mind Map
        </button>
        <button class="view-toggle-btn" data-view="graph" onclick="switchDetailView('graph')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <circle cx="18" cy="5" r="3"></circle>
                <circle cx="6" cy="12" r="3"></circle>
                <circle cx="18" cy="19" r="3"></circle>
                <line x1="8.59" y1="13.51" x2="15.42" y2="17.49"></line>
                <line x1="15.41" y1="6.51" x2="8.59" y2="10.49"></line>
            </svg>
            Graph
        </button>
        <button class="view-toggle-btn" data-view="variables" onclick="switchDetailView('variables')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M4 7h16M4 12h16M4 17h16"></path>
            </svg>
            Variables
        </button>
        <button class="view-toggle-btn" data-view="json" onclick="switchDetailView('json')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
                <polyline points="14 2 14 8 20 8"></polyline>
                <line x1="12" y1="18" x2="12" y2="12"></line>
                <line x1="9" y1="15" x2="15" y2="15"></line>
            </svg>
            JSON
        </button>
    `;
    
    console.log('COBOL tabs restored successfully');
}

/**
 * Set tabs for copybook detail (no Summary tab; Tree first).
 * Call when a copybook node is selected so Variables shows empty state for copybooks.
 */
function setCopybookTabs() {
    const viewToggle = document.getElementById('view-toggle');
    if (!viewToggle) return;

    viewToggle.innerHTML = `
        <button class="view-toggle-btn active" data-view="tree" onclick="switchDetailView('tree')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <line x1="8" y1="6" x2="21" y2="6"></line>
                <line x1="8" y1="12" x2="21" y2="12"></line>
                <line x1="8" y1="18" x2="21" y2="18"></line>
                <line x1="3" y1="6" x2="3.01" y2="6"></line>
                <line x1="3" y1="12" x2="3.01" y2="12"></line>
                <line x1="3" y1="18" x2="3.01" y2="18"></line>
            </svg>
            Tree
        </button>
        <button class="view-toggle-btn" data-view="mindmap" onclick="switchDetailView('mindmap')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <circle cx="12" cy="12" r="3"></circle>
                <path d="M12 1v6m0 6v6m8.66-15.66l-5.2 3m-6.92 4l-5.2 3m17.32 0l-5.2-3m-6.92-4l-5.2-3"></path>
            </svg>
            Mind Map
        </button>
        <button class="view-toggle-btn" data-view="graph" onclick="switchDetailView('graph')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <circle cx="18" cy="5" r="3"></circle>
                <circle cx="6" cy="12" r="3"></circle>
                <circle cx="18" cy="19" r="3"></circle>
                <line x1="8.59" y1="13.51" x2="15.42" y2="17.49"></line>
                <line x1="15.41" y1="6.51" x2="8.59" y2="10.49"></line>
            </svg>
            Graph
        </button>
        <button class="view-toggle-btn" data-view="sql" onclick="switchDetailView('sql')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <ellipse cx="12" cy="5" rx="9" ry="3"></ellipse>
                <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"></path>
                <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"></path>
            </svg>
            SQL
        </button>
        <button class="view-toggle-btn" data-view="variables" onclick="switchDetailView('variables')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M4 7h16M4 12h16M4 17h16"></path>
            </svg>
            Variables
        </button>
        <button class="view-toggle-btn" data-view="json" onclick="switchDetailView('json')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
                <polyline points="14 2 14 8 20 8"></polyline>
                <line x1="12" y1="18" x2="12" y2="12"></line>
                <line x1="9" y1="15" x2="15" y2="15"></line>
            </svg>
            JSON
        </button>
    `;
}

/**
 * Set tabs for wiki artifact detail: Summary, optional Fields/Columns, JSON.
 * @param {string} artifactType - 'batch_schedule' | 'bms_map' | 'cics_resources' | 'db2_table' | 'templates_section'
 * @param {Object} data - artifact payload (used to decide if Fields or Columns tab is shown)
 */
function setWikiArtifactTabs(artifactType, data) {
    const viewToggle = document.getElementById('view-toggle');
    if (!viewToggle) return;

    const hasFields = artifactType === 'bms_map' && data && data.fields && data.fields.length > 0;
    const hasColumns = artifactType === 'db2_table' && data && data.columns && data.columns.length > 0;

    let tabsHtml = `
        <button class="view-toggle-btn active" data-view="summary" onclick="switchDetailView('summary')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"></path>
                <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"></path>
                <line x1="8" y1="7" x2="16" y2="7"></line>
                <line x1="8" y1="11" x2="12" y2="11"></line>
            </svg>
            Summary
        </button>`;
    if (hasFields) {
        tabsHtml += `
        <button class="view-toggle-btn" data-view="wiki-extra" onclick="switchDetailView('wiki-extra'); if(typeof renderWikiExtraContent==='function') renderWikiExtraContent();">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M4 7h16M4 12h16M4 17h16"></path>
            </svg>
            Fields
        </button>`;
    }
    if (hasColumns) {
        tabsHtml += `
        <button class="view-toggle-btn" data-view="wiki-extra" onclick="switchDetailView('wiki-extra'); if(typeof renderWikiExtraContent==='function') renderWikiExtraContent();">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <ellipse cx="12" cy="5" rx="9" ry="3"></ellipse>
                <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"></path>
                <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"></path>
            </svg>
            Columns
        </button>`;
    }
    tabsHtml += `
        <button class="view-toggle-btn" data-view="json" onclick="switchDetailView('json')">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
                <polyline points="14 2 14 8 20 8"></polyline>
                <line x1="12" y1="18" x2="12" y2="12"></line>
                <line x1="9" y1="15" x2="15" y2="15"></line>
            </svg>
            JSON
        </button>
    `;
    viewToggle.innerHTML = tabsHtml;
}

/**
 * Switch between JCL views
 */
function switchJCLView(view) {
    console.log('Switching to JCL view:', view);
    
    // Update active tab
    document.querySelectorAll('.view-toggle-btn').forEach(btn => {
        btn.classList.remove('active');
    });
    const activeBtn = document.querySelector(`[data-view="jcl-${view}"]`);
    if (activeBtn) activeBtn.classList.add('active');
    
    // Get current JCL data
    const jclData = window.currentJCLData;
    const jclName = window.currentJCLName;
    
    if (!jclData || !jclName) {
        console.error('No JCL data available');
        return;
    }
    
    // Render appropriate view
    switch (view) {
        case 'overview':
            renderJCLOverview(jclData, jclName);
            break;
        case 'orchestration':
            renderJCLOrchestration(jclData, jclName);
            break;
        case 'datasets':
            renderJCLDatasets(jclData, jclName);
            break;
        case 'dependencies':
            renderJCLDependencies(jclData, jclName);
            break;
        case 'source':
            renderJCLSource(jclName);
            break;
        case 'json':
            renderJCLJSON(jclData, jclName);
            break;
        default:
            console.warn('Unknown JCL view:', view);
    }
}

// ============================================================================
// TAB 1: OVERVIEW
// ============================================================================

function renderJCLOverview(jclData, jclName) {
    console.log('Rendering JCL Overview');
    
    const programsCount = jclData.programs_called?.length || 0;
    const datasetsCount = jclData.dataset_count || 0;
    const stepsCount = jclData.step_count || 0;
    const jobName = jclData.job_name || 'UNKNOWN';
    
    // Generate execution summary
    let executionSummary = '';
    if (jclData.programs_called && jclData.programs_called.length > 0) {
        executionSummary = jclData.programs_called.map((prog, idx) => 
            `• Step ${idx + 1}: Execute ${prog.program} program`
        ).join('<br>');
    }
    
    const html = `
        <div class="jcl-overview-container">
            <div class="jcl-header">
                <div class="jcl-icon">📋</div>
                <div class="jcl-title">
                    <h2>${jclName}.jcl</h2>
                    <p class="jcl-subtitle">Job Control Language Script</p>
                </div>
            </div>
            
            <div class="jcl-info-card">
                <div class="info-row">
                    <span class="info-label">Job Name:</span>
                    <span class="info-value">${jobName}</span>
                </div>
                <div class="info-row">
                    <span class="info-label">Purpose:</span>
                    <span class="info-value">Orchestrates execution of ${programsCount} program${programsCount !== 1 ? 's' : ''}</span>
                </div>
            </div>
            
            <div class="jcl-stats-grid">
                <div class="jcl-stat-card">
                    <div class="stat-icon">📦</div>
                    <div class="stat-content">
                        <div class="stat-value">${programsCount}</div>
                        <div class="stat-label">Programs</div>
                    </div>
                </div>
                <div class="jcl-stat-card">
                    <div class="stat-icon">💾</div>
                    <div class="stat-content">
                        <div class="stat-value">${datasetsCount}</div>
                        <div class="stat-label">Datasets</div>
                    </div>
                </div>
                <div class="jcl-stat-card">
                    <div class="stat-icon">🔢</div>
                    <div class="stat-content">
                        <div class="stat-value">${stepsCount}</div>
                        <div class="stat-label">Steps</div>
                    </div>
                </div>
            </div>
            
            ${executionSummary ? `
            <div class="jcl-section">
                <h3>Execution Summary</h3>
                <div class="execution-summary">
                    ${executionSummary}
                </div>
            </div>
            ` : ''}
            
            <div class="jcl-section">
                <h3>Status</h3>
                <div class="status-badge success">
                    ✅ Metadata Extracted
                </div>
                <p class="status-note">JCL metadata has been successfully extracted and analyzed.</p>
            </div>
        </div>
    `;
    
    showJCLContent(html);
}

// ============================================================================
// TAB 2: ORCHESTRATION (D3.js Visualization)
// ============================================================================

function renderJCLOrchestration(jclData, jclName) {
    console.log('Rendering JCL Orchestration');
    
    const html = `
        <div class="jcl-orchestration-container">
            <div class="orchestration-header">
                <h3>Orchestration for this JCL</h3>
                <p>Single JCL job: <strong>${jclName}</strong> — programs it calls and datasets it uses</p>
            </div>
            <div id="jcl-orchestration-diagram" class="orchestration-diagram"></div>
            <div class="orchestration-legend">
                <div class="legend-item">
                    <span class="legend-color" style="background: #8B5CF6;"></span>
                    <span>JCL Job</span>
                </div>
                <div class="legend-item">
                    <span class="legend-color" style="background: #3B82F6;"></span>
                    <span>Program</span>
                </div>
                <div class="legend-item">
                    <span class="legend-color" style="background: #10B981;"></span>
                    <span>Dataset</span>
                </div>
            </div>
        </div>
    `;
    
    showJCLContent(html);
    
    // Render D3 diagram after DOM is ready
    setTimeout(() => renderOrchestrationDiagram(jclData, jclName), 100);
}

function renderOrchestrationDiagram(jclData, jclName) {
    const container = document.getElementById('jcl-orchestration-diagram');
    if (!container) return;
    
    // Clear existing content
    container.innerHTML = '';
    
    const width = container.clientWidth || 800;
    const height = 600;
    
    // Create SVG
    const svg = d3.select(container)
        .append('svg')
        .attr('width', width)
        .attr('height', height);
    
    // Build nodes and links
    const nodes = [];
    const links = [];
    
    // Add JCL node
    nodes.push({
        id: jclName,
        label: jclName,
        type: 'jcl',
        level: 0
    });
    
    // Add program nodes and links
    if (jclData.programs_called) {
        jclData.programs_called.forEach((prog, idx) => {
            const progId = prog.program;
            nodes.push({
                id: progId,
                label: progId,
                type: 'program',
                level: 1,
                step: prog.step,
                order: prog.order
            });
            
            links.push({
                source: jclName,
                target: progId,
                type: 'orchestrates',
                label: prog.step
            });
        });
    }
    
    // Add dataset nodes and links
    if (jclData.datasets) {
        jclData.datasets.forEach((ds, idx) => {
            const dsId = `${ds.dd_name}_${idx}`;
            nodes.push({
                id: dsId,
                label: ds.dd_name,
                type: 'dataset',
                level: 2,
                disposition: ds.disposition
            });
            
            // Link datasets to programs (simplified - link to first program)
            if (jclData.programs_called && jclData.programs_called.length > 0) {
                links.push({
                    source: jclData.programs_called[0].program,
                    target: dsId,
                    type: 'uses'
                });
            }
        });
    }
    
    // Create force simulation
    const simulation = d3.forceSimulation(nodes)
        .force('link', d3.forceLink(links).id(d => d.id).distance(150))
        .force('charge', d3.forceManyBody().strength(-300))
        .force('center', d3.forceCenter(width / 2, height / 2))
        .force('y', d3.forceY(d => d.level * 150 + 100).strength(0.5));
    
    // Draw links
    const link = svg.append('g')
        .selectAll('line')
        .data(links)
        .enter().append('line')
        .attr('stroke', '#94a3b8')
        .attr('stroke-width', 2)
        .attr('marker-end', 'url(#arrowhead)');
    
    // Add arrowhead marker
    svg.append('defs').append('marker')
        .attr('id', 'arrowhead')
        .attr('viewBox', '-0 -5 10 10')
        .attr('refX', 25)
        .attr('refY', 0)
        .attr('orient', 'auto')
        .attr('markerWidth', 6)
        .attr('markerHeight', 6)
        .append('svg:path')
        .attr('d', 'M 0,-5 L 10 ,0 L 0,5')
        .attr('fill', '#94a3b8');
    
    // Draw nodes
    const node = svg.append('g')
        .selectAll('g')
        .data(nodes)
        .enter().append('g')
        .call(d3.drag()
            .on('start', dragstarted)
            .on('drag', dragged)
            .on('end', dragended));
    
    // Add circles
    node.append('circle')
        .attr('r', d => d.type === 'jcl' ? 30 : d.type === 'program' ? 25 : 20)
        .attr('fill', d => {
            if (d.type === 'jcl') return '#8B5CF6';
            if (d.type === 'program') return '#3B82F6';
            return '#10B981';
        })
        .attr('stroke', '#fff')
        .attr('stroke-width', 2)
        .style('cursor', d => d.type === 'program' ? 'pointer' : 'default')
        .on('click', (event, d) => {
            if (d.type === 'program') {
                // Jump to program details
                console.log('Clicked program:', d.id);
                // TODO: Implement program navigation
            }
        });
    
    // Add labels
    node.append('text')
        .text(d => d.label)
        .attr('text-anchor', 'middle')
        .attr('dy', 40)
        .attr('font-size', '12px')
        .attr('fill', '#1e293b');
    
    // Update positions on tick
    simulation.on('tick', () => {
        link
            .attr('x1', d => d.source.x)
            .attr('y1', d => d.source.y)
            .attr('x2', d => d.target.x)
            .attr('y2', d => d.target.y);
        
        node.attr('transform', d => `translate(${d.x},${d.y})`);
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
}

// ============================================================================
// TAB 3: DATASETS
// ============================================================================

function renderJCLDatasets(jclData, jclName) {
    console.log('Rendering JCL Datasets');
    
    const datasets = jclData.datasets || [];
    
    let datasetsHTML = '';
    if (datasets.length > 0) {
        datasetsHTML = `
            <table class="datasets-table">
                <thead>
                    <tr>
                        <th>DD Name</th>
                        <th>Dataset Name</th>
                        <th>Disposition</th>
                    </tr>
                </thead>
                <tbody>
                    ${datasets.map(ds => `
                        <tr>
                            <td><code>${ds.dd_name}</code></td>
                            <td>${ds.dataset}</td>
                            <td>
                                <span class="disposition-badge ${ds.disposition.toLowerCase()}">
                                    ${ds.disposition}
                                </span>
                            </td>
                        </tr>
                    `).join('')}
                </tbody>
            </table>
        `;
    } else {
        datasetsHTML = '<p class="no-data">No datasets found in this JCL.</p>';
    }
    
    const html = `
        <div class="jcl-datasets-container">
            <div class="datasets-header">
                <h3>📊 Datasets (${datasets.length} total)</h3>
                <p>Data files used by this JCL script</p>
            </div>
            ${datasetsHTML}
        </div>
    `;
    
    showJCLContent(html);
}

// ============================================================================
// TAB 4: DEPENDENCIES
// ============================================================================

function renderJCLDependencies(jclData, jclName) {
    console.log('Rendering JCL Dependencies');
    
    const programs = jclData.programs_called || [];
    
    let programsHTML = '';
    if (programs.length > 0) {
        programsHTML = programs.map(prog => `
            <div class="dependency-card">
                <div class="dependency-header">
                    <span class="dependency-icon">📦</span>
                    <h4>${prog.program}</h4>
                </div>
                <div class="dependency-details">
                    <div class="detail-row">
                        <span class="detail-label">Step:</span>
                        <span class="detail-value">${prog.step}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Order:</span>
                        <span class="detail-value">${prog.order}</span>
                    </div>
                </div>
                <button class="view-program-btn" onclick="alert('Navigate to ${prog.program}')">
                    View Program Details →
                </button>
            </div>
        `).join('');
    } else {
        programsHTML = '<p class="no-data">No program dependencies found.</p>';
    }
    
    const html = `
        <div class="jcl-dependencies-container">
            <div class="dependencies-header">
                <h3>🔗 Program Dependencies</h3>
                <p>Programs orchestrated by this JCL</p>
            </div>
            <div class="dependencies-grid">
                ${programsHTML}
            </div>
        </div>
    `;
    
    showJCLContent(html);
}

// ============================================================================
// TAB 5: SOURCE
// ============================================================================

async function renderJCLSource(jclName) {
    console.log('Rendering JCL Source');
    
    try {
        const projectId = window.currentProjectId;
        const headers = {};
        try {
            const sessionId = localStorage.getItem('shiftscripts_session_id');
            if (sessionId) headers['X-Session-ID'] = sessionId;
        } catch (e) {}
        const response = await fetch(`/api/v1/cobol/${projectId}/jcl/${jclName}/source`, { headers });
        
        if (response.status === 401) {
            if (typeof updateAuthButtons === 'function') updateAuthButtons();
        }
        if (!response.ok) {
            throw new Error('Failed to load JCL source');
        }
        
        const sourceCode = await response.text();
        
        // Simple syntax highlighting for JCL
        const highlightedCode = highlightJCLSyntax(sourceCode);
        
        const html = `
            <div class="jcl-source-container">
                <div class="source-header">
                    <h3>📄 JCL Source Code</h3>
                    <div class="source-actions">
                        <button onclick="copyJCLSource()" class="action-btn">Copy</button>
                        <button onclick="downloadJCLSource('${jclName}')" class="action-btn">Download</button>
                    </div>
                </div>
                <pre class="jcl-source-code"><code>${highlightedCode}</code></pre>
            </div>
        `;
        
        showJCLContent(html);
        
    } catch (error) {
        console.error('Error loading JCL source:', error);
        showJCLContent(`
            <div class="error-message">
                <p>❌ Failed to load JCL source code</p>
                <p>${error.message}</p>
            </div>
        `);
    }
}

function highlightJCLSyntax(code) {
    // Basic JCL syntax highlighting
    return code
        .replace(/^(\/\/.+?\s+JOB\s)/gm, '<span class="jcl-job">$1</span>')
        .replace(/^(\/\/.+?\s+EXEC\s)/gm, '<span class="jcl-exec">$1</span>')
        .replace(/^(\/\/.+?\s+DD\s)/gm, '<span class="jcl-dd">$1</span>')
        .replace(/(DSN=)([^\s,]+)/g, '$1<span class="jcl-dsn">$2</span>')
        .replace(/(PGM=)([^\s,]+)/g, '$1<span class="jcl-pgm">$2</span>');
}

// ============================================================================
// TAB 6: JSON
// ============================================================================

function renderJCLJSON(jclData, jclName) {
    console.log('Rendering JCL JSON');
    
    const jsonString = JSON.stringify(jclData, null, 2);
    
    const html = `
        <div class="jcl-json-container">
            <div class="json-header">
                <h3>🔍 JCL Metadata (JSON)</h3>
                <div class="json-actions">
                    <button onclick="copyJCLJSON()" class="action-btn">Copy JSON</button>
                    <button onclick="downloadJCLJSON('${jclName}')" class="action-btn">Download</button>
                </div>
            </div>
            <pre class="json-code"><code>${escapeHtml(jsonString)}</code></pre>
        </div>
    `;
    
    showJCLContent(html);
}

// ============================================================================
// UTILITY FUNCTIONS
// ============================================================================

function showJCLContent(html) {
    // Show overview container and populate it
    const overviewContainer = document.getElementById('overview-view-container');
    if (overviewContainer) {
        overviewContainer.style.display = 'block';
        const overviewContent = document.getElementById('overview-content');
        if (overviewContent) {
            overviewContent.innerHTML = html;
        }
    }
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function copyJCLSource() {
    const code = document.querySelector('.jcl-source-code code');
    if (code) {
        navigator.clipboard.writeText(code.textContent);
        alert('JCL source copied to clipboard!');
    }
}

function downloadJCLSource(jclName) {
    const code = document.querySelector('.jcl-source-code code');
    if (code) {
        const blob = new Blob([code.textContent], { type: 'text/plain' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${jclName}.jcl`;
        a.click();
        URL.revokeObjectURL(url);
    }
}

function copyJCLJSON() {
    const code = document.querySelector('.json-code code');
    if (code) {
        navigator.clipboard.writeText(code.textContent);
        alert('JSON copied to clipboard!');
    }
}

function downloadJCLJSON(jclName) {
    const jclData = window.currentJCLData;
    if (jclData) {
        const blob = new Blob([JSON.stringify(jclData, null, 2)], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${jclName}_metadata.json`;
        a.click();
        URL.revokeObjectURL(url);
    }
}

// Make functions globally accessible
window.loadJCLDetails = loadJCLDetails;
window.switchJCLView = switchJCLView;
window.copyJCLSource = copyJCLSource;
window.downloadJCLSource = downloadJCLSource;
window.copyJCLJSON = copyJCLJSON;
window.downloadJCLJSON = downloadJCLJSON;
window.restoreOriginalTabs = restoreOriginalTabs;
window.setCopybookTabs = setCopybookTabs;

console.log('JCL Dashboard module loaded');
