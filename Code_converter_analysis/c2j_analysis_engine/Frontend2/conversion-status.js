// Conversion Status Dashboard JavaScript

let allFiles = [];
let currentProjectId = null;

// Update navigation links with project context
function updateNavigationLinks() {
    const urlParams = new URLSearchParams(window.location.search);
    const projectId = urlParams.get('project');
    
    if (projectId) {
        // Update Code Wiki link
        const codeWikiLink = document.getElementById('code-wiki-link');
        if (codeWikiLink) {
            codeWikiLink.href = `/static/index.html?project=${projectId}&page=analytics`;
        }
        
        // Update Project DNA link
        const projectDnaLink = document.getElementById('project-dna-link');
        if (projectDnaLink) {
            projectDnaLink.href = `/static/project-dna.html?project=${projectId}`;
        }

        // Update Risk Assessment link
        const riskAssessmentLink = document.getElementById('risk-assessment-link');
        if (riskAssessmentLink) {
            riskAssessmentLink.href = `/static/risk-assessment.html?project=${projectId}`;
        }

        // Update Plan Conversion link
        const planConversionLink = document.getElementById('plan-conversion-link');
        if (planConversionLink) {
            planConversionLink.href = `/static/plan-conversion.html?project=${projectId}`;
        }
    }
}

// Load conversion status on page load
document.addEventListener('DOMContentLoaded', () => {
    console.log('🔍 Conversion Status page loaded');
    
    // Get project ID from URL parameter
    const urlParams = new URLSearchParams(window.location.search);
    currentProjectId = urlParams.get('project');
    
    console.log('📋 Project ID from URL:', currentProjectId);
    
    if (!currentProjectId) {
        showError('No project ID provided. Please access this page from the main dashboard.');
        return;
    }
    
    // Update navigation links
    updateNavigationLinks();
    
    loadConversionStatus();
    
    // Setup event listeners
    document.getElementById('search').addEventListener('input', filterFiles);
    document.getElementById('filter').addEventListener('change', filterFiles);
});

// Fetch conversion status from API
async function loadConversionStatus() {
    console.log('🔄 Loading conversion status for project:', currentProjectId);
    
    // Reset artifacts cache so tabs reload fresh data after retry
    artifactsData = null;
    artifactsLoaded = false;
    
    try {
        const apiUrl = `/api/v1/cobol/${currentProjectId}/conversion-status`;
        console.log('📡 Fetching from:', apiUrl);
        
        const headers = {};
        try {
            const sessionId = localStorage.getItem('shiftscripts_session_id');
            if (sessionId) headers['X-Session-ID'] = sessionId;
        } catch (e) {}
        const response = await fetch(apiUrl, { headers });
        
        console.log('📥 Response status:', response.status, response.statusText);
        
        if (response.status === 401) {
            window.location.href = '/?logout=1';
            return;
        }
        if (!response.ok) {
            throw new Error(`Failed to load status: ${response.statusText}`);
        }
        
        const data = await response.json();
        console.log('✅ Data received:', data);
        
        // Hide loading, show content
        document.getElementById('loading').style.display = 'none';
        document.getElementById('dashboard-content').style.display = 'block';
        
        // Update dashboard
        updateInputCounts(data.input_counts);
        updateOutputCounts(data.output_counts);
        updateFileTable(data.files);
        
        // Render Conversion Health Card if present
        if (data.conversion_health_card) {
            renderHealthCardInline(data.conversion_health_card);
        }
        
        // Store files for filtering
        allFiles = data.files;
        
        // If user is on a non-overview tab, re-fetch artifacts immediately
        var activeTab = document.querySelector('.tab-btn.active');
        if (activeTab && activeTab.getAttribute('data-tab') !== 'overview') {
            loadConversionArtifacts();
        }
        
    } catch (error) {
        console.error('❌ Error loading conversion status:', error);
        showError(`Failed to load conversion status: ${error.message}`);
    }
}

// Update input file counts (must match File Status list total)
function updateInputCounts(counts) {
    const cobol = counts.cobol || 0;
    const copybooks = counts.copybooks || 0;
    const jcl = counts.jcl || 0;
    document.getElementById('cobol-count').textContent = cobol;
    document.getElementById('copybook-count').textContent = copybooks;
    document.getElementById('jcl-count').textContent = jcl;

    const batchCount = counts.cobol_batch || 0;
    const cicsCount = counts.cobol_cics || 0;
    const inConversion = batchCount + cicsCount;
    const cobolEl = document.getElementById('cobol-count');
    if (cobol > 0 && inConversion > 0) {
        if (inConversion === cobol) {
            cobolEl.innerHTML = cicsCount > 0
                ? `${cobol}<br><small style="color: #666;">(${batchCount} Batch, ${cicsCount} CICS)</small>`
                : String(cobol);
        } else {
            const notInConv = cobol - inConversion;
            cobolEl.innerHTML = `${cobol}<br><small style="color: #666;">(${batchCount} Batch, ${cicsCount} CICS; ${notInConv} no conversion)</small>`;
        }
    }
}

// Update output counts and progress bar
function updateOutputCounts(counts) {
    const successful = counts.successful || 0;
    const partial = counts.partial || 0;
    const failed = counts.failed || 0;
    const total = successful + partial + failed;
    
    // Update counts
    document.getElementById('success-count').textContent = successful;
    document.getElementById('partial-count').textContent = partial;
    document.getElementById('failed-count').textContent = failed;
    
    // Update progress bar
    if (total > 0) {
        const successPercent = Math.round((successful / total) * 100);
        const progressFill = document.getElementById('progress-fill');
        progressFill.style.width = successPercent + '%';
        progressFill.textContent = successPercent + '% Success';
    }
    
    // Update detailed breakdown (aligned with artifacts folder)
    if (counts.breakdown) {
        const b = counts.breakdown;

        if (b.cobol_batch) {
            document.getElementById('batch-success').textContent = b.cobol_batch.successful || 0;
            document.getElementById('batch-partial').textContent = b.cobol_batch.partial || 0;
            document.getElementById('batch-failed').textContent = b.cobol_batch.failed || 0;
        }
        if (b.cobol_cics) {
            document.getElementById('cics-success').textContent = b.cobol_cics.successful || 0;
            document.getElementById('cics-partial').textContent = b.cobol_cics.partial || 0;
            document.getElementById('cics-failed').textContent = b.cobol_cics.failed || 0;
        }
        if (b.jcl) {
            document.getElementById('jcl-success').textContent = b.jcl.successful || 0;
            document.getElementById('jcl-partial').textContent = b.jcl.partial || 0;
            document.getElementById('jcl-failed').textContent = b.jcl.failed || 0;
        }
        if (b.copybooks !== undefined) {
            const el = document.getElementById('copybooks-breakdown-count');
            if (el) el.textContent = b.copybooks.count != null ? b.copybooks.count : 0;
        }

        document.getElementById('breakdown-section').style.display = 'block';
    }
}

// Update file table
function updateFileTable(files) {
    const tbody = document.getElementById('file-tbody');
    tbody.innerHTML = '';

    // §2.8 — Batch retry button (above the file table)
    var batchContainer = document.getElementById('batch-retry-container');
    if (!batchContainer) {
        batchContainer = document.createElement('div');
        batchContainer.id = 'batch-retry-container';
        var tableEl = tbody.closest('.file-table');
        if (tableEl && tableEl.parentNode) {
            tableEl.parentNode.insertBefore(batchContainer, tableEl);
        }
    }
    // Only render batch retry when showing allFiles (not filtered subset)
    if (files === allFiles || files.length === allFiles.length) {
        batchContainer.innerHTML = renderBatchRetryButton();
    } else {
        batchContainer.innerHTML = '';
    }
    
    if (files.length === 0) {
        tbody.innerHTML = '<tr><td colspan="3" style="text-align: center; color: #666;">No files found</td></tr>';
        return;
    }
    
    files.forEach(file => {
        const row = document.createElement('tr');
        
        // Format issue/metadata display
        let detailText = '-';
        
        // NEW: CICS program information
        if (file.is_cics && file.type === 'cobol') {
            let details = [];
            
            // Program role
            if (file.cics_role) {
                details.push(`🌐 CICS ${file.cics_role}`);
            } else {
                details.push(`🌐 CICS Online`);
            }
            
            // Command count
            if (file.cics_command_count) {
                details.push(`${file.cics_command_count} commands`);
            }
            
            // Programs called
            if (file.programs_called && file.programs_called.length > 0) {
                details.push(`Calls: ${file.programs_called.join(', ')}`);
            }
            
            // Maps used
            if (file.maps_used && file.maps_used.length > 0) {
                details.push(`Maps: ${file.maps_used.join(', ')}`);
            }
            
            // Error handling
            if (file.has_error_handling) {
                details.push(`✓ Error handling`);
            }
            
            detailText = details.join(' | ');
        }
        // JCL information
        else if (file.type === 'jcl' && file.metadata) {
            // Show enhanced JCL info
            const metadata = file.metadata;
            const programs = metadata.programs_called || [];
            const datasets = metadata.datasets || [];
            const hasVSAM = metadata.vsam_definition ? true : false;
            const hasIDCAMS = metadata.idcams_commands && metadata.idcams_commands.length > 0;
            
            let details = [];
            
            // Programs
            if (programs.length > 0) {
                const progNames = programs.map(p => typeof p === 'string' ? p : p.program).join(', ');
                details.push(`Orchestrates: ${progNames}`);
            }
            
            // Datasets with disposition
            if (datasets.length > 0) {
                const inputCount = datasets.filter(d => d.disposition === 'INPUT').length;
                const outputCount = datasets.filter(d => d.disposition === 'OUTPUT').length;
                details.push(`📥 ${inputCount} IN, 📤 ${outputCount} OUT`);
            }
            
            // VSAM
            if (hasVSAM) {
                details.push(`🗄️ VSAM: ${metadata.vsam_definition.dataset}`);
            }
            
            // IDCAMS
            if (hasIDCAMS) {
                details.push(`⚙️ ${metadata.idcams_commands.length} IDCAMS commands`);
            }
            
            // Job Class
            if (metadata.job_class) {
                details.push(`Class: ${metadata.job_class}`);
            }
            
            detailText = details.join(' | ') || 'Metadata extracted';
        }
        // Regular COBOL or issue
        else if (file.issue) {
            detailText = escapeHtml(file.issue);
        }
        if (detailText === '-' && file.type === 'cobol' && hasVisibleCompilationErrors(file)) {
            var ce = file.diagnostics.compilation_errors || [];
            var tel = file.diagnostics.healing_telemetry || {};
            var cnt = ce.length || tel.final_error_count || tel.initial_error_count || 0;
            detailText = escapeHtml('Compilation: ' + cnt + ' error(s) — open row for details');
        }

        row.innerHTML = `
            <td>${escapeHtml(file.name)}</td>
            <td>${getStatusBadge(file.status, file.type, file.is_cics)}${getErrorCountBadge(file)}</td>
            <td style="font-size: 0.9em;">${detailText}</td>
        `;
        row.onclick = () => showFileDetail(file);
        tbody.appendChild(row);
    });
}

// Get status badge HTML
function getStatusBadge(status, fileType, isCics) {
    // NEW: Add CICS indicator
    let badge = '';
    
    if (status === 'success') {
        badge = '<span style="color: #4CAF50;">✅ Success</span>';
    } else if (status === 'partial') {
        badge = '<span style="color: #FF9800;">⚠️ Partial</span>';
    } else if (status === 'failed') {
        badge = '<span style="color: #f44336;">❌ Failed</span>';
    } else if (status === 'dependency' && fileType === 'copybook') {
        badge = '<span style="color: #607D8B;">📋 Dependency</span>';
    } else if (status === 'metadata_extracted' && fileType === 'jcl') {
        badge = '<span style="color: #2196F3;">📋 Metadata</span>';
    } else {
        badge = status;
    }
    
    // Add CICS indicator for CICS programs
    if (isCics && fileType === 'cobol') {
        badge += ' <span style="background: #9C27B0; color: white; padding: 2px 6px; border-radius: 3px; font-size: 0.85em; margin-left: 4px;">CICS</span>';
    }
    
    return badge;
}

/** True when diagnostics carry compilation errors (or telemetry counts), regardless of row status. */
function hasVisibleCompilationErrors(file) {
    if (!file || !file.diagnostics) return false;
    var errors = file.diagnostics.compilation_errors || [];
    if (errors.length > 0) return true;
    var telemetry = file.diagnostics.healing_telemetry || {};
    if ((telemetry.final_error_count || 0) > 0) return true;
    if ((telemetry.initial_error_count || 0) > 0) return true;
    return false;
}

// Get quality score badge HTML (§2.3)
function getQualityScoreBadge(file) {
    if (!file.diagnostics || file.diagnostics.quality_score == null) return '';
    var score = file.diagnostics.quality_score;
    var color, label;
    if (score >= 80) {
        color = '#22c55e'; label = 'Ready for review';
    } else if (score >= 50) {
        color = '#f59e0b'; label = 'Needs attention';
    } else {
        color = '#ef4444'; label = 'Significant issues';
    }
    return ' <span title="' + label + '" style="background:' + color + ';color:#fff;padding:2px 7px;border-radius:10px;font-size:0.8em;margin-left:6px;font-weight:600;">' + score + '</span>';
}

// Get error count badge when compilation issues exist (not only partial/failed rows)
function getErrorCountBadge(file) {
    if (!file.diagnostics || !hasVisibleCompilationErrors(file)) return '';
    // Use compilation_errors length, but fall back to healing telemetry counts
    var errors = file.diagnostics.compilation_errors || [];
    var telemetry = file.diagnostics.healing_telemetry || {};
    var count = errors.length;
    // If errors list is small but telemetry has higher count, use telemetry
    var finalErrCount = telemetry.final_error_count || 0;
    if (finalErrCount > count) count = finalErrCount;
    // Also check initial_error_count as fallback
    if (count === 0) {
        var initialErrCount = telemetry.initial_error_count || 0;
        if (initialErrCount > 0) count = initialErrCount;
    }
    if (count === 0) return '';
    return ' <span style="background:#ef4444;color:#fff;padding:2px 7px;border-radius:10px;font-size:0.8em;margin-left:6px;font-weight:600;" title="Compilation errors">' + count + ' error' + (count !== 1 ? 's' : '') + '</span>';
}

// Get error summary block for the detail panel header (error count + category chips)
function getErrorSummaryBlock(file) {
    if (!file.diagnostics || !hasVisibleCompilationErrors(file)) return '';
    var errors = file.diagnostics.compilation_errors || [];
    var telemetry = file.diagnostics.healing_telemetry || {};
    var families = telemetry.error_families || {};
    // Use the best available error count
    var count = errors.length;
    var finalErrCount = telemetry.final_error_count || 0;
    if (finalErrCount > count) count = finalErrCount;
    if (count === 0) {
        var initialErrCount = telemetry.initial_error_count || 0;
        if (initialErrCount > 0) count = initialErrCount;
    }
    if (count === 0 && Object.keys(families).length === 0) return '';

    var html = '<div style="margin-top:10px;padding-top:10px;border-top:1px solid rgba(0,0,0,0.1);">';
    if (count > 0) {
        html += '<div style="font-size:14px;font-weight:600;color:#991b1b;margin-bottom:6px;">❌ ' + count + ' compilation error' + (count !== 1 ? 's' : '') + '</div>';
    }
    var familyKeys = Object.keys(families);
    if (familyKeys.length > 0) {
        html += '<div style="font-size:11px;color:#64748b;margin-bottom:4px;">Error categories:</div>';
        html += '<div style="display:flex;flex-wrap:wrap;gap:4px;">';
        familyKeys.forEach(function(fam) {
            html += '<span style="display:inline-block;padding:2px 8px;border-radius:10px;font-size:11px;font-weight:500;background:#fef2f2;color:#991b1b;border:1px solid #fecaca;">' + escapeHtml(fam) + '</span>';
        });
        html += '</div>';
    }
    html += '</div>';
    return html;
}

// Filter files based on search and filter
function filterFiles() {
    const searchTerm = document.getElementById('search').value.toLowerCase();
    const filterValue = document.getElementById('filter').value;
    
    let filtered = allFiles;
    
    // Apply status filter
    if (filterValue === 'success') {
        filtered = filtered.filter(f => f.status === 'success');
    } else if (filterValue === 'issues') {
        filtered = filtered.filter(f => f.status !== 'success');
    }
    
    // Apply search filter
    if (searchTerm) {
        filtered = filtered.filter(f => 
            f.name.toLowerCase().includes(searchTerm)
        );
    }
    
    updateFileTable(filtered);
}

// Show file detail panel
function showFileDetail(file) {
    const panel = document.getElementById('detail-panel');
    const title = document.getElementById('detail-title');
    const content = document.getElementById('detail-content');
    
    title.textContent = file.name;
    
    // Build status summary
    const statusColor = file.status === 'success' && !hasVisibleCompilationErrors(file) ? '#e8f5e9' :
                       file.status === 'metadata_extracted' ? '#e3f2fd' :
                       file.status === 'partial' || (file.status === 'success' && hasVisibleCompilationErrors(file)) ? '#fff3cd' : '#ffebee';
    
    let statusSummary = `
        <div style="background: ${statusColor}; padding: 15px; border-radius: 4px; margin-bottom: 20px;">
            <h3 style="margin-top: 0;">Status: ${getStatusBadge(file.status, file.type)}</h3>
            <p><strong>File Type:</strong> ${escapeHtml(file.type || 'cobol')}</p>
            ${getErrorSummaryBlock(file)}
        </div>
    `;
    
    // Build content based on file type
    let detailContent = '';
    
    if (file.diagnostics) {
        // Rich diagnostic view
        detailContent = renderDiagnosticView(file);
    } else if (file.type === 'jcl' && file.metadata) {
        // JCL-specific display
        detailContent = buildJCLDetail(file);
    } else {
        // COBOL-specific display (existing logic)
        detailContent = buildCOBOLDetail(file);
    }
    
    content.innerHTML = statusSummary + detailContent;
    panel.classList.add('visible');
}

// Close detail panel
function closeDetail() {
    const panel = document.getElementById('detail-panel');
    panel.classList.remove('visible');
    panel.classList.remove('expanded');
}

// Toggle detail panel expand/collapse
function toggleDetailExpand() {
    const panel = document.getElementById('detail-panel');
    panel.classList.toggle('expanded');
}

// Build JCL detail content
function buildJCLDetail(file) {
    const metadata = file.metadata;
    const programs = metadata.programs_called || [];
    
    let html = '<h3>JCL Metadata</h3>';
    
    // Job Information (Phase 1 improvements)
    if (metadata.job_name || metadata.job_class) {
        html += '<div style="background: #e3f2fd; padding: 15px; border-radius: 4px; margin-bottom: 15px;">';
        html += '<h4>📋 Job Information</h4>';
        html += '<table style="width: 100%; border-collapse: collapse;">';
        if (metadata.job_name) {
            html += `<tr><td style="padding: 5px;"><strong>Job Name:</strong></td><td>${escapeHtml(metadata.job_name)}</td></tr>`;
        }
        if (metadata.job_description) {
            html += `<tr><td style="padding: 5px;"><strong>Description:</strong></td><td>${escapeHtml(metadata.job_description)}</td></tr>`;
        }
        if (metadata.job_class) {
            html += `<tr><td style="padding: 5px;"><strong>Job Class:</strong></td><td>${escapeHtml(metadata.job_class)}</td></tr>`;
        }
        if (metadata.msg_class) {
            html += `<tr><td style="padding: 5px;"><strong>Message Class:</strong></td><td>${escapeHtml(metadata.msg_class)}</td></tr>`;
        }
        if (metadata.msg_level) {
            html += `<tr><td style="padding: 5px;"><strong>Message Level:</strong></td><td>${escapeHtml(metadata.msg_level)}</td></tr>`;
        }
        if (metadata.notify) {
            html += `<tr><td style="padding: 5px;"><strong>Notify:</strong></td><td>${escapeHtml(metadata.notify)}</td></tr>`;
        }
        html += '</table>';
        html += '</div>';
    }
    
    // Programs Orchestrated
    if (programs.length > 0) {
        html += '<div style="background: #f5f5f5; padding: 15px; border-radius: 4px; margin-bottom: 15px;">';
        html += '<h4>🔧 Programs Orchestrated</h4>';
        html += '<ul style="margin: 10px 0;">';
        programs.forEach((program, index) => {
            const progName = typeof program === 'string' ? program : program.program;
            const stepName = typeof program === 'object' ? program.step : `STEP${index + 1}`;
            html += `<li><strong>${escapeHtml(stepName)}:</strong> ${escapeHtml(progName)}</li>`;
        });
        html += '</ul>';
        html += '</div>';
    }
    
    // Datasets (Phase 1 improvements - now with disposition!)
    const datasets = metadata.datasets || [];
    if (datasets.length > 0) {
        html += '<div style="background: #fff3e0; padding: 15px; border-radius: 4px; margin-bottom: 15px;">';
        html += '<h4>💾 Datasets</h4>';
        html += '<table style="width: 100%; border-collapse: collapse; font-size: 0.9em;">';
        html += '<thead><tr style="background: #ffe0b2;"><th style="padding: 8px; text-align: left;">DD Name</th><th style="padding: 8px; text-align: left;">Dataset</th><th style="padding: 8px; text-align: left;">Disposition</th></tr></thead>';
        html += '<tbody>';
        datasets.forEach(ds => {
            const dispColor = ds.disposition === 'INPUT' ? '#4CAF50' : 
                            ds.disposition === 'OUTPUT' ? '#2196F3' : '#999';
            const dispIcon = ds.disposition === 'INPUT' ? '📥' : 
                           ds.disposition === 'OUTPUT' ? '📤' : '❓';
            html += `<tr>`;
            html += `<td style="padding: 8px;"><strong>${escapeHtml(ds.dd_name)}</strong></td>`;
            html += `<td style="padding: 8px; font-family: monospace; font-size: 0.85em;">${escapeHtml(ds.dataset)}</td>`;
            html += `<td style="padding: 8px; color: ${dispColor};">${dispIcon} ${escapeHtml(ds.disposition)}</td>`;
            html += `</tr>`;
        });
        html += '</tbody></table>';
        html += '</div>';
    }
    
    // VSAM Definition (Phase 3 improvements)
    if (metadata.vsam_definition) {
        const vsam = metadata.vsam_definition;
        html += '<div style="background: #e8f5e9; padding: 15px; border-radius: 4px; margin-bottom: 15px;">';
        html += '<h4>🗄️ VSAM Definition</h4>';
        html += '<table style="width: 100%; border-collapse: collapse;">';
        if (vsam.dataset) {
            html += `<tr><td style="padding: 5px;"><strong>Dataset:</strong></td><td style="font-family: monospace;">${escapeHtml(vsam.dataset)}</td></tr>`;
        }
        if (vsam.vsam_type) {
            html += `<tr><td style="padding: 5px;"><strong>Type:</strong></td><td>${escapeHtml(vsam.vsam_type)}</td></tr>`;
        }
        if (vsam.record_size) {
            html += `<tr><td style="padding: 5px;"><strong>Record Size:</strong></td><td>Avg: ${vsam.record_size.average}, Max: ${vsam.record_size.maximum}</td></tr>`;
        }
        if (vsam.keys) {
            html += `<tr><td style="padding: 5px;"><strong>Key:</strong></td><td>Length: ${vsam.keys.length}, Offset: ${vsam.keys.offset}</td></tr>`;
        }
        if (vsam.space) {
            html += `<tr><td style="padding: 5px;"><strong>Space:</strong></td><td>${vsam.space.type}: Primary ${vsam.space.primary}, Secondary ${vsam.space.secondary}</td></tr>`;
        }
        if (vsam.freespace) {
            html += `<tr><td style="padding: 5px;"><strong>Free Space:</strong></td><td>CI: ${vsam.freespace.ci_percent}%, CA: ${vsam.freespace.ca_percent}%</td></tr>`;
        }
        if (vsam.share_options) {
            html += `<tr><td style="padding: 5px;"><strong>Share Options:</strong></td><td>Cross-Region: ${vsam.share_options.cross_region}, Cross-System: ${vsam.share_options.cross_system}</td></tr>`;
        }
        html += '</table>';
        html += '</div>';
    }
    
    // IDCAMS Commands (Phase 3 improvements)
    const idcams = metadata.idcams_commands || [];
    if (idcams.length > 0) {
        html += '<div style="background: #fce4ec; padding: 15px; border-radius: 4px; margin-bottom: 15px;">';
        html += '<h4>⚙️ IDCAMS Commands</h4>';
        html += '<ul style="margin: 10px 0;">';
        idcams.forEach(cmd => {
            if (cmd.command === 'DELETE') {
                html += `<li><strong>DELETE:</strong> ${escapeHtml(cmd.target)} (${escapeHtml(cmd.object_type)})</li>`;
            } else if (cmd.command === 'SET MAXCC') {
                html += `<li><strong>SET MAXCC:</strong> ${cmd.value}</li>`;
            } else if (cmd.command === 'DEFINE CLUSTER') {
                html += `<li><strong>DEFINE CLUSTER:</strong> ${escapeHtml(cmd.type)}</li>`;
            } else {
                html += `<li><strong>${escapeHtml(cmd.command)}</strong></li>`;
            }
        });
        html += '</ul>';
        html += '</div>';
    }
    
    // Inline DD (Phase 3 improvements)
    const inlineDD = metadata.inline_dd || [];
    if (inlineDD.length > 0) {
        html += '<div style="background: #f3e5f5; padding: 15px; border-radius: 4px; margin-bottom: 15px;">';
        html += '<h4>📝 Inline Data (DD *)</h4>';
        inlineDD.forEach(dd => {
            html += `<p><strong>${escapeHtml(dd.dd_name)}:</strong> ${dd.data_lines} lines of inline data</p>`;
        });
        html += '</div>';
    }
    
    // SYSOUT DDs (Phase 3 improvements)
    const sysoutDD = metadata.sysout_dds || [];
    if (sysoutDD.length > 0) {
        html += '<div style="background: #fff9c4; padding: 15px; border-radius: 4px; margin-bottom: 15px;">';
        html += '<h4>🖨️ SYSOUT DDs</h4>';
        html += '<ul style="margin: 10px 0;">';
        sysoutDD.forEach(dd => {
            html += `<li><strong>${escapeHtml(dd.dd_name)}:</strong> SYSOUT=${escapeHtml(dd.sysout_class)}`;
            if (dd.dcb) {
                html += ` (RECFM=${escapeHtml(dd.dcb.recfm || 'N/A')}, LRECL=${dd.dcb.lrecl || 'N/A'})`;
            }
            html += '</li>';
        });
        html += '</ul>';
        html += '</div>';
    }
    
    // Summary Statistics
    html += '<div style="background: #eceff1; padding: 15px; border-radius: 4px; margin-bottom: 15px;">';
    html += '<h4>📊 Summary</h4>';
    html += '<table style="width: 100%; border-collapse: collapse;">';
    html += `<tr><td style="padding: 5px;"><strong>Total Programs:</strong></td><td>${programs.length}</td></tr>`;
    html += `<tr><td style="padding: 5px;"><strong>Total Datasets:</strong></td><td>${datasets.length}</td></tr>`;
    html += `<tr><td style="padding: 5px;"><strong>Total Steps:</strong></td><td>${metadata.step_count || 0}</td></tr>`;
    if (inlineDD.length > 0) {
        html += `<tr><td style="padding: 5px;"><strong>Inline DDs:</strong></td><td>${inlineDD.length}</td></tr>`;
    }
    if (sysoutDD.length > 0) {
        html += `<tr><td style="padding: 5px;"><strong>SYSOUT DDs:</strong></td><td>${sysoutDD.length}</td></tr>`;
    }
    html += '</table>';
    html += '</div>';
    
    // Processing stages
    html += '<h3>Processing Stages</h3>';
    html += '<ul class="stage-list">';
    if (file.stages && file.stages.length > 0) {
        file.stages.forEach(stage => {
            const statusIcon = stage.status === 'success' ? '✅' : '❌';
            html += `<li class="stage-item ${stage.status}">`;
            html += `<strong>${statusIcon} ${escapeHtml(stage.name)}</strong>: ${escapeHtml(stage.status)}`;
            html += '</li>';
        });
    }
    html += '</ul>';
    
    return html;
}

// Build COBOL detail content
function buildCOBOLDetail(file) {
    let html = '<h3>Processing Stages</h3>';
    html += '<ul class="stage-list">';
    
    if (file.stages && file.stages.length > 0) {
        file.stages.forEach(stage => {
            const statusClass = stage.status === 'success' ? 'success' : 
                              stage.status === 'failed' ? 'failed' : 
                              stage.status === 'skipped' ? 'skipped' : '';
            
            const statusIcon = stage.status === 'success' ? '✅' : 
                             stage.status === 'failed' ? '❌' : 
                             stage.status === 'skipped' ? '⊘' : '❓';
            
            html += `
                <li class="stage-item ${statusClass}">
                    <strong>${statusIcon} ${escapeHtml(stage.name)}</strong>: ${escapeHtml(stage.status)}
                </li>
            `;
        });
    } else {
        html += '<li>No stage information available</li>';
    }
    
    html += '</ul>';
    
    // Build issue HTML
    if (file.issue) {
        html += `
            <h3>Issue Details</h3>
            <div style="background: #fff3cd; padding: 15px; border-radius: 4px; border-left: 4px solid #FF9800;">
                <p><strong>Problem:</strong> ${escapeHtml(file.issue)}</p>
            </div>
        `;
    }
    
    return html;
}

// Show error message
function showError(message) {
    document.getElementById('loading').style.display = 'none';
    const errorDiv = document.getElementById('error');
    errorDiv.textContent = sanitizeUiMessage(message);
    errorDiv.style.display = 'block';
}

function sanitizeUiMessage(message) {
    if (message === null || message === undefined) return 'An error occurred.';
    const raw = String(message);
    const lower = raw.toLowerCase();

    if (
        lower.includes('insufficient_quota') ||
        lower.includes('exceeded your current quota') ||
        (lower.includes('429') && lower.includes('quota'))
    ) {
        return 'AI service is temporarily unavailable (credits exhausted). Please top up your quota and try again.';
    }

    return raw
        .replace(/\b(gpt-[a-z0-9-]+|claude-[a-z0-9-]+|gemini-[a-z0-9-]+)\b/gi, 'AI model')
        .replace(/\bmodel\s*=\s*[^,\s)]+/gi, 'model=AI model');
}

// Escape HTML to prevent XSS
function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// Close detail panel when clicking outside
document.addEventListener('click', (e) => {
    const panel = document.getElementById('detail-panel');
    if (panel.classList.contains('visible') && !panel.contains(e.target)) {
        // Check if click is on a table row
        if (!e.target.closest('.file-table tr')) {
            closeDetail();
        }
    }
});


// ── Diagnostic Drilldown Renderers ─────────────────────────────────────

function createAccordionSection(title, content, expanded) {
    var expandedClass = expanded ? ' expanded' : '';
    return '<div class="accordion-section">' +
        '<div class="accordion-header' + expandedClass + '" onclick="toggleAccordion(this)">' +
        '<span>' + escapeHtml(title) + '</span>' +
        '<span class="chevron">▶</span>' +
        '</div>' +
        '<div class="accordion-body' + expandedClass + '">' +
        '<div class="accordion-body-inner">' + content + '</div>' +
        '</div>' +
        '</div>';
}

function toggleAccordion(header) {
    header.classList.toggle('expanded');
    var body = header.nextElementSibling;
    if (body) body.classList.toggle('expanded');
}

function renderGateFailureSection(diagnostics, stages) {
    var gateFailed = diagnostics.gate_failed;
    var html = '';
    if (!stages || stages.length === 0) {
        html = '<p style="color:#64748b;">No gate information available.</p>';
        return html;
    }
    stages.forEach(function(stage) {
        var isFailed = gateFailed && stage.name === gateFailed;
        var isSuccess = stage.status === 'success';
        var dotColor = isFailed ? 'fail' : isSuccess ? 'pass' : (stage.status === 'warning' ? 'warning' : 'skip');
        var icon = isFailed ? '❌' : isSuccess ? '✅' : (stage.status === 'warning' ? '⚠️' : '⏭️');
        html += '<div class="gate-row ' + dotColor + '">';
        html += '<span>' + icon + '</span>';
        html += '<span style="font-weight:500;min-width:180px;">' + escapeHtml(stage.name) + '</span>';
        if (stage.detail) html += '<span style="color:#64748b;font-size:12px;">' + escapeHtml(stage.detail) + '</span>';
        html += '</div>';
    });
    if (gateFailed) {
        html += '<div style="margin-top:8px;padding:8px 12px;background:#fef2f2;border-radius:6px;font-size:13px;color:#991b1b;">';
        html += 'First failing gate: <strong>' + escapeHtml(gateFailed) + '</strong>';
        html += '</div>';
    }
    return html;
}

function renderCompilationErrorsSection(errors, truncated, paragraphBreakdown) {
    if (!errors || errors.length === 0) {
        return '<p style="color:#64748b;">No compilation errors.</p>';
    }
    var html = '';
    errors.forEach(function(err, idx) {
        html += '<div class="error-card">';
        if (err.java_file) {
            html += '<div class="error-file">' + escapeHtml(err.java_file);
            if (err.line != null) html += ':' + err.line;
            if (err.column != null) html += ':' + err.column;
            html += '</div>';
        }
        html += '<div class="error-msg">' + escapeHtml(err.message || '') + '</div>';
        if (err.explanation) {
            html += '<div style="color:#64748b;font-size:12px;margin-top:4px;padding-left:4px;">💡 ' + escapeHtml(err.explanation) + '</div>';
        }
        if (err.cobol_paragraph) {
            html += '<span class="cobol-trace">COBOL: ' + escapeHtml(err.cobol_paragraph) + '</span>';
            // §2.2 — Expandable COBOL source context
            html += renderErrorSourceContext(err.cobol_paragraph, paragraphBreakdown, idx);
        }
        html += '</div>';
    });
    if (truncated) {
        html += '<p style="color:#94a3b8;font-size:12px;text-align:center;">Showing first 20 errors (list truncated)</p>';
    }
    return html;
}

function renderSemanticGapsSection(gaps) {
    if (!gaps) {
        return '<p style="color:#64748b;">No semantic gap data available.</p>';
    }
    var pct = gaps.overall_coverage_pct || 0;
    var colorClass = pct >= 100 ? 'green' : pct >= 50 ? 'yellow' : 'red';
    var html = '<div style="margin-bottom:10px;">';
    html += '<span style="font-size:13px;color:#475569;">Overall Coverage: <strong>' + pct.toFixed(1) + '%</strong></span>';
    html += '<div class="coverage-bar"><div class="coverage-bar-fill ' + colorClass + '" style="width:' + Math.min(pct, 100) + '%;"></div></div>';
    html += '</div>';

    var missing = gaps.missing_operations || [];
    if (missing.length > 0) {
        html += '<div style="font-size:13px;color:#475569;margin-bottom:6px;">Missing Operations (' + missing.length + '):</div>';
        // Group by paragraph
        var grouped = {};
        missing.forEach(function(op) {
            var parts = op.split(':');
            var para = parts.length > 1 ? parts[0].trim() : 'Unknown';
            var operation = parts.length > 1 ? parts.slice(1).join(':').trim() : op;
            if (!grouped[para]) grouped[para] = [];
            grouped[para].push(operation);
        });
        Object.keys(grouped).forEach(function(para) {
            html += '<div style="margin:4px 0 2px 0;font-size:12px;font-weight:600;color:#1e293b;">' + escapeHtml(para) + '</div>';
            grouped[para].forEach(function(op) {
                html += '<div style="margin-left:12px;font-size:12px;color:#92400e;">• ' + escapeHtml(op) + '</div>';
            });
        });
    }

    if (gaps.warning_count > 0) {
        html += '<div style="margin-top:8px;font-size:12px;color:#b45309;">⚠️ ' + gaps.warning_count + ' warning(s)</div>';
    }
    return html;
}

function renderHealingSection(telemetry) {
    if (!telemetry) {
        return '<p style="color:#64748b;">No healing telemetry available.</p>';
    }
    var html = '<dl class="artifact-kv-grid">';
    html += _kvRow('Iterations Used', String(telemetry.iterations_used || 0));
    html += _kvRow('Initial Errors', String(telemetry.initial_error_count || 0));
    html += _kvRow('Final Errors', String(telemetry.final_error_count || 0));
    html += _kvRow('Oscillation Detected', telemetry.oscillation_detected ? '⚠️ Yes' : 'No');
    html += '</dl>';

    var families = telemetry.error_families || {};
    var familyKeys = Object.keys(families);
    if (familyKeys.length > 0) {
        html += '<div style="margin-top:10px;font-size:13px;font-weight:600;color:#475569;">Error Families</div>';
        familyKeys.forEach(function(fam) {
            html += '<div style="font-size:12px;margin:2px 0 2px 8px;color:#1e293b;">' + escapeHtml(fam) + ': ' + families[fam] + '</div>';
        });
    }

    var methods = telemetry.manual_review_methods || [];
    if (methods.length > 0) {
        html += '<div style="margin-top:10px;font-size:13px;font-weight:600;color:#475569;">Manual Review Methods</div>';
        methods.forEach(function(m) {
            html += '<span class="risk-chip">' + escapeHtml(m) + '</span>';
        });
    }
    return html;
}

function renderParagraphBreakdownSection(paragraphs, truncated) {
    if (!paragraphs || paragraphs.length === 0) {
        return '<p style="color:#64748b;">No paragraph breakdown available.</p>';
    }

    // §2.4 — Paragraph Heatmap (above the table)
    var html = renderParagraphHeatmap(paragraphs);

    html += '<div class="paragraph-row header">';
    html += '<span>Paragraph</span><span>Coverage</span><span>Matched</span><span>Status</span><span>Missing</span>';
    html += '</div>';

    paragraphs.forEach(function(p) {
        var pct = p.coverage_pct || 0;
        var colorClass = pct >= 100 ? 'green' : pct >= 50 ? 'yellow' : 'red';
        html += '<div class="paragraph-row ' + colorClass + '">';
        html += '<span style="font-weight:500;word-break:break-all;">' + escapeHtml(p.paragraph_name) + '</span>';
        html += '<span>' + pct.toFixed(1) + '%</span>';
        html += '<span>' + (p.matched || 0) + '/' + (p.total || 0) + '</span>';
        html += '<span>' + (p.is_valid ? '✅' : '❌') + '</span>';
        var missing = (p.missing_operations || []);
        html += '<span style="font-size:11px;color:#92400e;">' + (missing.length > 0 ? missing.map(escapeHtml).join(', ') : '—') + '</span>';
        html += '</div>';
    });

    if (truncated) {
        html += '<p style="color:#94a3b8;font-size:12px;text-align:center;">Showing first 50 paragraphs (list truncated)</p>';
    }
    return html;
}

function renderDiagnosticView(file) {
    var diag = file.diagnostics;
    if (!diag) return '';

    var gateFailed = diag.gate_failed;
    var html = '';

    // Retry button for failed/partial rows, or success rows that still have compile debt
    if (file.status === 'failed' || file.status === 'partial' || hasVisibleCompilationErrors(file)) {
        html += renderRetryButton(file, diag);
    }

    // Determine which section to auto-expand based on first failing gate
    var expandGate = true;
    var expandCompilation = (gateFailed === 'Compilation (Gate D)');
    var expandTesting = (gateFailed === 'Testing (Gate E)');
    var expandSemantic = false;
    var expandHealing = false;
    var expandParagraph = false;

    // Gate Failure section (always expanded)
    html += createAccordionSection(
        '🚦 Gate Pipeline',
        renderGateFailureSection(diag, file.stages),
        expandGate
    );

    // Compilation Errors
    if (diag.compilation_errors && diag.compilation_errors.length > 0) {
        html += createAccordionSection(
            '❌ Compilation Errors (' + diag.compilation_errors.length + ')',
            renderCompilationErrorsSection(diag.compilation_errors, diag.compilation_errors_truncated, diag.paragraph_breakdown),
            expandCompilation
        );
    }

    // Semantic Gaps
    if (diag.semantic_gaps) {
        html += createAccordionSection(
            '🔍 Semantic Gaps',
            renderSemanticGapsSection(diag.semantic_gaps),
            expandSemantic
        );
    }

    // Healing Attempts
    if (diag.healing_telemetry) {
        html += createAccordionSection(
            '🔧 Healing Attempts',
            renderHealingSection(diag.healing_telemetry),
            expandHealing
        );
    }

    // Paragraph Breakdown
    if (diag.paragraph_breakdown && diag.paragraph_breakdown.length > 0) {
        html += createAccordionSection(
            '📊 Paragraph Breakdown (' + diag.paragraph_breakdown.length + ')',
            renderParagraphBreakdownSection(diag.paragraph_breakdown, diag.paragraph_breakdown_truncated),
            expandParagraph
        );
    }

    // Test Summary
    if (diag.test_summary) {
        var ts = diag.test_summary;
        var tsHtml = '<dl class="artifact-kv-grid">';
        tsHtml += _kvRow('Tests Run', String(ts.tests_run || 0));
        tsHtml += _kvRow('Failures', String(ts.failures || 0));
        tsHtml += _kvRow('Errors', String(ts.errors || 0));
        tsHtml += '</dl>';
        if (ts.maven_output_snippet) {
            tsHtml += '<pre style="background:#1e1e1e;color:#d4d4d4;padding:10px;border-radius:6px;font-size:11px;max-height:200px;overflow:auto;white-space:pre-wrap;margin-top:8px;">' + escapeHtml(ts.maven_output_snippet) + '</pre>';
        }
        html += createAccordionSection(
            '🧪 Test Summary',
            tsHtml,
            expandTesting
        );
    }

    // §2.10 — Retry History Timeline
    if (diag.retry_history && diag.retry_history.length > 0) {
        html += createAccordionSection(
            '📜 Retry History (' + diag.retry_history.length + ')',
            renderRetryHistorySection(diag.retry_history),
            false
        );
    }

    return html;
}

// ── Retry Conversion Functions ─────────────────────────────────────────

/**
 * Map gate_failed to auto-detected strategy label.
 */
function _autoDetectStrategy(gateFailed) {
    if (!gateFailed) return 'full_pipeline';
    var lower = gateFailed.toLowerCase();
    if (lower.includes('gate b') || lower.includes('gate a')) return 'full_pipeline';
    if (lower.includes('gate c')) return 'from_gate_b';
    if (lower.includes('gate d') || lower.includes('compilation')) return 'from_gate_b_enhanced';
    if (lower.includes('gate e') || lower.includes('testing')) return 'gate_e_only';
    return 'full_pipeline';
}

var _STRATEGY_LABELS = {
    'full_pipeline': 'Full Pipeline (A→E)',
    'from_gate_b': 'From Gate B',
    'from_gate_b_enhanced': 'From Gate B (Enhanced)',
    'gate_e_only': 'Gate E Only (Tests)',
    'method_level': 'Method-Level (Targeted)',
};

/**
 * Render retry button with strategy dropdown for failed/partial files.
 */
function renderRetryButton(file, diagnostics) {
    var autoStrategy = _autoDetectStrategy(diagnostics ? diagnostics.gate_failed : null);
    var autoLabel = _STRATEGY_LABELS[autoStrategy] || autoStrategy;
    var programName = file.name.replace(/\.[^.]+$/, '');
    var retryCount = (diagnostics && diagnostics.retry_count) || 0;
    var diminishingReturns = retryCount >= 3;

    var html = '<div class="retry-action-bar" id="retry-bar-' + escapeHtml(programName) + '">';

    // §1.5 — Diminishing returns warning
    if (diminishingReturns) {
        html += '<div style="width:100%;margin-bottom:8px;padding:8px 12px;background:#fef3c7;border:1px solid #f59e0b;border-radius:6px;font-size:13px;color:#92400e;">';
        html += '⚠️ 3+ retries with no improvement. Manual intervention recommended.';
        html += '</div>';
    }

    html += '<button class="retry-btn" id="retry-btn-' + escapeHtml(programName) + '" ';
    if (diminishingReturns) html += 'disabled ';
    html += 'onclick="handleRetryClick(\'' + escapeHtml(programName) + '\')">';
    html += '<span class="retry-btn-icon">🔄</span> Retry — ' + escapeHtml(autoLabel);
    html += '</button>';

    // Strategy override dropdown (always enabled — allows override even when button is disabled)
    html += '<select class="retry-strategy-dropdown" id="retry-strategy-' + escapeHtml(programName) + '" ';
    html += 'onchange="onRetryStrategyChange(\'' + escapeHtml(programName) + '\')">';
    html += '<option value="">Auto (' + escapeHtml(autoLabel) + ')</option>';
    Object.keys(_STRATEGY_LABELS).forEach(function(key) {
        var selected = '';
        html += '<option value="' + key + '"' + selected + '>' + escapeHtml(_STRATEGY_LABELS[key]) + '</option>';
    });
    html += '</select>';
    html += '</div>';

    return html;
}

function onRetryStrategyChange(programName) {
    var select = document.getElementById('retry-strategy-' + programName);
    var btn = document.getElementById('retry-btn-' + programName);
    if (!select || !btn) return;
    var val = select.value;
    var label = val ? _STRATEGY_LABELS[val] : _STRATEGY_LABELS[_autoDetectStrategy(null)];
    btn.innerHTML = '<span class="retry-btn-icon">🔄</span> Retry — ' + escapeHtml(label || val);
    // Re-enable button when user explicitly picks a strategy override
    if (val) {
        btn.disabled = false;
    }
}

/**
 * Handle retry button click — POST to analysis engine, manage UI state.
 */
async function handleRetryClick(programName) {
    if (!currentProjectId) return;

    var btn = document.getElementById('retry-btn-' + programName);
    var bar = document.getElementById('retry-bar-' + programName);
    var select = document.getElementById('retry-strategy-' + programName);
    var strategy = select ? select.value : null;

    // Disable button, show spinner
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="retry-spinner"></span> Retrying...';
    }

    try {
        var headers = { 'Content-Type': 'application/json' };
        try {
            var sessionId = localStorage.getItem('shiftscripts_session_id');
            if (sessionId) headers['X-Session-ID'] = sessionId;
        } catch (e) {}

        var body = { program_name: programName };
        if (strategy) body.strategy = strategy;

        var response = await fetch(
            '/api/v1/cobol/' + currentProjectId + '/retry-program',
            { method: 'POST', headers: headers, body: JSON.stringify(body) }
        );

        if (response.status === 401) {
            window.location.href = '/?logout=1';
            return;
        }

        var result = await response.json();

        if (response.ok && result.success) {
            showToast('Retry succeeded for ' + programName, 'success');
        } else {
            var errMsg = result.detail || result.error || 'Retry failed';
            showToast('Retry failed: ' + errMsg, 'error');
        }

        // Show comparison card regardless of success/failure (before/after is always useful)
        if (result.comparison && bar) {
            // §1.6 — Attach regression_detected flag to comparison for display
            if (result.regression_detected) {
                result.comparison.regression_detected = true;
            }
            var compCard = renderComparisonCard(result.comparison, programName);
            var compDiv = document.getElementById('retry-comparison-' + programName);
            if (!compDiv) {
                compDiv = document.createElement('div');
                compDiv.id = 'retry-comparison-' + programName;
                bar.parentNode.insertBefore(compDiv, bar.nextSibling);
            }
            compDiv.innerHTML = compCard;
        }
    } catch (err) {
        showToast('Retry error: ' + err.message, 'error');
    } finally {
        // Re-enable button
        if (btn) {
            btn.disabled = false;
            var autoLabel = _STRATEGY_LABELS[strategy || _autoDetectStrategy(null)] || 'Full Pipeline';
            btn.innerHTML = '<span class="retry-btn-icon">🔄</span> Retry — ' + escapeHtml(autoLabel);
        }
        // Reload dashboard to reflect updated counts and statuses
        loadConversionStatus();
    }
}

/**
 * Render before/after comparison card.
 */
function renderComparisonCard(comparison, programName) {
    if (!comparison || !comparison.before || !comparison.after) return '';
    var before = comparison.before;
    var after = comparison.after;

    var html = '<div class="retry-comparison-card">';

    // §1.6 — Regression warning (shown when retry result includes regression_detected)
    if (comparison.regression_detected) {
        html += '<div style="padding:10px 14px;margin-bottom:12px;background:#fef2f2;border:1px solid #fecaca;border-radius:6px;font-size:13px;color:#991b1b;">';
        html += '⚠️ Retry introduced new errors. Consider reverting to the previous version.';
        html += '</div>';
        // Rollback / Keep action buttons (Req 7.1)
        if (programName) {
            html += '<div class="rollback-actions" id="rollback-actions-' + escapeHtml(programName) + '" style="display:flex;gap:8px;margin-bottom:14px;">';
            html += '<button id="rollback-btn-' + escapeHtml(programName) + '" onclick="handleRollbackClick(\'' + escapeHtml(programName) + '\')" style="padding:8px 16px;border:none;border-radius:6px;background:#dc2626;color:#fff;font-size:13px;font-weight:600;cursor:pointer;">⏪ Rollback to Previous</button>';
            html += '<button id="keep-btn-' + escapeHtml(programName) + '" onclick="handleKeepClick(\'' + escapeHtml(programName) + '\')" style="padding:8px 16px;border:none;border-radius:6px;background:#16a34a;color:#fff;font-size:13px;font-weight:600;cursor:pointer;">✅ Keep Current</button>';
            html += '</div>';
        }
    }

    html += '<h4 style="margin:0 0 12px 0;font-size:14px;color:#1e293b;">📊 Before / After Comparison</h4>';
    html += '<table style="width:100%;border-collapse:collapse;font-size:13px;">';
    html += '<thead><tr style="background:#f8fafc;"><th style="padding:8px;text-align:left;">Metric</th><th style="padding:8px;text-align:center;">Before</th><th style="padding:8px;text-align:center;">After</th><th style="padding:8px;text-align:center;">Delta</th></tr></thead>';
    html += '<tbody>';

    // Gate Failed
    html += '<tr><td style="padding:8px;">Gate Failed</td>';
    html += '<td style="padding:8px;text-align:center;color:#ef4444;">' + escapeHtml(before.gate_failed || 'None') + '</td>';
    html += '<td style="padding:8px;text-align:center;color:' + (after.gate_failed ? '#ef4444' : '#22c55e') + ';">' + escapeHtml(after.gate_failed || 'None') + '</td>';
    html += '<td style="padding:8px;text-align:center;">' + (after.gate_failed ? '—' : '✅') + '</td></tr>';

    // Compilation Errors
    var errBefore = before.compilation_error_count || 0;
    var errAfter = after.compilation_error_count || 0;
    var errDelta = errAfter - errBefore;
    var errColor = errDelta < 0 ? '#22c55e' : errDelta > 0 ? '#ef4444' : '#64748b';
    var errArrow = errDelta < 0 ? ' ↓' : errDelta > 0 ? ' ↑' : '';
    html += '<tr><td style="padding:8px;">Compilation Errors</td>';
    html += '<td style="padding:8px;text-align:center;font-weight:600;">' + errBefore + '</td>';
    html += '<td style="padding:8px;text-align:center;font-weight:600;">' + errAfter + '</td>';
    html += '<td style="padding:8px;text-align:center;color:' + errColor + ';font-weight:600;">' + (errDelta > 0 ? '+' : '') + errDelta + errArrow + '</td></tr>';

    // Semantic Coverage
    var covBefore = (before.semantic_coverage_pct || 0).toFixed(1);
    var covAfter = (after.semantic_coverage_pct || 0).toFixed(1);
    var covDelta = (after.semantic_coverage_pct || 0) - (before.semantic_coverage_pct || 0);
    var covColor = covDelta > 0 ? '#22c55e' : covDelta < 0 ? '#ef4444' : '#64748b';
    var covArrow = covDelta > 0 ? ' ↑' : covDelta < 0 ? ' ↓' : '';
    html += '<tr><td style="padding:8px;">Semantic Coverage</td>';
    html += '<td style="padding:8px;text-align:center;">' + covBefore + '%</td>';
    html += '<td style="padding:8px;text-align:center;">' + covAfter + '%</td>';
    html += '<td style="padding:8px;text-align:center;color:' + covColor + ';">' + covDelta.toFixed(1) + '%' + covArrow + '</td></tr>';

    // Test Pass Count
    var testBefore = before.test_pass_count || 0;
    var testAfter = after.test_pass_count || 0;
    var testDelta = testAfter - testBefore;
    var testColor = testDelta > 0 ? '#22c55e' : testDelta < 0 ? '#ef4444' : '#64748b';
    var testArrow = testDelta > 0 ? ' ↑' : testDelta < 0 ? ' ↓' : '';
    html += '<tr><td style="padding:8px;">Tests Passed</td>';
    html += '<td style="padding:8px;text-align:center;">' + testBefore + '</td>';
    html += '<td style="padding:8px;text-align:center;">' + testAfter + '</td>';
    html += '<td style="padding:8px;text-align:center;color:' + testColor + ';">' + testDelta + testArrow + '</td></tr>';

    html += '</tbody></table>';

    // Error Type Breakdown (before vs after)
    var beforeTypes = before.error_types || {};
    var afterTypes = after.error_types || {};
    var allTypes = {};
    Object.keys(beforeTypes).forEach(function(t) { allTypes[t] = true; });
    Object.keys(afterTypes).forEach(function(t) { allTypes[t] = true; });
    var typeKeys = Object.keys(allTypes).sort();

    if (typeKeys.length > 0) {
        html += '<div style="margin-top:14px;border-top:1px solid #e2e8f0;padding-top:12px;">';
        html += '<div style="font-size:13px;font-weight:600;color:#475569;margin-bottom:8px;">🔍 Error Type Breakdown</div>';
        html += '<div style="display:flex;flex-wrap:wrap;gap:6px;">';
        typeKeys.forEach(function(etype) {
            var bCount = beforeTypes[etype] || 0;
            var aCount = afterTypes[etype] || 0;
            var delta = aCount - bCount;
            var chipBg, chipColor;
            if (aCount === 0) {
                chipBg = '#f0fdf4'; chipColor = '#16a34a'; // resolved
            } else if (delta > 0) {
                chipBg = '#fef2f2'; chipColor = '#dc2626'; // worse
            } else if (delta < 0) {
                chipBg = '#f0fdf4'; chipColor = '#16a34a'; // improved
            } else {
                chipBg = '#f8fafc'; chipColor = '#64748b'; // unchanged
            }
            var label = escapeHtml(etype) + ': ' + bCount + ' → ' + aCount;
            if (aCount === 0 && bCount > 0) label += ' ✅';
            else if (delta < 0) label += ' ↓';
            else if (delta > 0) label += ' ↑';
            html += '<span style="display:inline-block;padding:4px 10px;border-radius:12px;font-size:12px;font-weight:500;background:' + chipBg + ';color:' + chipColor + ';border:1px solid ' + chipColor + '22;">' + label + '</span>';
        });
        html += '</div></div>';
    }

    html += '</div>';
    return html;
}

/**
 * Show a toast notification.
 */
function showToast(message, type) {
    // Remove existing toast
    var existing = document.querySelector('.toast');
    if (existing) existing.remove();

    var toast = document.createElement('div');
    toast.className = 'toast toast-' + (type || 'info');
    toast.textContent = message;
    document.body.appendChild(toast);

    // Trigger animation
    requestAnimationFrame(function() {
        toast.classList.add('toast-visible');
    });

    // Auto-dismiss after 5 seconds
    setTimeout(function() {
        toast.classList.remove('toast-visible');
        setTimeout(function() { toast.remove(); }, 300);
    }, 5000);
}

// ── §2.10 — Retry History Timeline ─────────────────────────────────────

function renderRetryHistorySection(history) {
    if (!history || history.length === 0) {
        return '<p style="color:#64748b;">No retry history available.</p>';
    }
    var html = '<div style="position:relative;padding-left:24px;">';
    // Vertical timeline line
    html += '<div style="position:absolute;left:9px;top:4px;bottom:4px;width:2px;background:#e2e8f0;"></div>';
    history.forEach(function(entry) {
        var isSuccess = (entry.status || '').toUpperCase() === 'CONVERTED';
        var isFailed = (entry.status || '').toUpperCase() === 'FAILED';
        var dotColor = isSuccess ? '#22c55e' : isFailed ? '#ef4444' : '#94a3b8';
        var statusLabel = isSuccess ? 'CONVERTED' : isFailed ? 'FAILED' : (entry.status || 'UNKNOWN');
        var actionLabel = entry.action === 'retry' ? 'Retry' : 'Convert';
        var ts = entry.timestamp || '';
        // Format timestamp for display
        if (ts) {
            try {
                var d = new Date(ts);
                if (!isNaN(d.getTime())) {
                    ts = d.toLocaleString();
                }
            } catch (e) {}
        }
        html += '<div style="position:relative;margin-bottom:12px;">';
        // Dot
        html += '<div style="position:absolute;left:-20px;top:4px;width:12px;height:12px;border-radius:50%;background:' + dotColor + ';border:2px solid #fff;box-shadow:0 0 0 1px ' + dotColor + ';"></div>';
        // Content
        html += '<div style="font-size:13px;">';
        html += '<span style="font-weight:600;color:#1e293b;">' + escapeHtml(actionLabel) + '</span>';
        if (entry.strategy) {
            html += ' <span style="color:#64748b;">(' + escapeHtml(entry.strategy) + ')</span>';
        }
        html += ' — <span style="color:' + dotColor + ';font-weight:500;">' + escapeHtml(statusLabel) + '</span>';
        if (ts) {
            html += '<div style="font-size:11px;color:#94a3b8;margin-top:2px;">' + escapeHtml(ts) + '</div>';
        }
        html += '</div></div>';
    });
    html += '</div>';
    return html;
}

// ── §2.8 — Batch Retry All Failed Programs ────────────────────────────

function renderBatchRetryButton() {
    var failedPrograms = allFiles.filter(function(f) {
        if (!f.diagnostics) return false;
        return f.status === 'partial' || f.status === 'failed' || hasVisibleCompilationErrors(f);
    });
    if (failedPrograms.length === 0) return '';

    var html = '<div style="margin-bottom:16px;">';
    html += '<button class="batch-retry-btn" id="batch-retry-btn" onclick="handleBatchRetry()">';
    html += '🔄 Retry All Failed (' + failedPrograms.length + ')';
    html += '</button>';
    html += '<span id="batch-retry-progress" style="margin-left:12px;font-size:13px;color:#64748b;"></span>';
    html += '</div>';
    return html;
}

async function handleBatchRetry() {
    if (!currentProjectId) return;

    var failedPrograms = allFiles.filter(function(f) {
        if (!f.diagnostics) return false;
        return f.status === 'partial' || f.status === 'failed' || hasVisibleCompilationErrors(f);
    });
    if (failedPrograms.length === 0) {
        showToast('No failed programs to retry', 'info');
        return;
    }

    var btn = document.getElementById('batch-retry-btn');
    var progressEl = document.getElementById('batch-retry-progress');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="retry-spinner"></span> Retrying...';
    }

    var successCount = 0;
    var failCount = 0;

    for (var i = 0; i < failedPrograms.length; i++) {
        var file = failedPrograms[i];
        var programName = file.name.replace(/\.[^.]+$/, '');
        if (progressEl) {
            progressEl.textContent = 'Retrying ' + (i + 1) + '/' + failedPrograms.length + ': ' + programName + '...';
        }

        try {
            var headers = { 'Content-Type': 'application/json' };
            try {
                var sessionId = localStorage.getItem('shiftscripts_session_id');
                if (sessionId) headers['X-Session-ID'] = sessionId;
            } catch (e) {}

            var response = await fetch(
                '/api/v1/cobol/' + currentProjectId + '/retry-program',
                { method: 'POST', headers: headers, body: JSON.stringify({ program_name: programName }) }
            );

            if (response.status === 401) {
                window.location.href = '/?logout=1';
                return;
            }

            var result = await response.json();
            if (response.ok && result.success) {
                successCount++;
            } else {
                failCount++;
            }
        } catch (err) {
            failCount++;
        }
    }

    // Summary toast
    var summary = 'Batch retry complete: ' + successCount + ' succeeded, ' + failCount + ' failed';
    showToast(summary, failCount === 0 ? 'success' : 'info');

    // Re-enable button and clear progress
    if (btn) {
        btn.disabled = false;
        btn.innerHTML = '🔄 Retry All Failed (' + failedPrograms.length + ')';
    }
    if (progressEl) progressEl.textContent = '';

    // Reload status to reflect changes
    loadConversionStatus();
}

// ── §2.9 — Export Diagnostic Report ────────────────────────────────────

function exportDiagnosticReport() {
    if (!allFiles || allFiles.length === 0) {
        showToast('No data to export', 'info');
        return;
    }

    var lines = [];
    lines.push('# Conversion Diagnostic Report');
    lines.push('');
    lines.push('Generated: ' + new Date().toISOString());
    if (currentProjectId) {
        lines.push('Project ID: ' + currentProjectId);
    }
    lines.push('');

    // Project summary
    var cobolCount = document.getElementById('cobol-count') ? document.getElementById('cobol-count').textContent : '0';
    var copybookCount = document.getElementById('copybook-count') ? document.getElementById('copybook-count').textContent : '0';
    var jclCount = document.getElementById('jcl-count') ? document.getElementById('jcl-count').textContent : '0';
    lines.push('## Project Summary');
    lines.push('');
    lines.push('| Metric | Count |');
    lines.push('|--------|-------|');
    lines.push('| COBOL Programs | ' + cobolCount + ' |');
    lines.push('| Copybooks | ' + copybookCount + ' |');
    lines.push('| JCL Scripts | ' + jclCount + ' |');
    lines.push('');

    // Output summary
    var successCount = document.getElementById('success-count') ? document.getElementById('success-count').textContent : '0';
    var partialCount = document.getElementById('partial-count') ? document.getElementById('partial-count').textContent : '0';
    var failedCount = document.getElementById('failed-count') ? document.getElementById('failed-count').textContent : '0';
    lines.push('## Conversion Results');
    lines.push('');
    lines.push('| Status | Count |');
    lines.push('|--------|-------|');
    lines.push('| Successful | ' + successCount + ' |');
    lines.push('| Partial | ' + partialCount + ' |');
    lines.push('| Failed | ' + failedCount + ' |');
    lines.push('');

    // Per-program details
    lines.push('## Per-Program Status');
    lines.push('');

    allFiles.forEach(function(file) {
        if (file.type === 'copybook') return; // skip dependencies

        lines.push('### ' + file.name);
        lines.push('');
        lines.push('- **Status:** ' + (file.status || 'unknown'));
        if (file.issue) {
            lines.push('- **Issue:** ' + file.issue);
        }

        var diag = file.diagnostics;
        if (!diag) {
            lines.push('');
            return;
        }

        // Quality score
        if (diag.quality_score != null) {
            lines.push('- **Quality Score:** ' + diag.quality_score + '/100');
        }

        // Gate failed
        if (diag.gate_failed) {
            lines.push('- **First Failing Gate:** ' + diag.gate_failed);
        }

        // Compilation errors
        var compErrors = diag.compilation_errors || [];
        if (compErrors.length > 0) {
            lines.push('');
            lines.push('**Compilation Errors (' + compErrors.length + '):**');
            lines.push('');
            compErrors.forEach(function(err) {
                var loc = err.java_file || '';
                if (err.line) loc += ':' + err.line;
                var msg = err.message || '';
                var explanation = err.explanation || '';
                lines.push('- `' + loc + '` ' + msg);
                if (explanation) {
                    lines.push('  - _' + explanation + '_');
                }
                if (err.cobol_paragraph) {
                    lines.push('  - COBOL paragraph: `' + err.cobol_paragraph + '`');
                }
            });
        }

        // Semantic coverage
        if (diag.semantic_gaps) {
            lines.push('');
            lines.push('**Semantic Coverage:** ' + (diag.semantic_gaps.overall_coverage_pct || 0).toFixed(1) + '%');
            var missing = diag.semantic_gaps.missing_operations || [];
            if (missing.length > 0) {
                lines.push('');
                lines.push('Missing operations: ' + missing.join(', '));
            }
        }

        // Healing telemetry
        if (diag.healing_telemetry) {
            var ht = diag.healing_telemetry;
            lines.push('');
            lines.push('**Healing:** ' + (ht.iterations_used || 0) + ' iterations, ' +
                (ht.initial_error_count || 0) + ' → ' + (ht.final_error_count || 0) + ' errors' +
                (ht.oscillation_detected ? ' (oscillation detected)' : ''));
        }

        // Paragraph breakdown
        var paragraphs = diag.paragraph_breakdown || [];
        if (paragraphs.length > 0) {
            lines.push('');
            lines.push('**Paragraph Breakdown:**');
            lines.push('');
            lines.push('| Paragraph | Coverage | Matched | Status |');
            lines.push('|-----------|----------|---------|--------|');
            paragraphs.forEach(function(p) {
                lines.push('| ' + (p.paragraph_name || '') + ' | ' +
                    (p.coverage_pct || 0).toFixed(1) + '% | ' +
                    (p.matched || 0) + '/' + (p.total || 0) + ' | ' +
                    (p.is_valid ? 'Valid' : 'Invalid') + ' |');
            });
        }

        // Retry history
        var retryHistory = diag.retry_history || [];
        if (retryHistory.length > 0) {
            lines.push('');
            lines.push('**Retry History (' + retryHistory.length + ' entries):**');
            lines.push('');
            retryHistory.forEach(function(h) {
                var ts = h.timestamp || '';
                var action = h.action === 'retry' ? 'Retry' : 'Convert';
                var strategy = h.strategy ? ' (' + h.strategy + ')' : '';
                lines.push('- ' + ts + ' — ' + action + strategy + ' → ' + (h.status || 'UNKNOWN'));
            });
        }

        lines.push('');
    });

    // Generate and download
    var content = lines.join('\n');
    var blob = new Blob([content], { type: 'text/markdown;charset=utf-8' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = 'conversion_report_' + (currentProjectId || 'unknown') + '.md';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    showToast('Report exported', 'success');
}

// ── Conversion Health Card (inline in Conversion Status page) ──────────

function renderHealthCardInline(card) {
    // Find or create the health card container
    var container = document.getElementById('conversion-health-card-section');
    if (!container) {
        // Insert before the file table
        var dashContent = document.getElementById('dashboard-content');
        if (!dashContent) return;
        container = document.createElement('div');
        container.id = 'conversion-health-card-section';
        container.style.margin = '24px 0';
        // Insert after output counts, before file table
        var fileSection = document.getElementById('file-status-section') || dashContent.querySelector('.file-table-container');
        if (fileSection) {
            dashContent.insertBefore(container, fileSection);
        } else {
            dashContent.appendChild(container);
        }
    }

    var overall = card.overall_status || 'needs_attention';
    var overallLabel = overall === 'healthy' ? '💚 Healthy' :
                       overall === 'needs_review' ? '🟡 Needs Review' : '🔴 Needs Attention';
    var overallColor = overall === 'healthy' ? '#22c55e' :
                       overall === 'needs_review' ? '#f59e0b' : '#ef4444';

    var summary = card.summary || {};
    var gates = card.gates || [];

    var html = '<div style="background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:20px;margin-bottom:24px;">';
    html += '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px;">';
    html += '<h3 style="margin:0;font-size:18px;color:#1e293b;">Conversion Health Card</h3>';
    html += '<span style="background:' + overallColor + ';color:#fff;padding:4px 12px;border-radius:16px;font-size:13px;font-weight:600;">' + overallLabel + '</span>';
    html += '</div>';

    // Summary tiles
    html += '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(100px,1fr));gap:10px;margin-bottom:16px;">';
    html += _hcTile('Programs', summary.programs_converted || 0, '#64748b');
    html += _hcTile('Compile', summary.compile_success ? 'PASS' : 'FAIL', summary.compile_success ? '#22c55e' : '#ef4444');
    html += _hcTile('IR Coverage', (summary.semantic_coverage_pct || 0) + '%', summary.semantic_coverage_pct >= 80 ? '#22c55e' : '#f59e0b');
    html += _hcTile('Tests', summary.tests_passed === true ? 'PASS' : summary.tests_passed === false ? 'FAIL' : 'N/A', summary.tests_passed ? '#22c55e' : '#94a3b8');
    html += _hcTile('LLM Calls', summary.total_llm_calls || 0, '#64748b');
    html += _hcTile('Stubs', summary.total_stubs || 0, summary.total_stubs === 0 ? '#22c55e' : '#f59e0b');
    html += '</div>';

    // Gate rows
    html += '<div style="border-top:1px solid #e2e8f0;padding-top:12px;">';
    html += '<div style="font-size:13px;font-weight:600;color:#475569;text-transform:uppercase;letter-spacing:0.5px;margin-bottom:8px;">Gate-by-Gate Status</div>';
    gates.forEach(function(g) {
        var icon = g.status === 'pass' ? '✅' : g.status === 'warning' ? '⚠️' : g.status === 'fail' ? '❌' : '⏭️';
        html += '<div style="display:flex;align-items:center;gap:8px;padding:6px 0;border-bottom:1px solid #f1f5f9;font-size:13px;">';
        html += '<span>' + icon + '</span>';
        html += '<span style="font-weight:600;color:#1e293b;min-width:180px;">' + _escHtml(g.gate) + '</span>';
        html += '<span style="color:#64748b;">' + _escHtml(g.detail || '') + '</span>';
        html += '</div>';
        // Show items if any
        if (g.items && g.items.length) {
            g.items.slice(0, 5).forEach(function(item) {
                html += '<div style="font-size:12px;color:#92400e;padding:2px 0 2px 32px;">' + _escHtml(typeof item === 'string' ? item : JSON.stringify(item)) + '</div>';
            });
        }
    });
    html += '</div>';
    html += '</div>';

    container.innerHTML = html;
}

function _hcTile(label, value, color) {
    return '<div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:10px;text-align:center;">' +
        '<div style="font-size:20px;font-weight:700;color:' + color + ';">' + _escHtml(String(value)) + '</div>' +
        '<div style="font-size:11px;color:#64748b;margin-top:2px;text-transform:uppercase;letter-spacing:0.5px;">' + _escHtml(label) + '</div>' +
        '</div>';
}

function _escHtml(str) {
    var div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}


// ══════════════════════════════════════════════════════════════════════
// Tab System + Conversion Artifacts
// ══════════════════════════════════════════════════════════════════════

let artifactsData = null;   // cached response from /conversion-artifacts
let artifactsLoaded = false;

// ── Tab switching ────────────────────────────────────────────────────
document.querySelectorAll('.tab-btn').forEach(function(btn) {
    btn.addEventListener('click', function() {
        var tabId = btn.getAttribute('data-tab');
        // Deactivate all
        document.querySelectorAll('.tab-btn').forEach(function(b) {
            b.classList.remove('active');
            b.setAttribute('aria-selected', 'false');
        });
        document.querySelectorAll('.tab-panel').forEach(function(p) {
            p.classList.remove('active');
        });
        // Activate clicked
        btn.classList.add('active');
        btn.setAttribute('aria-selected', 'true');
        var panel = document.getElementById('tab-' + tabId);
        if (panel) panel.classList.add('active');

        // Lazy-load artifacts on first non-overview tab click
        if (tabId !== 'overview' && !artifactsLoaded) {
            loadConversionArtifacts();
        }
    });
});

// ── Fetch artifacts from API ─────────────────────────────────────────
async function loadConversionArtifacts() {
    if (artifactsLoaded) return;
    artifactsLoaded = true; // prevent double-fetch

    try {
        var apiUrl = '/api/v1/cobol/' + currentProjectId + '/conversion-artifacts';
        var headers = {};
        try {
            var sessionId = localStorage.getItem('shiftscripts_session_id');
            if (sessionId) headers['X-Session-ID'] = sessionId;
        } catch (e) {}

        var response = await fetch(apiUrl, { headers: headers });
        if (response.status === 401) { window.location.href = '/?logout=1'; return; }
        if (!response.ok) throw new Error(response.statusText);

        artifactsData = await response.json();
        renderConversionReportTab(artifactsData.conversion_report);
        renderGateDetailsTab(artifactsData.gate_d_feedback, artifactsData.conversion_report);
        renderPlanningTab(artifactsData.planning_phase);
        setupRawJsonTab();
    } catch (err) {
        console.error('Failed to load conversion artifacts:', err);
        ['conv-report-loading', 'gate-details-loading', 'planning-loading'].forEach(function(id) {
            var el = document.getElementById(id);
            if (el) el.textContent = 'Could not load data: ' + err.message;
        });
    }
}

// ── Render: Conversion Report tab ────────────────────────────────────
function renderConversionReportTab(report) {
    var loading = document.getElementById('conv-report-loading');
    var content = document.getElementById('conv-report-content');
    if (!report) { loading.textContent = 'No conversion report available. Run a conversion first.'; return; }
    loading.style.display = 'none';
    content.style.display = 'block';

    var html = '';

    // Pipeline summary
    html += '<div class="artifact-section">';
    html += '<h3>🔄 Pipeline Summary</h3>';
    html += '<dl class="artifact-kv-grid">';
    html += _kvRow('Pipeline Run ID', report.pipeline_run_id || '—');
    html += _kvRow('Maven Topology', report.maven_topology || '—');
    html += _kvRow('Architecture Lint Violations', String(report.architecture_lint_count || 0));
    if (report.quality_gate_abort_reason) {
        html += _kvRow('Quality Gate Abort', report.quality_gate_abort_reason);
    }
    html += '</dl></div>';

    // Runtime policy
    if (report.runtime_policy) {
        var rp = report.runtime_policy;
        html += '<div class="artifact-section">';
        html += '<h3>⚙️ Runtime Policy</h3>';
        html += '<dl class="artifact-kv-grid">';
        html += _kvRow('Environment', rp.environment || '—');
        html += _kvRow('Allow LLM', rp.allow_llm === true ? '✅ Yes' : '❌ No');
        html += _kvRow('Allow External HTTP', rp.allow_external_dependency_discovery_http === true ? '✅ Yes' : '❌ No');
        html += _kvRow('Block on Fallback IR', rp.block_conversion_on_fallback_ir === true ? '✅ Yes' : '❌ No');
        html += '</dl></div>';
    }

    // Program outcomes
    var outcomes = report.program_outcomes || {};
    var progNames = Object.keys(outcomes);
    if (progNames.length > 0) {
        html += '<div class="artifact-section">';
        html += '<h3>📦 Program Outcomes (' + progNames.length + ')</h3>';
        progNames.forEach(function(name) {
            var o = outcomes[name];
            var stopShip = o.stop_ship;
            var icon = stopShip ? '🛑' : '✅';
            html += '<div class="gate-row ' + (stopShip ? 'fail' : 'pass') + '">';
            html += '<span>' + icon + '</span>';
            html += '<span style="font-weight:600;min-width:160px;">' + escapeHtml(name) + '</span>';
            if (stopShip) {
                html += '<span style="color:#c62828;">' + escapeHtml(o.stop_ship_reason || 'Stop-ship flagged') + '</span>';
            } else {
                html += '<span style="color:#2e7d32;">Conversion OK</span>';
            }
            if (o.quarantine_recommended) html += '<span class="risk-chip">Quarantine recommended</span>';
            html += '</div>';
        });
        html += '</div>';
    }

    // Dashboard / per-program LLM stats
    var dashboard = report.dashboard || {};
    var perProg = dashboard.per_program || {};
    var pipeline = dashboard.pipeline || {};
    if (Object.keys(perProg).length > 0 || Object.keys(pipeline).length > 0) {
        html += '<div class="artifact-section">';
        html += '<h3>📊 Dashboard Metrics</h3>';
        if (pipeline.total_llm_calls != null) {
            html += '<dl class="artifact-kv-grid">';
            html += _kvRow('Total LLM Calls', String(pipeline.total_llm_calls));
            if (pipeline.gate_d_path) html += _kvRow('Gate D Path', pipeline.gate_d_path);
            if (pipeline.gate_d_healing_iterations != null) html += _kvRow('Gate D Healing Iterations', String(pipeline.gate_d_healing_iterations));
            if (pipeline.gate_d_error_reduction != null) html += _kvRow('Gate D Error Reduction', pipeline.gate_d_error_reduction);
            html += '</dl>';
        }
        Object.keys(perProg).forEach(function(pName) {
            var pp = perProg[pName];
            html += '<div style="margin-top:12px;padding:10px;background:#f8fafc;border-radius:6px;">';
            html += '<strong>' + escapeHtml(pName) + '</strong> — ';
            html += 'LLM calls: ' + (pp.llm_calls || 0);
            var gb = pp.gate_b || {};
            html += ', Stubs: ' + (gb.stub_count || 0);
            if (gb.stubbed_methods && gb.stubbed_methods.length > 0) {
                html += ' (' + gb.stubbed_methods.map(escapeHtml).join(', ') + ')';
            }
            html += '</div>';
        });
        html += '</div>';
    }

    // Gate statuses (gate_d, gate_e, semantic_equivalence, etc.)
    var gateKeys = ['gate_d', 'pre_gate_d', 'gate_e', 'semantic_equivalence', 'maven_module_validation', 'compilation_report'];
    html += '<div class="artifact-section">';
    html += '<h3>🚦 Gate Status Summary</h3>';
    gateKeys.forEach(function(key) {
        var val = report[key];
        var status = val ? 'pass' : 'skip';
        var label = key.replace(/_/g, ' ').replace(/\b\w/g, function(c) { return c.toUpperCase(); });
        html += '<div class="gate-row ' + status + '">';
        html += '<div class="gate-dot ' + status + '"></div>';
        html += '<span style="font-weight:500;min-width:200px;">' + escapeHtml(label) + '</span>';
        html += '<span style="color:#64748b;">' + (val ? 'Data available' : 'Not run / no data') + '</span>';
        html += '</div>';
    });
    html += '</div>';

    content.innerHTML = html;
}

// ── Render: Gate Details tab ─────────────────────────────────────────
function renderGateDetailsTab(gateD, report) {
    var loading = document.getElementById('gate-details-loading');
    var content = document.getElementById('gate-details-content');
    if (!gateD && !report) { loading.textContent = 'No gate detail data available.'; return; }
    loading.style.display = 'none';
    content.style.display = 'block';

    var html = '';

    // Gate D feedback
    if (gateD) {
        var summary = gateD.summary || {};
        html += '<div class="artifact-section">';
        html += '<h3>🔧 Gate D — Compilation & Healing</h3>';
        html += '<dl class="artifact-kv-grid">';
        html += _kvRow('Pipeline Run ID', summary.pipeline_run_id || '—');
        html += _kvRow('Gate D Path', summary.gate_d_path || 'Not executed');
        html += _kvRow('Compilation Success', summary.compilation_success === true ? '✅ Yes' : summary.compilation_success === false ? '❌ No' : '—');
        html += _kvRow('Healing Iterations', summary.healing_iterations != null ? String(summary.healing_iterations) : '—');
        html += _kvRow('Total Fixes Applied', summary.total_fixes_applied != null ? String(summary.total_fixes_applied) : '—');
        html += _kvRow('Initial Error Count', summary.initial_error_count != null ? String(summary.initial_error_count) : '—');
        html += _kvRow('Final Error Count', summary.final_error_count != null ? String(summary.final_error_count) : '—');
        html += _kvRow('Error Reduction', summary.error_reduction != null ? summary.error_reduction : '—');
        html += _kvRow('Deep Agent Success', summary.deep_agent_success === true ? '✅ Yes' : summary.deep_agent_success === false ? '❌ No' : '—');
        html += '</dl>';

        // Error patterns
        var patterns = gateD.error_patterns || [];
        if (patterns.length > 0) {
            html += '<h4 style="margin-top:16px;">Error Patterns</h4>';
            patterns.forEach(function(p) {
                html += '<div class="gate-row warning">';
                html += '<div class="gate-dot warning"></div>';
                html += '<span>' + escapeHtml(typeof p === 'string' ? p : JSON.stringify(p)) + '</span>';
                html += '</div>';
            });
        }
        html += '</div>';
    }

    // Compilation report from conversion_report
    if (report && report.compilation_report) {
        var cr = report.compilation_report;
        html += '<div class="artifact-section">';
        html += '<h3>🏗️ Compilation Report</h3>';
        var programs = cr.programs || {};
        Object.keys(programs).forEach(function(pName) {
            var p = programs[pName];
            var ok = p.compilation_status === 'PASS';
            html += '<div class="gate-row ' + (ok ? 'pass' : 'fail') + '">';
            html += '<div class="gate-dot ' + (ok ? 'pass' : 'fail') + '"></div>';
            html += '<span style="font-weight:600;">' + escapeHtml(pName) + '</span>';
            html += '<span> — ' + escapeHtml(p.compilation_status || 'UNKNOWN') + '</span>';
            if (p.compilation_errors) html += '<span style="margin-left:8px;color:#666;">(' + p.compilation_errors + ' errors)</span>';
            html += '</div>';
        });
        html += '</div>';
    }

    // Semantic equivalence from conversion_report
    if (report && report.semantic_equivalence) {
        html += '<div class="artifact-section">';
        html += '<h3>🔍 Semantic Equivalence</h3>';
        html += '<pre style="background:#f5f5f5;padding:12px;border-radius:6px;font-size:13px;overflow-x:auto;">' + escapeHtml(JSON.stringify(report.semantic_equivalence, null, 2)) + '</pre>';
        html += '</div>';
    }

    // Architecture lint
    if (report && report.architecture_lint_violations && report.architecture_lint_violations.length > 0) {
        html += '<div class="artifact-section">';
        html += '<h3>📐 Architecture Lint Violations</h3>';
        report.architecture_lint_violations.forEach(function(v) {
            html += '<div class="gate-row warning">';
            html += '<div class="gate-dot warning"></div>';
            html += '<span>' + escapeHtml(typeof v === 'string' ? v : JSON.stringify(v)) + '</span>';
            html += '</div>';
        });
        html += '</div>';
    }

    content.innerHTML = html;
}

// ── Render: Planning tab ─────────────────────────────────────────────
function renderPlanningTab(planning) {
    var loading = document.getElementById('planning-loading');
    var content = document.getElementById('planning-content');
    if (!planning) { loading.textContent = 'No planning data available. Run a conversion first.'; return; }
    loading.style.display = 'none';
    content.style.display = 'block';

    var html = '';

    // Goals
    var goals = planning.goals || [];
    if (goals.length > 0) {
        html += '<div class="artifact-section">';
        html += '<h3>🎯 Conversion Goals</h3>';
        goals.forEach(function(g) { html += '<div class="goal-chip">' + escapeHtml(g) + '</div>'; });
        html += '</div>';
    }

    // Assumptions
    var assumptions = planning.assumptions || [];
    if (assumptions.length > 0) {
        html += '<div class="artifact-section">';
        html += '<h3>📌 Assumptions</h3>';
        html += '<ul style="margin:0;padding-left:20px;">';
        assumptions.forEach(function(a) { html += '<li style="margin:6px 0;font-size:14px;">' + escapeHtml(a) + '</li>'; });
        html += '</ul></div>';
    }

    // Service notes
    var notes = planning.service_notes || {};
    var noteKeys = Object.keys(notes);
    if (noteKeys.length > 0) {
        html += '<div class="artifact-section">';
        html += '<h3>📝 Service Notes</h3>';
        html += '<dl class="artifact-kv-grid">';
        noteKeys.forEach(function(k) { html += _kvRow(k, notes[k]); });
        html += '</dl></div>';
    }

    // Risks
    var risks = planning.risks || [];
    if (risks.length > 0) {
        html += '<div class="artifact-section">';
        html += '<h3>⚠️ Risks</h3>';
        risks.forEach(function(r) { html += '<div class="risk-chip">' + escapeHtml(r) + '</div>'; });
        html += '</div>';
    }

    // Non-goals
    var nonGoals = planning.non_goals || [];
    if (nonGoals.length > 0) {
        html += '<div class="artifact-section">';
        html += '<h3>🚫 Non-Goals</h3>';
        html += '<ul style="margin:0;padding-left:20px;">';
        nonGoals.forEach(function(ng) { html += '<li style="margin:6px 0;font-size:14px;color:#666;">' + escapeHtml(ng) + '</li>'; });
        html += '</ul></div>';
    }

    content.innerHTML = html;
}

// ── Raw JSON tab ─────────────────────────────────────────────────────
function setupRawJsonTab() {
    var select = document.getElementById('raw-json-select');
    var viewer = document.getElementById('raw-json-viewer');
    if (!select || !viewer) return;

    select.addEventListener('change', function() {
        var key = select.value;
        if (!key || !artifactsData) {
            viewer.innerHTML = 'Select an artifact above to view its raw JSON.';
            return;
        }
        var data = artifactsData[key];
        if (!data) {
            viewer.innerHTML = '<span style="color:#999;">No data available for this artifact.</span>';
            return;
        }
        viewer.innerHTML = syntaxHighlightJson(JSON.stringify(data, null, 2));
    });
}

// ── JSON syntax highlighting ─────────────────────────────────────────
function syntaxHighlightJson(jsonStr) {
    var escaped = jsonStr
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;');
    return escaped.replace(
        /("(\\u[a-zA-Z0-9]{4}|\\[^u]|[^\\"])*"(\s*:)?|\b(true|false|null)\b|-?\d+(?:\.\d*)?(?:[eE][+\-]?\d+)?)/g,
        function(match) {
            var cls = 'json-number';
            if (/^"/.test(match)) {
                if (/:$/.test(match)) {
                    cls = 'json-key';
                    match = match.replace(/:$/, '');
                    return '<span class="' + cls + '">' + match + '</span>:';
                } else {
                    cls = 'json-string';
                }
            } else if (/true|false/.test(match)) {
                cls = 'json-bool';
            } else if (/null/.test(match)) {
                cls = 'json-null';
            }
            return '<span class="' + cls + '">' + match + '</span>';
        }
    );
}

// ── Helpers ──────────────────────────────────────────────────────────
function _kvRow(label, value) {
    return '<dt>' + escapeHtml(label) + '</dt><dd>' + escapeHtml(String(value || '—')) + '</dd>';
}


// ── §2.4 — Paragraph Heatmap ───────────────────────────────────────────

/**
 * Render a visual heatmap grid of paragraph coverage.
 * Each cell is sized proportionally to statement count and colored by coverage %.
 */
function renderParagraphHeatmap(paragraphs) {
    if (!paragraphs || paragraphs.length === 0) return '';

    // Compute min/max statement counts for sizing
    var maxTotal = 1;
    paragraphs.forEach(function(p) {
        var t = p.total || 0;
        if (t > maxTotal) maxTotal = t;
    });

    var html = '<div style="margin-bottom:12px;">';
    html += '<div style="font-size:13px;font-weight:600;color:#475569;margin-bottom:6px;">Coverage Heatmap</div>';
    html += '<div class="heatmap-grid">';

    paragraphs.forEach(function(p) {
        var pct = p.coverage_pct || 0;
        var total = p.total || 0;
        var matched = p.matched || 0;
        var name = p.paragraph_name || 'Unknown';

        // Color by coverage
        var bgColor;
        if (total === 0) {
            bgColor = '#94a3b8'; // gray — no data
        } else if (pct >= 100) {
            bgColor = '#22c55e'; // green
        } else if (pct >= 50) {
            bgColor = '#f59e0b'; // yellow
        } else {
            bgColor = '#ef4444'; // red
        }

        // Size proportional to statement count (min 30px, max 80px)
        var size = Math.max(30, Math.min(80, Math.round(30 + (total / maxTotal) * 50)));

        html += '<div class="heatmap-cell" style="width:' + size + 'px;height:' + size + 'px;background:' + bgColor + ';">';
        // Short label inside cell
        var shortName = name.length > 6 ? name.substring(0, 6) + '..' : name;
        html += escapeHtml(shortName);
        // Tooltip
        html += '<div class="heatmap-tooltip">';
        html += '<strong>' + escapeHtml(name) + '</strong><br>';
        html += 'Coverage: ' + pct.toFixed(1) + '%<br>';
        html += 'Matched: ' + matched + '/' + total;
        html += '</div>';
        html += '</div>';
    });

    html += '</div>';

    // Legend
    html += '<div style="display:flex;gap:12px;margin-top:6px;font-size:11px;color:#64748b;">';
    html += '<span><span style="display:inline-block;width:10px;height:10px;border-radius:2px;background:#22c55e;margin-right:3px;"></span>100%</span>';
    html += '<span><span style="display:inline-block;width:10px;height:10px;border-radius:2px;background:#f59e0b;margin-right:3px;"></span>50-99%</span>';
    html += '<span><span style="display:inline-block;width:10px;height:10px;border-radius:2px;background:#ef4444;margin-right:3px;"></span>&lt;50%</span>';
    html += '<span><span style="display:inline-block;width:10px;height:10px;border-radius:2px;background:#94a3b8;margin-right:3px;"></span>No data</span>';
    html += '</div>';

    html += '</div>';
    return html;
}

// ── §2.2 — Error-to-COBOL Source Context ───────────────────────────────

/**
 * Render an expandable COBOL source context section for a compilation error.
 * Shows the paragraph name and its IR statement types from paragraph_breakdown.
 */
function renderErrorSourceContext(cobolParagraph, paragraphBreakdown, errorIndex) {
    if (!cobolParagraph || !paragraphBreakdown || paragraphBreakdown.length === 0) return '';

    // Find the matching paragraph in the breakdown
    var paraData = null;
    var paraLower = cobolParagraph.toLowerCase();
    for (var i = 0; i < paragraphBreakdown.length; i++) {
        var p = paragraphBreakdown[i];
        if ((p.paragraph_name || '').toLowerCase() === paraLower) {
            paraData = p;
            break;
        }
    }

    if (!paraData) return '';

    var toggleId = 'error-source-' + errorIndex;
    var html = '';
    html += '<span class="error-source-toggle" onclick="toggleErrorSourceContext(\'' + toggleId + '\')">📖 Show COBOL context ▸</span>';
    html += '<div class="error-source-context" id="' + toggleId + '">';
    html += '<div style="font-weight:600;color:#1e40af;margin-bottom:4px;">COBOL Paragraph: ' + escapeHtml(cobolParagraph) + '</div>';

    // Coverage info
    var pct = paraData.coverage_pct || 0;
    html += '<div style="color:#475569;">Coverage: ' + pct.toFixed(1) + '% (' + (paraData.matched || 0) + '/' + (paraData.total || 0) + ' statements)</div>';

    // Missing operations (these are the IR statement types)
    var missing = paraData.missing_operations || [];
    if (missing.length > 0) {
        html += '<div style="margin-top:4px;color:#92400e;font-weight:500;">Missing IR operations:</div>';
        html += '<ul style="margin:2px 0 0 16px;padding:0;font-size:11px;color:#92400e;">';
        missing.forEach(function(op) {
            html += '<li>' + escapeHtml(op) + '</li>';
        });
        html += '</ul>';
    } else {
        html += '<div style="margin-top:4px;color:#22c55e;">All IR operations matched ✓</div>';
    }

    html += '</div>';
    return html;
}

function toggleErrorSourceContext(id) {
    var el = document.getElementById(id);
    if (el) el.classList.toggle('visible');
}

// ── Snapshot Rollback Controls ─────────────────────────────────────────

/**
 * Handle "Rollback to Previous" button click (Req 7.2, 7.3, 7.4, 7.6).
 */
async function handleRollbackClick(programName) {
    if (!currentProjectId) return;

    var rollbackBtn = document.getElementById('rollback-btn-' + programName);
    var keepBtn = document.getElementById('keep-btn-' + programName);

    // Disable both buttons, show spinner (Req 7.3)
    if (rollbackBtn) {
        rollbackBtn.disabled = true;
        rollbackBtn.innerHTML = '<span class="retry-spinner"></span> Rolling back...';
    }
    if (keepBtn) keepBtn.disabled = true;

    try {
        var headers = { 'Content-Type': 'application/json' };
        try {
            var sessionId = localStorage.getItem('shiftscripts_session_id');
            if (sessionId) headers['X-Session-ID'] = sessionId;
        } catch (e) {}

        var response = await fetch(
            '/api/v1/cobol/' + currentProjectId + '/rollback-program',
            { method: 'POST', headers: headers, body: JSON.stringify({ program_name: programName }) }
        );

        if (response.status === 401) {
            window.location.href = '/?logout=1';
            return;
        }

        var result = await response.json();

        if (response.ok && result.success) {
            var errCount = result.compilation_error_count || 0;
            showToast('Rolled back ' + programName + ' — restored with ' + errCount + ' error(s)', 'success');
            // Remove comparison card (Req 7.4)
            var compDiv = document.getElementById('retry-comparison-' + programName);
            if (compDiv) compDiv.remove();
            // Refresh dashboard
            loadConversionStatus();
        } else {
            var errMsg = result.detail || result.error || 'Rollback failed';
            showToast('Rollback failed: ' + errMsg, 'error');
            // Re-enable buttons (Req 7.6)
            if (rollbackBtn) {
                rollbackBtn.disabled = false;
                rollbackBtn.innerHTML = '⏪ Rollback to Previous';
            }
            if (keepBtn) keepBtn.disabled = false;
        }
    } catch (err) {
        showToast('Rollback error: ' + err.message, 'error');
        if (rollbackBtn) {
            rollbackBtn.disabled = false;
            rollbackBtn.innerHTML = '⏪ Rollback to Previous';
        }
        if (keepBtn) keepBtn.disabled = false;
    }
}

/**
 * Handle "Keep Current" button click (Req 7.5).
 */
function handleKeepClick(programName) {
    var actionsDiv = document.getElementById('rollback-actions-' + programName);
    if (actionsDiv) actionsDiv.style.display = 'none';
    showToast('Keeping current version', 'info');
}

/**
 * Load snapshot timeline for a program and render it (Req 8.1).
 */
async function loadSnapshotTimeline(programName) {
    if (!currentProjectId) return;

    try {
        var headers = {};
        try {
            var sessionId = localStorage.getItem('shiftscripts_session_id');
            if (sessionId) headers['X-Session-ID'] = sessionId;
        } catch (e) {}

        var response = await fetch(
            '/api/v1/cobol/' + currentProjectId + '/snapshots/' + programName,
            { method: 'GET', headers: headers }
        );

        if (!response.ok) return;

        var snapshots = await response.json();
        var container = document.getElementById('snapshot-timeline-' + programName);
        if (!container) {
            container = document.createElement('div');
            container.id = 'snapshot-timeline-' + programName;
            // Try to insert after the retry bar
            var bar = document.getElementById('retry-bar-' + programName);
            if (bar && bar.parentNode) {
                bar.parentNode.insertBefore(container, bar.nextSibling);
            }
        }
        container.innerHTML = renderSnapshotTimeline(snapshots, programName);
    } catch (err) {
        console.warn('Could not load snapshot timeline:', err);
    }
}

/**
 * Render snapshot timeline HTML (Req 8.2, 8.3, 8.4).
 */
function renderSnapshotTimeline(snapshots, programName) {
    if (!snapshots || snapshots.length === 0) return '';

    var html = '<div style="margin-top:12px;padding:12px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;">';
    html += '<h5 style="margin:0 0 10px 0;font-size:13px;color:#475569;">📸 Snapshot History</h5>';
    html += '<div style="position:relative;padding-left:24px;">';
    html += '<div style="position:absolute;left:9px;top:4px;bottom:4px;width:2px;background:#cbd5e1;"></div>';

    snapshots.forEach(function(snap) {
        var isActive = snap.is_active;
        var borderColor = isActive ? '#3b82f6' : '#e2e8f0';
        var bgColor = isActive ? '#eff6ff' : '#fff';
        var ts = snap.created_at || '';
        var relTime = '';
        if (ts) {
            try {
                var d = new Date(ts);
                if (!isNaN(d.getTime())) {
                    var diff = Date.now() - d.getTime();
                    var mins = Math.floor(diff / 60000);
                    if (mins < 60) relTime = mins + ' min ago';
                    else if (mins < 1440) relTime = Math.floor(mins / 60) + ' hours ago';
                    else relTime = Math.floor(mins / 1440) + ' days ago';
                }
            } catch (e) {}
        }

        var dotColor = isActive ? '#3b82f6' : '#94a3b8';
        html += '<div style="position:relative;margin-bottom:10px;">';
        html += '<div style="position:absolute;left:-20px;top:6px;width:10px;height:10px;border-radius:50%;background:' + dotColor + ';border:2px solid #fff;box-shadow:0 0 0 1px ' + dotColor + ';"></div>';
        html += '<div style="padding:8px 12px;border:1px solid ' + borderColor + ';border-radius:6px;background:' + bgColor + ';font-size:12px;">';
        html += '<div style="display:flex;justify-content:space-between;align-items:center;">';
        html += '<span style="font-weight:600;color:#1e293b;">' + escapeHtml(relTime || ts) + '</span>';
        if (isActive) {
            html += '<span style="padding:2px 8px;border-radius:10px;background:#3b82f6;color:#fff;font-size:10px;font-weight:600;">Active</span>';
        }
        html += '</div>';
        html += '<div style="margin-top:4px;color:#64748b;">';
        html += 'Errors: ' + (snap.compilation_error_count || 0);
        if (snap.gate_failed) html += ' · Gate: ' + escapeHtml(snap.gate_failed);
        html += '</div>';
        if (!isActive) {
            html += '<button onclick="handleRestoreSnapshot(\'' + escapeHtml(programName) + '\', \'' + escapeHtml(snap.snapshot_id) + '\')" style="margin-top:6px;padding:4px 10px;border:1px solid #3b82f6;border-radius:4px;background:#fff;color:#3b82f6;font-size:11px;cursor:pointer;">Restore this version</button>';
        }
        html += '</div></div>';
    });

    html += '</div></div>';
    return html;
}

/**
 * Handle restore to a specific snapshot (Req 8.3).
 */
async function handleRestoreSnapshot(programName, snapshotId) {
    if (!currentProjectId) return;

    showToast('Restoring snapshot...', 'info');

    try {
        var headers = { 'Content-Type': 'application/json' };
        try {
            var sessionId = localStorage.getItem('shiftscripts_session_id');
            if (sessionId) headers['X-Session-ID'] = sessionId;
        } catch (e) {}

        var response = await fetch(
            '/api/v1/cobol/' + currentProjectId + '/rollback-program',
            { method: 'POST', headers: headers, body: JSON.stringify({ program_name: programName, snapshot_id: snapshotId }) }
        );

        if (response.status === 401) {
            window.location.href = '/?logout=1';
            return;
        }

        var result = await response.json();

        if (response.ok && result.success) {
            var errCount = result.compilation_error_count || 0;
            showToast('Restored snapshot for ' + programName + ' — ' + errCount + ' error(s)', 'success');
            loadConversionStatus();
        } else {
            var errMsg = result.detail || result.error || 'Restore failed';
            showToast('Restore failed: ' + errMsg, 'error');
        }
    } catch (err) {
        showToast('Restore error: ' + err.message, 'error');
    }
}
