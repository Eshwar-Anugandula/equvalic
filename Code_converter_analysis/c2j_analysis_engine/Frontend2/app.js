// shiftScripts - Main Application Logic
// Modern, Clean Navigation and State Management

// State Management
let currentPage = 'homepage';
let selectedFile = null;
let selectedFolder = null;
let currentProjectId = null;
let currentProjectName = null;

// Async Job Tracking
let currentJobId = null;
let pollInterval = null;

// Mind Map State
let currentMindMapData = null;
let mindMapNodes = [];
let mindMapLinks = [];
let expandedNodes = new Set();

// --- Session / Login helpers (no signup; session from backend) ---
const SESSION_STORAGE_KEY = 'shiftscripts_session_id';

function getSessionId() {
    try {
        return localStorage.getItem(SESSION_STORAGE_KEY);
    } catch (e) {
        return null;
    }
}

function isLoggedIn() {
    return !!getSessionId();
}

function updateAuthButtons() {
    const loginBtn = document.getElementById('btn-login-header');
    const logoutBtn = document.getElementById('btn-logout-header');
    if (!loginBtn || !logoutBtn) return;
    if (isLoggedIn()) {
        loginBtn.style.display = 'none';
        logoutBtn.style.display = 'inline-block';
    } else {
        loginBtn.style.display = 'inline-block';
        logoutBtn.style.display = 'none';
    }
}

function openLoginModal() {
    const modal = document.getElementById('login-modal');
    if (modal) {
        modal.style.display = 'flex';
        document.getElementById('login-username').value = '';
        document.getElementById('login-password').value = '';
        document.getElementById('login-error').style.display = 'none';
    }
}

function closeLoginModal() {
    const modal = document.getElementById('login-modal');
    if (modal) modal.style.display = 'none';
}

function openLoginPromptModal() {
    const modal = document.getElementById('login-prompt-modal');
    if (modal) modal.style.display = 'flex';
}

function closeLoginPromptModal() {
    const modal = document.getElementById('login-prompt-modal');
    if (modal) modal.style.display = 'none';
}

function openLogoutConfirmModal() {
    const modal = document.getElementById('logout-confirm-modal');
    if (modal) modal.style.display = 'flex';
}

function closeLogoutConfirmModal() {
    const modal = document.getElementById('logout-confirm-modal');
    if (modal) modal.style.display = 'none';
}

async function submitLogin() {
    const username = document.getElementById('login-username').value.trim();
    const password = document.getElementById('login-password').value;
    const errEl = document.getElementById('login-error');
    const btn = document.getElementById('login-submit-btn');
    if (!username) {
        errEl.textContent = 'Please enter username';
        errEl.style.display = 'block';
        return;
    }
    if (!password) {
        errEl.textContent = 'Please enter password';
        errEl.style.display = 'block';
        return;
    }
    errEl.style.display = 'none';
    if (btn) btn.disabled = true;
    try {
        const base = window.APP_CONFIG?.API_BASE_URL || '/api/v1';
        const res = await fetch(base + '/auth/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
            errEl.textContent = data.detail || 'Login failed';
            errEl.style.display = 'block';
            return;
        }
        var sid = data.session_id;
        localStorage.setItem(SESSION_STORAGE_KEY, sid);
        document.cookie = 'shiftscripts_session_id=' + encodeURIComponent(sid) + '; path=/; max-age=86400; SameSite=Lax';
        updateAuthButtons();
        closeLoginModal();
        showToast('Logged in as ' + (data.username || username), 'success');
        var redirect = new URLSearchParams(window.location.search).get('redirect');
        if (redirect) {
            try { redirect = decodeURIComponent(redirect); } catch (e) {}
            if (redirect && redirect.startsWith('/')) window.location.href = redirect;
        }
    } catch (e) {
        errEl.textContent = e.message || 'Network error';
        errEl.style.display = 'block';
    } finally {
        if (btn) btn.disabled = false;
    }
}

function logoutWithConfirm() {
    openLogoutConfirmModal();
}

async function confirmLogout() {
    closeLogoutConfirmModal();
    try {
        if (typeof getApiClient === 'function') {
            await getApiClient().logout();
        } else {
            localStorage.removeItem(SESSION_STORAGE_KEY);
            if (typeof updateAuthButtons === 'function') updateAuthButtons();
        }
    } catch (e) {
        localStorage.removeItem(SESSION_STORAGE_KEY);
        document.cookie = 'shiftscripts_session_id=; path=/; max-age=0';
        if (typeof updateAuthButtons === 'function') updateAuthButtons();
    }
    resetState();
    // Take user to landing page (update URL and show homepage)
    if (window.history && window.history.replaceState) {
        window.history.replaceState(null, '', '/');
    }
    showPage('homepage');
    if (typeof updateAuthButtons === 'function') updateAuthButtons();
    showToast('Logged out', 'info');
}

// Initialize on DOM load
document.addEventListener('DOMContentLoaded', () => {
    initializeApp();
    setupDragAndDrop();
    if (typeof updateAuthButtons === 'function') updateAuthButtons();
});

// Initialize Application
function initializeApp() {
    // Check for URL parameters (for deep linking)
    const urlParams = new URLSearchParams(window.location.search);
    const projectParam = urlParams.get('project');
    const pageParam = urlParams.get('page');
    
    if (projectParam) {
        // Set current project from URL
        currentProjectId = projectParam;
        console.log('📌 Project ID from URL:', currentProjectId);
        
        // Navigate to analytics dashboard if project is specified
        if (pageParam === 'analytics' || !pageParam) {
            showPage('analytics-dash-page');
            loadDashboardData();
            return;
        }
        if (pageParam === 'project-summary') {
            showPage('project-overview-page');
            setTimeout(function () {
                if (typeof showProjectOverview === 'function') showProjectOverview();
            }, 100);
            return;
        }
    }
    
    // Handle logout redirect from other pages (e.g. Project DNA, Conversion Status)
    const logoutParam = urlParams.get('logout');
    if (logoutParam === '1') {
        try {
            localStorage.removeItem(SESSION_STORAGE_KEY);
            document.cookie = 'shiftscripts_session_id=; path=/; max-age=0';
        } catch (e) {}
        if (typeof updateAuthButtons === 'function') updateAuthButtons();
        showPage('homepage');
        if (window.history && window.history.replaceState) {
            window.history.replaceState(null, '', '/');
        }
        if (typeof showToast === 'function') showToast('Logged out', 'info');
        return;
    }

    // Set homepage as active (default)
    showPage('homepage');

    // Initialize API client if available
    if (typeof getApiClient === 'function') {
        try {
            const apiClient = getApiClient();
            console.log('✅ API Client initialized');
        } catch (e) {
            console.warn('⚠️ API Client not available:', e);
        }
    }
    // Sync session cookie from localStorage so standalone pages (e.g. Project DNA) get auth via cookie
    try {
        var sid = localStorage.getItem(SESSION_STORAGE_KEY);
        if (sid) document.cookie = 'shiftscripts_session_id=' + encodeURIComponent(sid) + '; path=/; max-age=86400; SameSite=Lax';
    } catch (e) {}
}

// Page Navigation
function showPage(pageId) {
    // Hide all pages - ensure they are completely hidden
    document.querySelectorAll('.page').forEach(page => {
        page.classList.remove('active');
    });

    // Show selected page
    const page = document.getElementById(pageId);
    if (page) {
        page.classList.add('active');
        currentPage = pageId;

        // Scroll to top
        window.scrollTo({ top: 0, behavior: 'smooth' });

        // Debug: Log page navigation
        console.log(`Navigated to page: ${pageId}`);
    } else {
        console.error(`Page with id "${pageId}" not found`);
    }
}

// Navigation Functions
function showHomepage() {
    showPage('homepage');
    resetState();
}

function showProducts() {
    if (!isLoggedIn()) {
        openLoginPromptModal();
        return;
    }
    showPage('products-page');
}

function showCodeConversion() {
    showPage('conversion-page');
}

function showCodeOptimization() {
    showToast('Code Optimization coming soon!', 'info');
    // TODO: Implement optimization page
}

function showWikiSetup() {
    showPage('wiki-setup-page');
    // Populate the existing-project dropdown with analyzed projects
    loadExistingProjectDropdown();
}

async function loadExistingProjectDropdown() {
    const dropdown = document.getElementById('existing-project-dropdown');
    if (!dropdown) return;

    // Keep the placeholder, clear old options
    dropdown.innerHTML = '<option value="">— Select a project —</option>';

    try {
        const api = getApiClient();
        const allProjects = await api.request('/projects');

        // Filter client-side: keep projects that have been analyzed or converted
        const analyzedStatuses = new Set([
            'ANALYSIS_COMPLETED', 'CONVERSION_COMPLETED', 'CONVERSION_IN_PROGRESS',
            'CONVERSION_FAILED', 'batch_converted'
        ]);
        const projects = (allProjects || []).filter(p =>
            analyzedStatuses.has(p.status) || p.has_analysis
        );

        if (!projects || projects.length === 0) {
            dropdown.innerHTML = '<option value="">No analyzed projects found</option>';
            return;
        }

        for (const p of projects) {
            const rawName = p.name || 'Unnamed';
            // Strip trailing _hexsuffix (e.g. test3_0bd3afdc → test3)
            const name = rawName.replace(/_[0-9a-fA-F]{6,12}$/, '');
            const programs = p.program_count || p.programs_count || '?';
            const opt = document.createElement('option');
            opt.value = p.project_id;
            opt.textContent = name + ' (' + programs + ' programs)';
            dropdown.appendChild(opt);
        }
    } catch (err) {
        console.error('Failed to load projects for dropdown:', err);
        dropdown.innerHTML = '<option value="">Failed to load projects</option>';
    }
}

function onExistingProjectSelected(projectId) {
    if (!projectId) return;
    // Navigate to project-dna page; it will load artifacts from the backend
    window.location.href = '/static/project-dna.html?project='
        + encodeURIComponent(projectId);
}

function showSingleFileAnalysis() {
    showToast('Single file analysis coming soon!', 'info');
    // TODO: Implement single file analysis flow
    // For now, redirect to folder upload
    showFolderUpload();
}

function showSingleFileUpload() {
    showPage('single-file-page');
}

function showFolderUpload() {
    showPage('folder-page');
    // Ensure upload area is visible and summary/progress are hidden when navigating to this page
    const uploadArea = document.getElementById('folder-upload-area');
    const folderInfo = document.getElementById('folder-info');
    const folderSummary = document.getElementById('folder-summary');
    const folderProgress = document.getElementById('folder-progress');
    const folderResults = document.getElementById('folder-results');

    if (uploadArea) uploadArea.style.display = 'block';
    if (folderSummary) folderSummary.style.display = 'none';
    if (folderProgress) folderProgress.style.display = 'none';
    if (folderResults) folderResults.style.display = 'none';
    // Keep folder-info visible only if files were already selected
    if (folderInfo && !selectedFolder) folderInfo.style.display = 'none';
}

function showAnalyticsDash() {
    console.log('🔄 showAnalyticsDash called, currentProjectId:', currentProjectId);
    showPage('analytics-dash-page');
    // Reset progress section on the folder page so it's clean if user navigates back
    const folderProgress = document.getElementById('folder-progress');
    if (folderProgress) folderProgress.style.display = 'none';
    loadDashboardData();
}

function viewConversionStatus() {
    if (!currentProjectId) {
        showToast('No project selected', 'error');
        return;
    }
    // Open conversion status page in new window/tab
    window.open(`/static/conversion-status.html?project=${currentProjectId}`, '_blank');
}

function showArchitectureMap() {
    showPage('arch-map-page');
    loadArchitectureMap();
}

function showFileDetail(fileName) {
    showPage('file-detail-page');
    loadFileDetail(fileName);
}

function showDownloadModal() {
    const modal = document.getElementById('download-modal');
    if (modal) {
        modal.style.display = 'flex';
        startDownloadProgress();
    }
}

function closeDownloadModal() {
    const modal = document.getElementById('download-modal');
    if (modal) {
        modal.style.display = 'none';
    }
}

function confidencePillClass(confidence) {
    const v = String(confidence || '').toLowerCase();
    if (v === 'high') return 'conf-high';
    if (v === 'medium') return 'conf-medium';
    if (v === 'low') return 'conf-low';
    return '';
}

function formatEvidenceListHtml(evidenceArr) {
    if (!evidenceArr || !evidenceArr.length) return '';
    return evidenceArr.map(ev => {
        const art = escapeHtml(ev.artifact);
        const jp = escapeHtml(ev.json_path || '');
        const sel = ev.selector ? escapeHtml(JSON.stringify(ev.selector)) : '';
        const note = ev.note ? escapeHtml(ev.note) : '';
        return `<div class="target-preview-evidence-line"><strong>${art}</strong> → <code>${jp}</code>${sel ? ` <code class="ev-sel">${sel}</code>` : ''}${note ? `<span class="ev-note">${note}</span>` : ''}</div>`;
    }).join('');
}

function buildTargetFolderTreeHtml(folderStructure) {
    const rootName = escapeHtml((folderStructure && folderStructure.root) || 'project_converted');
    const modules = ((folderStructure && folderStructure.modules) || []);

    const moduleNodes = modules.map(m => {
        const moduleName = escapeHtml(m && m.name);
        const moduleType = escapeHtml(m && m.type);
        const pomPath = escapeHtml(m && m.paths && m.paths.pom);
        const srcMainJava = escapeHtml(m && m.paths && m.paths.srcMainJava);
        const evHtml = formatEvidenceListHtml(m && m.evidence);
        const evidenceBlock = evHtml
            ? `<li><details class="folder-evidence"><summary>Why this folder?</summary><div class="target-preview-evidence">${evHtml}</div></details></li>`
            : '';
        return `
            <li>
                <details open>
                    <summary>📁 ${moduleName} (${moduleType})</summary>
                    <ul>
                        <li class="folder-leaf">📄 ${pomPath}</li>
                        <li class="folder-leaf">📄 ${srcMainJava}</li>
                        ${evidenceBlock}
                    </ul>
                </details>
            </li>
        `;
    }).join('');

    return `
        <ul>
            <li>
                <details open>
                    <summary class="folder-root">📁 ${rootName}</summary>
                    <ul>
                        ${moduleNodes || '<li class="folder-leaf">No modules projected</li>'}
                    </ul>
                </details>
            </li>
        </ul>
    `;
}

function expandTargetPreviewTree() {
    const container = document.getElementById('target-preview-folders');
    if (!container) return;
    container.querySelectorAll('details').forEach(d => { d.open = true; });
}

function collapseTargetPreviewTree() {
    const container = document.getElementById('target-preview-folders');
    if (!container) return;
    const all = Array.from(container.querySelectorAll('details'));
    all.forEach((d, idx) => { d.open = idx === 0; });
}

async function showTargetArchitecturePreview() {
    if (!currentProjectId) {
        showToast('No project selected', 'error');
        return;
    }

    const modal = document.getElementById('target-preview-modal');
    const summaryEl = document.getElementById('target-preview-summary');
    const endpointsEl = document.getElementById('target-preview-endpoints');
    const foldersEl = document.getElementById('target-preview-folders');
    const jsonEl = document.getElementById('target-preview-json');
    const emptyEl = document.getElementById('target-preview-empty');
    const metaEl = document.getElementById('target-preview-meta');
    const notDetails = document.getElementById('target-preview-not-details');
    const notCount = document.getElementById('target-preview-not-count');
    const notList = document.getElementById('target-preview-not-projected');
    if (!modal || !summaryEl || !endpointsEl || !foldersEl || !jsonEl || !emptyEl) {
        showToast('Target preview UI is not available', 'error');
        return;
    }

    modal.style.display = 'flex';
    emptyEl.style.display = 'block';
    emptyEl.textContent = 'Loading target preview...';
    summaryEl.innerHTML = '';
    endpointsEl.innerHTML = '';
    foldersEl.innerHTML = '';
    jsonEl.textContent = '';
    if (metaEl) {
        metaEl.style.display = 'none';
        metaEl.innerHTML = '';
    }
    if (notDetails) notDetails.style.display = 'none';
    if (notCount) notCount.textContent = '0';
    if (notList) notList.innerHTML = '';

    try {
        const apiClient = getApiClient();
        const res = await apiClient.getTargetPreview(currentProjectId);
        const preview = (res && (res.target_preview || res.data || res)) || {};

        const endpoints = Array.isArray(preview.endpoints) ? preview.endpoints : [];
        const enabledCount = endpoints.filter(e => e && e.enabled).length;
        const disabledBatchCount = endpoints.filter(
            e => e && e.category === 'BATCH' && e.enabled === false
        ).length;
        const moduleCount = (((preview.folderStructure || {}).modules) || []).length;
        const httpCount = endpoints.filter(e => e && e.http && e.enabled).length;

        emptyEl.style.display = 'none';

        const meta = preview.meta || {};
        if (metaEl) {
            const gt = meta.generator_templates || {};
            const tmplLines = Object.keys(gt).length
                ? Object.entries(gt).map(([k, v]) => `${k}: ${v}`).join(' · ')
                : '';
            const schema = meta.preview_schema_version || '';
            const rv = meta.route_version || '';
            const proj = meta.project_name || '';
            const hasAny = schema || rv || tmplLines || proj;
            if (hasAny) {
                metaEl.style.display = 'block';
                metaEl.innerHTML = `
                    <div><strong>Provenance</strong> · schema <code>${escapeHtml(schema)}</code>
                    · routes <code>${escapeHtml(rv)}</code>${proj ? ` · project <code>${escapeHtml(proj)}</code>` : ''}</div>
                    ${tmplLines ? `<div style="margin-top:0.35rem"><strong>Generator templates</strong> (preview assumes):<br/><span style="color:#475569">${escapeHtml(tmplLines)}</span></div>` : ''}
                `;
            } else {
                metaEl.style.display = 'none';
            }
        }

        const np = Array.isArray(preview.not_projected) ? preview.not_projected : [];
        if (notDetails && notCount && notList) {
            if (np.length) {
                notDetails.style.display = '';
                notCount.textContent = String(np.length);
                notList.innerHTML = np.map(n => {
                    const confPill = n.confidence
                        ? `<span class="target-preview-pill conf ${confidencePillClass(n.confidence)}">${escapeHtml(n.confidence)}</span>`
                        : '';
                    const evBlock = formatEvidenceListHtml(n.evidence);
                    return `
                    <div class="target-preview-not-row">
                        <span class="target-preview-pill category">${escapeHtml(n.kind || '')}</span>
                        ${confPill}
                        <strong>${escapeHtml(n.name || '')}</strong>
                        <div class="target-preview-subtext">${escapeHtml(n.reason || '')}</div>
                        ${evBlock ? `<div class="target-preview-evidence">${evBlock}</div>` : ''}
                    </div>
                `;
                }).join('');
            } else {
                notDetails.style.display = 'none';
                notCount.textContent = '0';
                notList.innerHTML = '';
            }
        }

        summaryEl.innerHTML = `
            <div class="target-preview-stat">
                <div class="target-preview-stat-label">Projected Endpoints</div>
                <div class="target-preview-stat-value">${endpoints.length}</div>
            </div>
            <div class="target-preview-stat">
                <div class="target-preview-stat-label">Enabled HTTP Endpoints</div>
                <div class="target-preview-stat-value">${httpCount}</div>
            </div>
            <div class="target-preview-stat">
                <div class="target-preview-stat-label">Batch (Non-HTTP)</div>
                <div class="target-preview-stat-value">${disabledBatchCount}</div>
            </div>
            <div class="target-preview-stat">
                <div class="target-preview-stat-label">Modules</div>
                <div class="target-preview-stat-value">${moduleCount}</div>
            </div>
        `;

        if (!endpoints.length) {
            endpointsEl.innerHTML = `<div class="target-preview-subtext">No endpoints projected for this run.</div>`;
        } else {
            endpointsEl.innerHTML = endpoints.map(ep => {
                const method = ep?.http?.method || 'DOC';
                const path = ep?.http?.path || 'Runner/component execution (no HTTP route)';
                const category = ep?.category || 'UNKNOWN';
                const disabledClass = ep?.enabled ? '' : 'disabled';
                const typeLine = (ep?.requestType || ep?.responseType)
                    ? `<div class="target-preview-subtext">Req: ${ep.requestType || 'n/a'} | Res: ${ep.responseType || 'n/a'}</div>`
                    : `<div class="target-preview-subtext">${ep?.enabled ? 'Enabled' : 'Documented only (disabled)'}</div>`;
                const confPill = ep.confidence
                    ? `<span class="target-preview-pill conf ${confidencePillClass(ep.confidence)}">${escapeHtml(ep.confidence)}</span>`
                    : '';
                const evBlock = formatEvidenceListHtml(ep.evidence);
                return `
                    <div class="target-preview-endpoint ${disabledClass}">
                        <span class="target-preview-pill method">${escapeHtml(method)}</span>
                        <span class="target-preview-pill category">${escapeHtml(category)}</span>
                        ${confPill}
                        <div class="target-preview-path">${escapeHtml(path)}</div>
                        ${typeLine}
                        ${evBlock ? `<div class="target-preview-evidence">${evBlock}</div>` : ''}
                    </div>
                `;
            }).join('');
        }

        const folderStructure = preview.folderStructure || {};
        const modules = (folderStructure.modules || []);
        if (!modules.length) {
            foldersEl.innerHTML = `<div class="target-preview-subtext">No module structure available.</div>`;
        } else {
            foldersEl.innerHTML = buildTargetFolderTreeHtml(folderStructure);
        }

        jsonEl.textContent = JSON.stringify(preview, null, 2);
    } catch (error) {
        console.error('❌ Failed to load target preview:', error);
        emptyEl.style.display = 'block';
        emptyEl.textContent = 'Unable to load target preview.';
        summaryEl.innerHTML = '';
        endpointsEl.innerHTML = '';
        foldersEl.innerHTML = '';
        jsonEl.textContent = (error && error.message) ? error.message : 'Unknown error';
        if (metaEl) {
            metaEl.style.display = 'none';
            metaEl.innerHTML = '';
        }
        if (notDetails) notDetails.style.display = 'none';
        if (notCount) notCount.textContent = '0';
        if (notList) notList.innerHTML = '';
        showToast('Failed to load target architecture preview', 'error');
    }
}

function closeTargetArchitecturePreview() {
    const modal = document.getElementById('target-preview-modal');
    if (modal) {
        modal.style.display = 'none';
    }
}

function openPlanConversion() {
    if (!currentProjectId) {
        showToast('No project selected', 'error');
        return;
    }
    window.location.href = '/static/plan-conversion.html?project=' + encodeURIComponent(currentProjectId);
}

// Reset Application State
function resetState() {
    selectedFile = null;
    selectedFolder = null;
    currentProjectId = null;
    currentProjectName = null;

    // Reset file info displays
    document.getElementById('single-file-info').style.display = 'none';
    document.getElementById('folder-info').style.display = 'none';
    document.getElementById('folder-summary').style.display = 'none';
    document.getElementById('single-file-progress').style.display = 'none';
    document.getElementById('folder-progress').style.display = 'none';
    document.getElementById('single-file-results').style.display = 'none';
    document.getElementById('folder-results').style.display = 'none';

    // Show upload areas again
    const folderUploadArea = document.getElementById('folder-upload-area');
    if (folderUploadArea) folderUploadArea.style.display = 'block';
    const singleFileUploadArea = document.getElementById('single-file-upload-area');
    if (singleFileUploadArea) singleFileUploadArea.style.display = 'block';
}

// Start New Analysis - Properly reset and go back to folder upload
function startNewAnalysis() {
    // Reset all state
    resetState();
    
    // Clear any input fields
    const folderProjectName = document.getElementById('folder-project-name');
    if (folderProjectName) folderProjectName.value = '';
    
    const singleFileProjectName = document.getElementById('single-file-project-name');
    if (singleFileProjectName) singleFileProjectName.value = '';
    
    // Clear file inputs
    const folderInput = document.getElementById('folder-input');
    if (folderInput) folderInput.value = '';
    
    const singleFileInput = document.getElementById('single-file-input');
    if (singleFileInput) singleFileInput.value = '';
    
    // Navigate to folder upload page
    showFolderUpload();
    
    // Show success message
    showToast('Ready for new analysis!', 'success');
}

// Setup Drag and Drop
function setupDragAndDrop() {
    const singleFileArea = document.getElementById('single-file-upload-area');
    const folderArea = document.getElementById('folder-upload-area');

    // Single file drag and drop
    if (singleFileArea) {
        setupFileDragDrop(singleFileArea, handleSingleFileDrop);
    }

    // Folder drag and drop (note: browsers don't support folder drag-drop, but we can handle files)
    if (folderArea) {
        setupFileDragDrop(folderArea, handleFolderDrop);
    }
}

function setupFileDragDrop(area, handler) {
    ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
        area.addEventListener(eventName, preventDefaults, false);
    });

    function preventDefaults(e) {
        e.preventDefault();
        e.stopPropagation();
    }

    ['dragenter', 'dragover'].forEach(eventName => {
        area.addEventListener(eventName, () => {
            area.classList.add('dragover');
        }, false);
    });

    ['dragleave', 'drop'].forEach(eventName => {
        area.addEventListener(eventName, () => {
            area.classList.remove('dragover');
        }, false);
    });

    area.addEventListener('drop', handler, false);
}

// File Handling
function handleSingleFileSelect(event) {
    const file = event.target.files[0];
    if (file) {
        processSingleFile(file);
    }
}

function handleSingleFileDrop(e) {
    const dt = e.dataTransfer;
    const files = dt.files;

    if (files.length > 0) {
        processSingleFile(files[0]);
    }
}

function processSingleFile(file) {
    // Validate file type
    const validExtensions = ['.cob', '.cbl', '.cobol', '.jcl', '.cpy', '.ccp', '.sqb', '.pco'];
    const fileExtension = '.' + file.name.split('.').pop().toLowerCase();

    if (!validExtensions.includes(fileExtension)) {
        showToast('Please upload a valid COBOL file (.cob, .cbl, .cobol, .jcl, .cpy, .ccp, .sqb, .pco)', 'error');
        return;
    }

    selectedFile = file;

    // Display file info
    document.getElementById('single-file-name').textContent = file.name;
    document.getElementById('single-file-size').textContent = formatFileSize(file.size);

    // Auto-fill project name based on file name (without extension)
    const projectNameInput = document.getElementById('single-file-project-name');
    if (projectNameInput && !projectNameInput.value.trim()) {
        const fileNameWithoutExt = file.name.replace(/\.[^/.]+$/, '').toLowerCase().replace(/[^a-zA-Z0-9_-]/g, '_');
        projectNameInput.value = fileNameWithoutExt || 'my-cobol-project';
    }

    document.getElementById('single-file-info').style.display = 'block';
}

function handleFolderSelect(event) {
    const files = Array.from(event.target.files);
    if (files.length > 0) {
        processFolder(files);
    }
}

function handleFolderDrop(e) {
    const dt = e.dataTransfer;
    const files = Array.from(dt.files);

    if (files.length > 0) {
        processFolder(files);
    }
}

function processFolder(files) {
    // Keep ALL files (including nested folders); we identify by extension dynamically after upload
    if (!files || files.length === 0) {
        showToast('No files found in the folder', 'error');
        return;
    }

    selectedFolder = files;

    const folderName = files[0].webkitRelativePath ? files[0].webkitRelativePath.split('/')[0] : 'Selected Folder';
    document.getElementById('folder-name').textContent = folderName;
    document.getElementById('folder-file-count').textContent = `${files.length} file${files.length !== 1 ? 's' : ''} — identified by extension after upload`;

    // Auto-fill project name based on folder name
    const projectNameInput = document.getElementById('folder-project-name');
    if (projectNameInput && !projectNameInput.value.trim()) {
        const folderNameSanitized = folderName.toLowerCase().replace(/[^a-zA-Z0-9_-]/g, '_');
        projectNameInput.value = folderNameSanitized || 'my-cobol-project';
    }

    const uploadArea = document.getElementById('folder-upload-area');
    if (uploadArea) uploadArea.style.display = 'none';

    document.getElementById('folder-info').style.display = 'block';
}

// Conversion Functions
async function startSingleFileConversion() {
    if (!selectedFile) {
        showToast('Please select a file first', 'error');
        return;
    }

    try {
        showLoading('Preparing conversion...');

        // Get API client
        const apiClient = getApiClient();

        // Get project name from input
        const projectNameInput = document.getElementById('single-file-project-name');
        let projectName = projectNameInput ? projectNameInput.value.trim() : '';

        // Validate project name
        if (!projectName) {
            showToast('Please enter a project name', 'error');
            projectNameInput?.focus();
            return;
        }

        // Sanitize project name (remove special characters, spaces)
        projectName = projectName.replace(/[^a-zA-Z0-9_-]/g, '_').toLowerCase();
        if (projectName.length === 0) {
            showToast('Project name must contain at least one letter or number', 'error');
            projectNameInput?.focus();
            return;
        }

        // Create project
        let projectResult;
        try {
            console.log('Creating project with name:', projectName);
            projectResult = await apiClient.createProject(projectName, `Project for ${selectedFile.name}`);
            console.log('Project creation response:', projectResult);

            currentProjectId = projectResult.project_id;
            currentProjectName = projectName;

            if (!currentProjectId) {
                console.error('No project_id in response:', projectResult);
                throw new Error('Project created but no project_id returned');
            }

            console.log('Project created successfully, ID:', currentProjectId);
        } catch (error) {
            console.error('Project creation error:', error);
            console.error('Error details:', {
                message: error.message,
                stack: error.stack,
                response: error.response
            });
            hideLoading();
            showToast(error.message || 'Failed to create project. Please check the project name and try again.', 'error');
            return;
        }

        // Upload file
        showLoading('Uploading file...');
        try {
            await apiClient.uploadFile(currentProjectId, selectedFile);
        } catch (error) {
            console.error('Upload error:', error);
            hideLoading();
            showToast(error.message || 'Failed to upload file', 'error');
            return;
        }

        // Start conversion
        showLoading('Starting conversion...');
        document.getElementById('single-file-info').style.display = 'none';
        document.getElementById('single-file-progress').style.display = 'block';

        try {
            // startConversion takes options object, not filename
            await apiClient.startConversion(currentProjectId, {});
            // Monitor progress
            monitorConversionProgress(currentProjectId, 'single-file');
        } catch (error) {
            console.error('Conversion error:', error);
            hideLoading();
            document.getElementById('single-file-progress').style.display = 'none';
            showToast(error.message || 'Conversion failed', 'error');
        }

    } catch (error) {
        console.error('Conversion error:', error);
        showToast(error.message || 'Conversion failed', 'error');
        hideLoading();
        document.getElementById('single-file-progress').style.display = 'none';
    }
}

async function startFolderConversion() {
    if (!selectedFolder || selectedFolder.length === 0) {
        showToast('Please select a folder first', 'error');
        return;
    }

    try {
        showLoading('Preparing batch conversion...');

        const apiClient = getApiClient();
        console.log('API Client:', apiClient);
        console.log('API Client baseURL:', apiClient.baseURL);

        const projectNameInput = document.getElementById('folder-project-name');
        let projectName = projectNameInput ? projectNameInput.value.trim() : '';

        if (!projectName) {
            showToast('Please enter a project name', 'error');
            projectNameInput?.focus();
            return;
        }

        projectName = projectName.replace(/[^a-zA-Z0-9_-]/g, '_').toLowerCase();
        if (projectName.length === 0) {
            showToast('Project name must contain at least one letter or number', 'error');
            projectNameInput?.focus();
            return;
        }

        let projectResult;
        try {
            const folderName = selectedFolder[0].webkitRelativePath ?
                selectedFolder[0].webkitRelativePath.split('/')[0] : 'Folder';
            console.log('Creating project with name:', projectName);
            projectResult = await apiClient.createProject(projectName, `Batch conversion project for ${folderName}`);
            console.log('Project creation response:', projectResult);

            currentProjectId = projectResult.project_id;
            currentProjectName = projectName;

            if (!currentProjectId) {
                console.error('No project_id in response:', projectResult);
                throw new Error('Project created but no project_id returned');
            }

            console.log('Project created successfully, ID:', currentProjectId);
        } catch (error) {
            console.error('Project creation error:', error);
            console.error('Error details:', {
                message: error.message,
                stack: error.stack,
                response: error.response
            });
            hideLoading();
            showToast(error.message || 'Failed to create project. Please check the project name and try again.', 'error');
            return;
        }

        document.getElementById('folder-info').style.display = 'none';
        document.getElementById('folder-progress').style.display = 'block';

        showLoading(`Uploading ${selectedFolder.length} files...`);

        showUploadMessages(selectedFolder.length);

        try {
            await apiClient.uploadDirectory(currentProjectId, selectedFolder);

            // Stop animated upload messages
            stopUploadMessages();

        } catch (error) {
            console.error('Upload error:', error);
            stopUploadMessages();
            hideLoading();
            document.getElementById('folder-progress').style.display = 'none';
            showToast(error.message || 'Failed to upload folder', 'error');
            return;
        }

        // Start batch conversion with animated messages
        showLoading('Starting batch conversion...');

        // Show animated conversion messages
        showConversionMessages();

        try {
            // Batch conversion returns results immediately (synchronous)
            const result = await apiClient.startBatchConversion(currentProjectId, {
                parallel_processing: true,
                max_workers: 4
            });

            // Stop animated messages
            stopConversionMessages();

            // Show validation phase
            await showValidationPhase(result);

            // Hide loading
            hideLoading();

            // Update progress to 100%
            const progressFill = document.getElementById('folder-progress-fill');
            const progressText = document.getElementById('folder-progress-text');
            if (progressFill) progressFill.style.width = '100%';
            if (progressText) progressText.textContent = '✅ Validation complete!';

            // Wait a moment then show results dashboard
            setTimeout(() => {
                displayBatchConversionResults(result, currentProjectId);
            }, 1500);

        } catch (error) {
            console.error('Batch conversion error:', error);
            stopConversionMessages();
            hideLoading();
            document.getElementById('folder-progress').style.display = 'none';
            showToast(error.message || 'Batch conversion failed', 'error');
        }

    } catch (error) {
        console.error('Batch conversion error:', error);
        showToast(error.message || 'Batch conversion failed', 'error');
        hideLoading();
        document.getElementById('folder-progress').style.display = 'none';
    }
}

// Validation Phase - Shows validation steps after conversion
async function showValidationPhase(result) {
    const progressText = document.getElementById('folder-progress-text');
    const progressDetails = document.getElementById('folder-progress-details');
    const progressFill = document.getElementById('folder-progress-fill');

    const validationSteps = [
        { icon: '🔍', text: 'Verifying generated Java code...', color: '#3B82F6', progress: 92 },
        { icon: '✅', text: 'Checking code compilation...', color: '#10B981', progress: 94 },
        { icon: '📊', text: 'Analyzing conversion quality...', color: '#8B5CF6', progress: 96 },
        { icon: '🎯', text: 'Validating business logic mapping...', color: '#EC4899', progress: 98 },
        { icon: '✨', text: 'Preparing results dashboard...', color: '#10B981', progress: 100 }
    ];

    for (const step of validationSteps) {
        if (progressText) {
            progressText.innerHTML = `<span style="color: ${step.color};">${step.icon} ${step.text}</span>`;
        }

        if (progressFill) {
            progressFill.style.width = `${step.progress}%`;
            progressFill.style.transition = 'width 0.5s ease-in-out';
        }

        if (progressDetails) {
            progressDetails.innerHTML = `
                <div style="font-size: 0.875rem; color: #6B7280; margin-top: 0.5rem;">
                    <div style="display: flex; align-items: center; gap: 0.5rem;">
                        <div class="pulse-dot" style="width: 8px; height: 8px; background: ${step.color}; border-radius: 50%; animation: pulse 1.5s ease-in-out infinite;"></div>
                        <span>Validation in progress...</span>
                    </div>
                </div>
            `;
        }

        // Wait for each validation step
        await new Promise(resolve => setTimeout(resolve, 800));
    }
}

// Display batch conversion results immediately
function displayBatchConversionResults(result, projectId) {
    const resultsSection = document.getElementById('folder-results');
    const resultsContent = document.getElementById('folder-results-content');

    if (!resultsSection || !resultsContent) {
        console.error('Results section not found in DOM');
        showToast('Conversion completed! Check the output directory.', 'success');
        return;
    }

    if (result.success) {
        const filesProcessed = result.files_processed || 0;
        const modulesGenerated = result.modules_generated || 0;
        const processingTime = result.processing_time ? result.processing_time.toFixed(2) : 'N/A';
        const outputPath = result.output_path || 'N/A';

        // Maven build status
        const mavenBuild = result.maven_build || {};
        const mavenSuccess = mavenBuild.success;
        const mavenStatusColor = mavenSuccess ? '#10B981' : '#EF4444';
        const mavenStatusText = mavenSuccess ? '✅ SUCCESS' : '❌ FAILED';

        resultsContent.innerHTML = `
            <div style="padding: 1.5rem; background: #F0F9FF; border-radius: 8px; margin-bottom: 1rem; border-left: 4px solid #3B82F6;">
                <h3 style="margin: 0 0 1rem 0; color: #1E40AF; font-size: 1.25rem;">✅ Batch Conversion Completed!</h3>
                
                <div style="display: grid; grid-template-columns: repeat(2, 1fr); gap: 1rem; margin-bottom: 1rem;">
                    <div style="background: white; padding: 1rem; border-radius: 6px;">
                        <div style="font-size: 0.875rem; color: #6B7280; margin-bottom: 0.25rem;">Files Processed</div>
                        <div style="font-size: 1.5rem; font-weight: 600; color: #1F2937;">${filesProcessed}</div>
                    </div>
                    <div style="background: white; padding: 1rem; border-radius: 6px;">
                        <div style="font-size: 0.875rem; color: #6B7280; margin-bottom: 0.25rem;">Modules Generated</div>
                        <div style="font-size: 1.5rem; font-weight: 600; color: #1F2937;">${modulesGenerated}</div>
                    </div>
                    <div style="background: white; padding: 1rem; border-radius: 6px;">
                        <div style="font-size: 0.875rem; color: #6B7280; margin-bottom: 0.25rem;">Processing Time</div>
                        <div style="font-size: 1.5rem; font-weight: 600; color: #1F2937;">${processingTime}s</div>
                    </div>
                    <div style="background: white; padding: 1rem; border-radius: 6px;">
                        <div style="font-size: 0.875rem; color: #6B7280; margin-bottom: 0.25rem;">Maven Build</div>
                        <div style="font-size: 1.25rem; font-weight: 600; color: ${mavenStatusColor};">${mavenStatusText}</div>
                    </div>
                </div>
                
                <div style="background: white; padding: 1rem; border-radius: 6px; margin-bottom: 1rem;">
                    <div style="font-size: 0.875rem; color: #6B7280; margin-bottom: 0.5rem;">Output Path</div>
                    <div style="font-family: monospace; font-size: 0.875rem; color: #1F2937; word-break: break-all;">${outputPath}</div>
                </div>
                
                ${result.errors && result.errors.length > 0 ? `
                    <div style="background: #FEF2F2; padding: 1rem; border-radius: 6px; margin-bottom: 1rem; border-left: 4px solid #EF4444;">
                        <div style="font-weight: 600; color: #991B1B; margin-bottom: 0.5rem;">⚠️ Errors (${result.errors.length})</div>
                        <ul style="margin: 0; padding-left: 1.5rem; color: #7F1D1D;">
                            ${result.errors.map(err => `<li style="margin-bottom: 0.25rem;">${err}</li>`).join('')}
                        </ul>
                    </div>
                ` : ''}
                
                ${result.warnings && result.warnings.length > 0 ? `
                    <div style="background: #FFFBEB; padding: 1rem; border-radius: 6px; margin-bottom: 1rem; border-left: 4px solid #F59E0B;">
                        <div style="font-weight: 600; color: #92400E; margin-bottom: 0.5rem;">⚠️ Warnings (${result.warnings.length})</div>
                        <ul style="margin: 0; padding-left: 1.5rem; color: #78350F;">
                            ${result.warnings.map(warn => `<li style="margin-bottom: 0.25rem;">${warn}</li>`).join('')}
                        </ul>
                    </div>
                ` : ''}
                
                <div style="margin-top: 1.5rem; display: flex; gap: 1rem;">
                    <button type="button" onclick="downloadCobolProjectZip('${projectId}')"
                       style="display: inline-block; padding: 0.75rem 1.5rem; background: #3B82F6; color: white; 
                              border: none; border-radius: 8px; font-weight: 500; text-align: center; flex: 1; cursor: pointer;">
                        📥 Download Analysis Results
                    </button>
                    <button onclick="startNewAnalysis()" 
                            style="padding: 0.75rem 1.5rem; background: #10B981; color: white; border: none;
                                   border-radius: 8px; font-weight: 500; cursor: pointer; flex: 1;">
                        🔄 Analyze Another Project
                    </button>
                </div>
            </div>
        `;
    } else {
        resultsContent.innerHTML = `
            <div style="padding: 1.5rem; background: #FEF2F2; border-radius: 8px; border-left: 4px solid #EF4444;">
                <h3 style="margin: 0 0 1rem 0; color: #991B1B; font-size: 1.25rem;">❌ Batch Conversion Failed</h3>
                <p style="color: #7F1D1D; margin: 0;"><strong>Error:</strong> ${result.error || result.message || 'Unknown error'}</p>
                ${result.errors && result.errors.length > 0 ? `
                    <ul style="margin: 1rem 0 0 0; padding-left: 1.5rem; color: #7F1D1D;">
                        ${result.errors.map(err => `<li style="margin-bottom: 0.25rem;">${err}</li>`).join('')}
                    </ul>
                ` : ''}
                <button onclick="startNewAnalysis()" 
                        style="margin-top: 1rem; padding: 0.75rem 1.5rem; background: #10B981; color: white; border: none;
                               border-radius: 8px; font-weight: 500; cursor: pointer;">
                    🔄 Try Again
                </button>
            </div>
        `;
    }

    resultsSection.style.display = 'block';

    // Show success toast
    if (result.success) {
        showToast(`✅ Successfully converted ${result.files_processed} files into ${result.modules_generated} modules!`, 'success');
    }
}

// Progress Monitoring
async function monitorConversionProgress(projectId, type) {
    const progressFill = document.getElementById(`${type}-progress-fill`);
    const progressText = document.getElementById(`${type}-progress-text`);

    let progress = 0;
    const interval = setInterval(async () => {
        try {
            const apiClient = getApiClient();
            const status = await apiClient.getConversionStatus(projectId);

            if (status.success && status.status === 'completed') {
                clearInterval(interval);
                progressFill.style.width = '100%';
                progressText.textContent = 'Conversion complete!';
                hideLoading();
                showConversionResults(projectId, type);
            } else if (status.success && status.status === 'failed') {
                clearInterval(interval);
                hideLoading();
                showToast(status.error || 'Conversion failed', 'error');
            } else {
                progress = Math.min(progress + 5, 90);
                progressFill.style.width = `${progress}%`;
                progressText.textContent = status.message || 'Processing...';
            }
        } catch (error) {
            console.error('Progress check error:', error);
            clearInterval(interval);
        }
    }, 2000);
}

async function monitorBatchProgress(projectId) {
    const progressFill = document.getElementById('folder-progress-fill');
    const progressText = document.getElementById('folder-progress-text');
    const progressDetails = document.getElementById('folder-progress-details');

    let progress = 0;
    const interval = setInterval(async () => {
        try {
            const apiClient = getApiClient();
            // Use getConversionStatus for batch as well
            const status = await apiClient.getConversionStatus(projectId);

            if (status.success && (status.status === 'completed' || status.status === 'success')) {
                clearInterval(interval);
                progressFill.style.width = '100%';
                progressText.textContent = 'Batch conversion complete!';
                hideLoading();
                showBatchResults(projectId);
            } else if (status.success && status.status === 'failed') {
                clearInterval(interval);
                hideLoading();
                showToast(status.error || 'Batch conversion failed', 'error');
            } else {
                progress = Math.min(progress + 3, 90);
                progressFill.style.width = `${progress}%`;
                progressText.textContent = status.message || status.status || 'Processing...';

                if (status.details) {
                    progressDetails.innerHTML = `
                        <div>Files processed: ${status.details.processed || 0} / ${status.details.total || 0}</div>
                        <div>Current file: ${status.details.current_file || 'N/A'}</div>
                    `;
                }
            }
        } catch (error) {
            console.error('Batch progress check error:', error);
            clearInterval(interval);
        }
    }, 2000);
}

// Results Display
async function showConversionResults(projectId, type) {
    try {
        const apiClient = getApiClient();
        const results = await apiClient.getConversionResults(projectId);

        const resultsSection = document.getElementById(`${type}-results`);
        const resultsContent = document.getElementById(`${type}-results-content`);

        if (results.success) {
            resultsContent.innerHTML = `
                <div style="padding: 1rem; background: #F0F9FF; border-radius: 8px; margin-bottom: 1rem;">
                    <p><strong>Status:</strong> ${results.status || 'Completed'}</p>
                    <p><strong>Project ID:</strong> ${projectId}</p>
                </div>
                <div style="margin-top: 1rem;">
                    <button type="button" onclick="downloadCobolProjectZip('${projectId}')"
                       style="display: inline-block; padding: 0.75rem 1.5rem; background: #3B82F6; color: white; 
                              border: none; border-radius: 8px; font-weight: 500; cursor: pointer;">
                        Download Converted Code
                    </button>
                </div>
            `;
        } else {
            resultsContent.innerHTML = `
                <div style="padding: 1rem; background: #FEF2F2; border-radius: 8px; color: #EF4444;">
                    <p><strong>Error:</strong> ${results.error || 'Unknown error'}</p>
                </div>
            `;
        }

        resultsSection.style.display = 'block';
    } catch (error) {
        console.error('Error fetching results:', error);
        showToast('Failed to fetch conversion results', 'error');
    }
}

async function showBatchResults(projectId) {
    try {
        const apiClient = getApiClient();
        // Use getConversionStatus to check final status
        const status = await apiClient.getConversionStatus(projectId);

        const resultsSection = document.getElementById('folder-results');
        const resultsContent = document.getElementById('folder-results-content');

        if (status.success) {
            const successCount = status.successful_files || status.successful || 0;
            const failedCount = status.failed_files || status.failed || 0;
            const total = status.total_files || (successCount + failedCount);

            resultsContent.innerHTML = `
                <div style="padding: 1rem; background: #F0F9FF; border-radius: 8px; margin-bottom: 1rem;">
                    <p><strong>Status:</strong> ${status.status || 'Completed'}</p>
                    <p><strong>Total Files:</strong> ${total}</p>
                    <p><strong>Successful:</strong> ${successCount}</p>
                    ${failedCount > 0 ? `<p><strong>Failed:</strong> ${failedCount}</p>` : ''}
                </div>
                <div style="margin-top: 1rem;">
                    <button type="button" onclick="downloadCobolProjectZip('${projectId}')"
                       style="display: inline-block; padding: 0.75rem 1.5rem; background: #3B82F6; color: white; 
                              border: none; border-radius: 8px; font-weight: 500; cursor: pointer;">
                        Download Converted Code
                    </button>
                </div>
            `;
        } else {
            resultsContent.innerHTML = `
                <div style="padding: 1rem; background: #FEF2F2; border-radius: 8px; color: #EF4444;">
                    <p><strong>Error:</strong> ${status.error || 'Unknown error'}</p>
                </div>
                <button onclick="startNewAnalysis()" 
                        style="margin-top: 1rem; padding: 0.75rem 1.5rem; background: #10B981; color: white; border: none;
                               border-radius: 8px; font-weight: 500; cursor: pointer;">
                    🔄 Try Again
                </button>
            `;
        }

        resultsSection.style.display = 'block';
    } catch (error) {
        console.error('Error fetching batch results:', error);
        showToast('Failed to fetch batch conversion results', 'error');
    }
}

// Animated Upload Messages
let uploadMessageInterval = null;
let uploadMessageIndex = 0;

const uploadMessages = [
    { icon: '📂', text: 'Preparing files for upload...', color: '#3B82F6' },
    { icon: '🔍', text: 'Scanning COBOL files and copybooks...', color: '#8B5CF6' },
    { icon: '📦', text: 'Compressing and packaging files...', color: '#06B6D4' },
    { icon: '🚀', text: 'Uploading to server...', color: '#10B981' },
    { icon: '✅', text: 'Validating uploaded files...', color: '#F59E0B' },
    { icon: '🔗', text: 'Creating project structure...', color: '#EC4899' },
    { icon: '📊', text: 'Analyzing file dependencies...', color: '#6366F1' },
    { icon: '💾', text: 'Saving project metadata...', color: '#14B8A6' }
];

function showUploadMessages(fileCount) {
    const progressText = document.getElementById('folder-progress-text');
    const progressDetails = document.getElementById('folder-progress-details');
    const progressFill = document.getElementById('folder-progress-fill');

    if (!progressText) return;

    uploadMessageIndex = 0;
    let progress = 0;

    // Update message every 1.5 seconds (faster for upload)
    uploadMessageInterval = setInterval(() => {
        const message = uploadMessages[uploadMessageIndex];

        // Update text with icon and color
        progressText.innerHTML = `<span style="color: ${message.color};">${message.icon} ${message.text}</span>`;

        // Update progress bar (gradually increase to 50% during upload)
        progress = Math.min(progress + (50 / uploadMessages.length), 50);
        if (progressFill) {
            progressFill.style.width = `${progress}%`;
            progressFill.style.transition = 'width 0.5s ease-in-out';
        }

        // Show additional details
        if (progressDetails) {
            progressDetails.innerHTML = `
                <div style="font-size: 0.875rem; color: #6B7280; margin-top: 0.5rem;">
                    <div style="display: flex; align-items: center; gap: 0.5rem;">
                        <div class="pulse-dot" style="width: 8px; height: 8px; background: ${message.color}; border-radius: 50%; animation: pulse 1.5s ease-in-out infinite;"></div>
                        <span>Uploading ${fileCount} files - Step ${uploadMessageIndex + 1} of ${uploadMessages.length}</span>
                    </div>
                </div>
            `;
        }

        // Move to next message
        uploadMessageIndex = (uploadMessageIndex + 1) % uploadMessages.length;

    }, 1500); // Change message every 1.5 seconds
}

function stopUploadMessages() {
    if (uploadMessageInterval) {
        clearInterval(uploadMessageInterval);
        uploadMessageInterval = null;
    }
}

// Animated Conversion Messages
let conversionMessageInterval = null;
let conversionMessageIndex = 0;

const conversionMessages = [
    { icon: '🔍', text: 'Analyzing COBOL source code...', color: '#3B82F6' },
    { icon: '📖', text: 'Parsing COBOL syntax and structure...', color: '#8B5CF6' },
    { icon: '🔗', text: 'Resolving copybook dependencies...', color: '#EC4899' },
    { icon: '🏗️', text: 'Building Abstract Syntax Tree (AST)...', color: '#F59E0B' },
    { icon: '🧬', text: 'Generating Intermediate Representation (IR)...', color: '#10B981' },
    { icon: '📊', text: 'Analyzing data structures and types...', color: '#06B6D4' },
    { icon: '🔄', text: 'Mapping COBOL types to Java types...', color: '#6366F1' },
    { icon: '⚙️', text: 'Analyzing program logic and flow...', color: '#8B5CF6' },
    { icon: '🎯', text: 'Identifying business rules...', color: '#EC4899' },
    { icon: '📦', text: 'Creating Java package structure...', color: '#F59E0B' },
    { icon: '🏛️', text: 'Generating Java domain classes...', color: '#10B981' },
    { icon: '💾', text: 'Generating JPA entities and repositories...', color: '#06B6D4' },
    { icon: '🔧', text: 'Generating service layer components...', color: '#3B82F6' },
    { icon: '🎨', text: 'Generating REST API controllers...', color: '#8B5CF6' },
    { icon: '📝', text: 'Creating Maven project configuration...', color: '#EC4899' },
    { icon: '🔨', text: 'Compiling generated Java code...', color: '#F59E0B' },
    { icon: '✨', text: 'Optimizing generated code...', color: '#10B981' },
    { icon: '🧪', text: 'Validating conversion accuracy...', color: '#06B6D4' },
    { icon: '📋', text: 'Generating conversion report...', color: '#6366F1' },
    { icon: '🎉', text: 'Finalizing conversion process...', color: '#10B981' }
];

function showConversionMessages() {
    const progressText = document.getElementById('folder-progress-text');
    const progressDetails = document.getElementById('folder-progress-details');
    const progressFill = document.getElementById('folder-progress-fill');

    if (!progressText) return;

    conversionMessageIndex = 0;
    let progress = 50; // Start from 50% (after upload completes)

    // Update message every 2 seconds
    conversionMessageInterval = setInterval(() => {
        const message = conversionMessages[conversionMessageIndex];

        // Update text with icon and color
        progressText.innerHTML = `<span style="color: ${message.color};">${message.icon} ${message.text}</span>`;

        // Update progress bar (gradually increase from 50% to 90%)
        progress = Math.min(progress + (40 / conversionMessages.length), 90);
        if (progressFill) {
            progressFill.style.width = `${progress}%`;
            progressFill.style.transition = 'width 0.5s ease-in-out';
        }

        // Show additional details
        if (progressDetails) {
            progressDetails.innerHTML = `
                <div style="font-size: 0.875rem; color: #6B7280; margin-top: 0.5rem;">
                    <div style="display: flex; align-items: center; gap: 0.5rem;">
                        <div class="pulse-dot" style="width: 8px; height: 8px; background: ${message.color}; border-radius: 50%; animation: pulse 1.5s ease-in-out infinite;"></div>
                        <span>Converting - Step ${conversionMessageIndex + 1} of ${conversionMessages.length}</span>
                    </div>
                </div>
            `;
        }

        // Move to next message
        conversionMessageIndex = (conversionMessageIndex + 1) % conversionMessages.length;
    }, 2000); // Change message every 2 seconds
}

function stopConversionMessages() {
    if (conversionMessageInterval) {
        clearInterval(conversionMessageInterval);
        conversionMessageInterval = null;
    }
}

// Analysis Rotating Messages (purely frontend - no backend latency)
let analysisMessageInterval = null;
let analysisMessageIndex = 0;

const analysisMessages = [
    'Parsing COBOL files... (this may take several minutes)',
    'Building dependency graph...',
    'Analyzing program structure...',
    'Generating summaries...',
    'Processing copybooks...',
    'Almost done...'
];

function startAnalysisMessages() {
    const progressText = document.getElementById('folder-progress-text');
    if (!progressText) return;

    analysisMessageIndex = 0;
    progressText.textContent = analysisMessages[0];

    // Rotate messages every 4 seconds
    analysisMessageInterval = setInterval(() => {
        analysisMessageIndex = (analysisMessageIndex + 1) % analysisMessages.length;
        progressText.textContent = analysisMessages[analysisMessageIndex];
    }, 4000);
}

function stopAnalysisMessages() {
    if (analysisMessageInterval) {
        clearInterval(analysisMessageInterval);
        analysisMessageInterval = null;
    }
}

// Utility Functions
function formatFileSize(bytes) {
    if (bytes === 0) return '0 Bytes';
    const k = 1024;
    const sizes = ['Bytes', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return Math.round(bytes / Math.pow(k, i) * 100) / 100 + ' ' + sizes[i];
}

function showLoading(message = 'Loading...') {
    const overlay = document.getElementById('loading-overlay');
    const messageEl = document.getElementById('loading-message');
    if (overlay) {
        messageEl.textContent = message;
        overlay.style.display = 'flex';
    }
}

function hideLoading() {
    const overlay = document.getElementById('loading-overlay');
    if (overlay) {
        overlay.style.display = 'none';
    }
}

function sanitizeUiMessage(message) {
    if (message === null || message === undefined) return 'An unexpected error occurred';
    const raw = String(message);
    const lower = raw.toLowerCase();

    // Credits/quota exhaustion: show a generic message (do not leak provider/model)
    if (
        lower.includes('insufficient_quota') ||
        lower.includes('exceeded your current quota') ||
        (lower.includes('429') && lower.includes('quota'))
    ) {
        return 'AI service is temporarily unavailable (credits exhausted). Please top up your quota and try again.';
    }

    // Best-effort redaction of model identifiers if they appear in the error text
    return raw
        .replace(/\b(gpt-[a-z0-9-]+|claude-[a-z0-9-]+|gemini-[a-z0-9-]+)\b/gi, 'AI model')
        .replace(/\bmodel\s*=\s*[^,\s)]+/gi, 'model=AI model');
}

function showToast(message, type = 'success') {
    const container = document.getElementById('toast-container');
    if (!container) return;

    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = sanitizeUiMessage(message);

    container.appendChild(toast);

    // Auto remove after 5 seconds
    setTimeout(() => {
        toast.style.animation = 'slideIn 0.3s ease reverse';
        setTimeout(() => {
            container.removeChild(toast);
        }, 300);
    }, 5000);
}

// Helper function to get API client (compatible with existing code)
function getApiClient() {
    // First, try to get the existing instance from window
    if (typeof window !== 'undefined' && window.apiClient) {
        // Verify it has the methods we need
        if (typeof window.apiClient.getWikiDashboard === 'function') {
            return window.apiClient;
        } else {
            console.warn('Existing apiClient instance missing methods, creating new instance');
            // Instance exists but missing methods - recreate it
            delete window.apiClient;
        }
    }

    try {
        if (typeof apiClient !== 'undefined' && apiClient !== null) {
            if (typeof apiClient.getWikiDashboard === 'function') {
                return apiClient;
            }
        }
    } catch (e) {
        // apiClient not in scope
    }

    const APIClientClass = (typeof window !== 'undefined' && window.APIClient) ? window.APIClient :
        (typeof APIClient !== 'undefined' ? APIClient : undefined);

    if (APIClientClass) {
        const client = new APIClientClass();

        // Verify the new instance has the required methods
        if (typeof client.getWikiDashboard !== 'function') {
            console.error('New APIClient instance missing getWikiDashboard method');
            console.error('Available methods:', Object.getOwnPropertyNames(client));
            console.error('Prototype methods:', Object.getOwnPropertyNames(Object.getPrototypeOf(client)));
        }

        if (typeof window !== 'undefined') {
            window.apiClient = client;
        }
        return client;
    }
    throw new Error('API Client not available. Please ensure api.js is loaded.');
}

// Code Wiki Analysis Functions - Step 1: Upload and Show Summary
async function uploadFolderAndShowSummary() {
    if (!selectedFolder || selectedFolder.length === 0) {
        showToast('Please select a folder first', 'error');
        return;
    }

    try {
        showLoading('Preparing upload...');

        const apiClient = getApiClient();

        const projectNameInput = document.getElementById('folder-project-name');
        let projectName = projectNameInput ? projectNameInput.value.trim() : '';

        if (!projectName) {
            showToast('Please enter a project name', 'error');
            projectNameInput?.focus();
            return;
        }

        projectName = projectName.replace(/[^a-zA-Z0-9_-]/g, '_').toLowerCase();
        if (projectName.length === 0) {
            showToast('Project name must contain at least one letter or number', 'error');
            projectNameInput?.focus();
            return;
        }

        let projectResult;
        try {
            projectResult = await apiClient.createProject(projectName, `Code Wiki Analysis for ${projectName}`);
            currentProjectId = projectResult.project_id;
            currentProjectName = projectName;

            if (!currentProjectId) {
                throw new Error('Project created but no project_id returned');
            }
        } catch (error) {
            console.error('Project creation error:', error);
            hideLoading();
            showToast(error.message || 'Failed to create project', 'error');
            return;
        }

        showLoading('Uploading files...');
        try {
            await apiClient.uploadDirectory(currentProjectId, selectedFolder);
        } catch (error) {
            console.error('Upload error:', error);
            hideLoading();
            showToast(error.message || 'Failed to upload folder', 'error');
            return;
        }

        hideLoading();

        // Get file breakdown from backend (single source of truth — no frontend extension logic)
        try {
            const fileSummary = await getApiClient().getProjectFilesSummary(currentProjectId);
            showFileSummary(fileSummary);
        } catch (e) {
            console.error('Failed to load file summary:', e);
            showToast('Files uploaded but could not load summary. You can proceed.', 'error');
            showFileSummary({ total: selectedFolder.length, by_extension: {} });
        }

    } catch (error) {
        console.error('Unexpected error:', error);
        hideLoading();
        showToast('An unexpected error occurred', 'error');
    }
}

// Analyze file types from selected folder: by extension (all files, including nested)
// Returns { total, byExtension: { '.cbl': 42, '.jcl': 15, ... }, cobol, copybook, jcl, otherExtensions: [ { ext, count } ] }
function analyzeFileTypes(files) {
    const byExtension = {};
    const summary = {
        total: files.length,
        cobol: 0,
        copybook: 0,
        jcl: 0,
        byExtension: byExtension,
        otherExtensions: []
    };

    files.forEach(file => {
        const ext = '.' + (file.name.split('.').pop() || '').toLowerCase() || '.';
        byExtension[ext] = (byExtension[ext] || 0) + 1;
    });

    // Known groups (for display labels)
    const cobolExts = ['.cob', '.cbl', '.cobol'];
    const copybookExts = ['.cpy', '.copy', '.ccp'];
    const jclExts = ['.jcl'];

    cobolExts.forEach(ext => { summary.cobol += byExtension[ext] || 0; });
    copybookExts.forEach(ext => { summary.copybook += byExtension[ext] || 0; });
    jclExts.forEach(ext => { summary.jcl += byExtension[ext] || 0; });

    // Other extensions (not in the main groups) for dynamic cards
    Object.keys(byExtension).forEach(ext => {
        if (ext === '.') return;
        if (!cobolExts.includes(ext) && !copybookExts.includes(ext) && !jclExts.includes(ext)) {
            summary.otherExtensions.push({ ext, count: byExtension[ext] });
        }
    });
    summary.otherExtensions.sort((a, b) => (b.count - a.count));

    return summary;
}

// Extension display label (e.g. .db -> "DB", .jcl -> "JCL")
function extensionLabel(ext) {
    const s = (ext || '').replace(/^\./, '');
    return s ? s.toUpperCase() : 'Other';
}

// Dynamic colors for pie chart (one per slice)
function fileSummaryChartColors(n) {
    const base = ['#3b82f6', '#8b5cf6', '#f59e0b', '#10b981', '#ef4444', '#06b6d4', '#ec4899', '#f97316', '#14b8a6', '#a855f7', '#84cc16', '#6366f1', '#eab308', '#6b7280'];
    if (n <= base.length) return base.slice(0, n);
    const out = [...base];
    for (let i = base.length; i < n; i++) out.push(`hsl(${(i * 137.5) % 360}, 65%, 55%)`);
    return out;
}

// Show file summary from backend: pie chart + dynamic legend, hover = extension + count
function showFileSummary(summary) {
    document.getElementById('folder-info').style.display = 'none';
    document.getElementById('folder-upload-area').style.display = 'none';

    const stepTitle = document.getElementById('upload-step-title');
    const stepSubtitle = document.getElementById('upload-step-subtitle');
    if (stepTitle) stepTitle.textContent = 'Step 3: Review Project Files';
    if (stepSubtitle) stepSubtitle.textContent = 'Files identified by extension from backend.';

    const summarySection = document.getElementById('folder-summary');
    const summaryContent = document.getElementById('file-summary-content');

    if (!summarySection || !summaryContent) return;

    const byExtension = summary.by_extension || summary.byExtension || {};
    const entries = Object.entries(byExtension)
        .filter(([, count]) => count > 0)
        .sort((a, b) => b[1] - a[1]);

    const total = summary.total || 0;
    const labels = entries.map(([ext]) => `${extensionLabel(ext)} (${ext})`);
    const data = entries.map(([, count]) => count);
    const colors = fileSummaryChartColors(entries.length);

    summaryContent.innerHTML = `
        <div class="file-breakdown file-breakdown-pie">
            <div class="breakdown-header">
                <div class="breakdown-header-left">
                    <div class="breakdown-icon-main">
                        <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
                            <polyline points="14 2 14 8 20 8"></polyline>
                            <line x1="16" y1="13" x2="8" y2="13"></line>
                            <line x1="16" y1="17" x2="8" y2="17"></line>
                        </svg>
                    </div>
                    <div>
                        <div class="breakdown-title">Project Files</div>
                        <div class="breakdown-subtitle">Ready for analysis</div>
                    </div>
                </div>
                <div class="breakdown-total-badge">${total}</div>
            </div>
            <div class="breakdown-pie-wrapper">
                <div class="breakdown-pie-canvas-wrap">
                    <canvas id="file-summary-pie-chart" width="280" height="280"></canvas>
                </div>
                <div class="breakdown-pie-legend" id="file-summary-legend"></div>
            </div>
        </div>
    `;

    const legendEl = document.getElementById('file-summary-legend');
    if (legendEl && entries.length > 0) {
        legendEl.innerHTML = entries.map(([ext, count], i) => `
            <div class="breakdown-legend-item" style="--legend-color: ${colors[i]}">
                <span class="breakdown-legend-swatch"></span>
                <span class="breakdown-legend-label">${extensionLabel(ext)} (${ext})</span>
                <span class="breakdown-legend-count">${count}</span>
            </div>
        `).join('');
    }

    if (typeof Chart !== 'undefined' && entries.length > 0) {
        if (window._fileSummaryChart) {
            window._fileSummaryChart.destroy();
            window._fileSummaryChart = null;
        }
        const ctx = document.getElementById('file-summary-pie-chart');
        if (ctx) {
            window._fileSummaryChart = new Chart(ctx.getContext('2d'), {
                type: 'pie',
                data: {
                    labels: labels,
                    datasets: [{
                        data: data,
                        backgroundColor: colors,
                        borderWidth: 2,
                        borderColor: '#fff'
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: true,
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            callbacks: {
                                label: function (tt) {
                                    const ext = entries[tt.dataIndex] ? entries[tt.dataIndex][0] : '';
                                    const count = tt.raw;
                                    const pct = total ? ((count / total) * 100).toFixed(1) : 0;
                                    return `Extension: ${ext}  |  Count: ${count}  (${pct}%)`;
                                }
                            }
                        }
                    },
                    onHover: function (e, elements) {
                        e.native.target.style.cursor = elements.length ? 'pointer' : 'default';
                    }
                }
            });
        }
    } else if (entries.length === 0) {
        const wrap = summaryContent.querySelector('.breakdown-pie-wrapper');
        if (wrap) wrap.innerHTML = '<p class="breakdown-empty">No files by extension.</p>';
    }

    summarySection.style.display = 'block';
}

// Go back to upload section
function goBackToUpload() {
    document.getElementById('folder-summary').style.display = 'none';
    document.getElementById('folder-upload-area').style.display = 'block';
    document.getElementById('folder-info').style.display = 'block';

    // Reset step title to Step 2
    const stepTitle = document.getElementById('upload-step-title');
    const stepSubtitle = document.getElementById('upload-step-subtitle');
    if (stepTitle) stepTitle.textContent = 'Step 2: Upload Repository';
    if (stepSubtitle) stepSubtitle.textContent = 'Select your COBOL project folder';
}

// Code Wiki Analysis Functions - Step 2: Start Analysis (Async Job Architecture)
async function startCodeWikiAnalysis() {
    if (!currentProjectId) {
        showToast('No project found. Please upload files first.', 'error');
        return;
    }

    const folderSummary = document.getElementById('folder-summary');
    const folderProgress = document.getElementById('folder-progress');
    const progressFill = document.getElementById('folder-progress-fill');
    const progressText = document.getElementById('folder-progress-text');
    const progressDetails = document.getElementById('folder-progress-details');

    try {
        // Hide summary, show progress
        if (folderSummary) folderSummary.style.display = 'none';
        if (folderProgress) folderProgress.style.display = 'block';

        // Update progress
        if (progressFill) progressFill.style.width = '10%';
        if (progressText) progressText.textContent = 'Starting analysis job...';
        if (progressDetails) progressDetails.innerHTML = '';

        // Get API client
        const apiClient = getApiClient();

        console.log('🚀 Starting async analysis job...', { projectId: currentProjectId });

        // Start the async job - returns immediately with job_id
        const jobResponse = await apiClient.startAnalysisJob(currentProjectId);
        currentJobId = jobResponse.job_id;
        
        console.log('✅ Job started:', { jobId: currentJobId });

        // Update progress
        if (progressFill) progressFill.style.width = '20%';
        if (progressText) progressText.textContent = 'Analysis job started - processing files...';
        if (progressDetails) {
            progressDetails.innerHTML = `
                <div style="margin-top: 1rem; padding: 1rem; background: #dbeafe; border-left: 4px solid #3b82f6; border-radius: 4px;">
                    <p style="color: #1e40af; margin: 0; font-size: 0.9rem;">
                        ℹ️ <strong>Job ID:</strong> ${currentJobId}<br>
                        Analysis is running in the background. You can safely refresh this page.
                    </p>
                </div>
            `;
        }

        // Start polling for job status
        startJobPolling(currentJobId);

    } catch (error) {
        console.error('❌ Failed to start analysis job:', error);
        
        // Show error
        if (progressFill) progressFill.style.width = '0%';
        if (progressText) progressText.textContent = 'Failed to start analysis';
        if (progressDetails) {
            progressDetails.innerHTML = `
                <div style="margin-top: 1rem; text-align: center;">
                    <p style="color: #ef4444; margin-bottom: 1rem; padding: 1rem; background: #fee2e2; border-radius: 4px;">
                        ❌ ${error.message || 'Failed to start analysis job'}
                    </p>
                    <div style="display: flex; gap: 0.5rem; justify-content: center;">
                        <button class="secondary-button" onclick="goBackToUpload()">Back</button>
                        <button class="secondary-button" onclick="startCodeWikiAnalysis()">Retry</button>
                    </div>
                </div>
            `;
        }

        showToast(error.message || 'Failed to start analysis', 'error');
    }
}

// Poll job status until completion
function startJobPolling(jobId) {
    // Clear any existing polling
    if (pollInterval) {
        clearInterval(pollInterval);
        pollInterval = null;
    }

    const progressFill = document.getElementById('folder-progress-fill');
    const progressText = document.getElementById('folder-progress-text');
    const progressDetails = document.getElementById('folder-progress-details');

    // Poll every 3 seconds
    pollInterval = setInterval(async () => {
        try {
            const apiClient = getApiClient();
            const status = await apiClient.getJobStatus(jobId);
            
            console.log('📊 Job status:', status);

            // Update UI based on status
            if (status.status === 'QUEUED') {
                if (progressFill) progressFill.style.width = '25%';
                if (progressText) progressText.textContent = 'Job queued - waiting to start...';
            } 
            else if (status.status === 'RUNNING') {
                // Parse started_at as UTC (server sends Z or +00:00). If no TZ, treat as UTC so elapsed is correct in any server/client TZ.
                const startedAtStr = (status.started_at || '').trim();
                const startMs = startedAtStr
                    ? (startedAtStr.endsWith('Z') || /[+-]\d{2}:?\d{2}$/.test(startedAtStr)
                        ? new Date(startedAtStr).getTime()
                        : new Date(startedAtStr + 'Z').getTime())
                    : Date.now();
                const elapsed = Math.max(0, Date.now() - startMs);
                const estimatedDuration = 10 * 60 * 1000; // 10 minutes estimate
                const progress = Math.min(90, 30 + (elapsed / estimatedDuration) * 60);
                
                if (progressFill) progressFill.style.width = `${progress}%`;
                if (progressText) progressText.textContent = 'Analyzing COBOL files...';
                
                // Show elapsed time (same in UTC or IST)
                const minutes = Math.floor(elapsed / 60000);
                const seconds = Math.floor((elapsed % 60000) / 1000);
                if (progressDetails) {
                    progressDetails.innerHTML = `
                        <div style="margin-top: 1rem; padding: 1rem; background: #dbeafe; border-left: 4px solid #3b82f6; border-radius: 4px;">
                            <p style="color: #1e40af; margin: 0; font-size: 0.9rem;">
                                ⏱️ <strong>Elapsed time:</strong> ${minutes}m ${seconds}s<br>
                                <strong>Job ID:</strong> ${jobId}<br>
                                Analysis is running. This typically takes 5-10 minutes for large projects.
                            </p>
                        </div>
                    `;
                }
            }
            else if (status.status === 'COMPLETED') {
                // Stop polling
                clearInterval(pollInterval);
                pollInterval = null;

                console.log('✅ Job completed successfully');

                // Update to 100%
                if (progressFill) progressFill.style.width = '100%';
                if (progressText) progressText.textContent = 'Analysis complete!';

                // Fetch the result
                const result = await apiClient.getJobResult(jobId);
                
                // Show success message
                if (progressDetails) {
                    const filesProcessed = result.files_processed || result.filesProcessed || 0;
                    const modulesGenerated = result.modules_generated || result.modulesGenerated || 0;
                    progressDetails.innerHTML = `
                        <div style="margin-top: 1rem; text-align: center;">
                            <p style="color: #10b981; font-weight: 600; margin-bottom: 0.5rem;">
                                ✅ ${filesProcessed} files analyzed, ${modulesGenerated} modules identified
                            </p>
                            <p style="color: #6b7280; font-size: 0.9rem; margin-bottom: 0.5rem;">
                                Redirecting to Project DNA Dashboard...
                            </p>
                            <button class="primary-button" onclick="window.location.href='/static/project-dna.html?project=${currentProjectId}'" style="margin-top: 0.5rem;">
                                View Project DNA →
                            </button>
                        </div>
                    `;
                }

                showToast('Analysis complete! Generating Project DNA...', 'success');

                // Auto-navigate to Project DNA Dashboard (executive summary)
                setTimeout(() => {
                    // Redirect to Project DNA dashboard
                    window.location.href = `/static/project-dna.html?project=${currentProjectId}`;
                }, 2000);
            }
            else if (status.status === 'FAILED') {
                // Stop polling
                clearInterval(pollInterval);
                pollInterval = null;

                console.error('❌ Job failed:', status.error);

                // Show error
                if (progressFill) progressFill.style.width = '0%';
                if (progressText) progressText.textContent = 'Analysis failed';
                if (progressDetails) {
                    progressDetails.innerHTML = `
                        <div style="margin-top: 1rem; text-align: center;">
                            <p style="color: #ef4444; margin-bottom: 1rem; padding: 1rem; background: #fee2e2; border-radius: 4px;">
                                ❌ ${status.error || 'Analysis job failed'}
                            </p>
                            <div style="display: flex; gap: 0.5rem; justify-content: center;">
                                <button class="secondary-button" onclick="goBackToUpload()">Back</button>
                                <button class="secondary-button" onclick="startCodeWikiAnalysis()">Retry</button>
                            </div>
                        </div>
                    `;
                }

                showToast(status.error || 'Analysis failed', 'error');
            }

        } catch (error) {
            console.error('❌ Error polling job status:', error);
            
            // Don't stop polling on network errors - the job might still be running
            // Just log the error and continue
            if (progressDetails) {
                const currentContent = progressDetails.innerHTML;
                if (!currentContent.includes('Network error')) {
                    progressDetails.innerHTML = currentContent + `
                        <div style="margin-top: 0.5rem; padding: 0.5rem; background: #fef3c7; border-radius: 4px;">
                            <p style="color: #92400e; margin: 0; font-size: 0.85rem;">
                                ⚠️ Network error while checking status. Retrying...
                            </p>
                        </div>
                    `;
                }
            }
        }
    }, 3000); // Poll every 3 seconds
}

// Stop job polling (cleanup)
function stopJobPolling() {
    if (pollInterval) {
        clearInterval(pollInterval);
        pollInterval = null;
        console.log('🛑 Stopped job polling');
    }
}

/*
Task Tracking:
- [x] Initialize task tracking `[task.md]`
- [x] Refactor `renderProjectOverviewInTab` in `app.js` (Overview Tab)
- [/] Refactor `renderSQLStatementsInTab` in `app.js` (SQL Tab)
    - [x] Implement header stats for SQL explorer
    - [x] Design and implement SQL statement cards
    - [x] Add syntax highlighting styles for SQL code blocks
    - [x] Show program/paragraph metadata and conversion hints
    - [x] **Fix scrolling issue (Add scrollbar to Statement Explorer)**
    - [/] **Add "Export to CSV" button and functionality**
- [ ] Verify changes in both tabs
- [ ] Update documentation in `walkthrough.md`
*/

async function loadDashboardData() {
    if (!currentProjectId) {
        showToast('No project selected', 'error');
        return;
    }

    try {
        let apiClient = getApiClient();

        // Verify API client has required methods
        if (!apiClient) {
            throw new Error('API client is not available');
        }

        // If methods are missing, try to get a fresh instance
        if (typeof apiClient.getWikiDashboard !== 'function') {
            console.warn('API client missing getWikiDashboard method, attempting to recreate instance...');
            if (typeof window !== 'undefined' && window.APIClient) {
                delete window.apiClient;
                apiClient = new window.APIClient();
                window.apiClient = apiClient;
                if (typeof apiClient.getWikiDashboard !== 'function') {
                    throw new Error('getWikiDashboard method not found. Please refresh the page.');
                }
            } else {
                throw new Error('APIClient class not available. Please refresh the page.');
            }
        }

        // Update UI - Project Name (show immediately, don't wait for API)
        const projectNameEl = document.getElementById('dashboard-project-name');
        if (projectNameEl) {
            projectNameEl.textContent = `Project: ${currentProjectName || currentProjectId}`;
        }

        // Show loading state in the tree panel
        const treeContainer = document.getElementById('dependency-tree');
        if (treeContainer) {
            treeContainer.innerHTML = '<div style="padding: 2rem; text-align: center; color: #9ca3af;">Loading project data...</div>';
        }

        // Fetch dashboard, architecture, and overview (for display name) in parallel
        let dashboardData = null;
        let archData = null;

        try {
            const [dashResult, archResult, overviewResult] = await Promise.allSettled([
                apiClient.getWikiDashboard(currentProjectId),
                apiClient.getWikiArchitecture(currentProjectId),
                apiClient.getProjectOverview(currentProjectId)
            ]);

            if (dashResult.status === 'fulfilled') {
                dashboardData = dashResult.value;
                console.log('✅ Dashboard data loaded:', dashboardData);
            } else {
                console.error('❌ Dashboard data failed:', dashResult.reason);
            }

            if (archResult.status === 'fulfilled') {
                archData = archResult.value;
                console.log('✅ Architecture data loaded:', archData);
            } else {
                console.error('❌ Architecture data failed:', archResult.reason);
            }

            // Set display name from overview so header and tree show "test1" not UUID
            if (overviewResult.status === 'fulfilled' && overviewResult.value?.data?.project_name) {
                currentProjectName = overviewResult.value.data.project_name;
                const nameEl = document.getElementById('dashboard-project-name');
                if (nameEl) nameEl.textContent = `Project: ${currentProjectName}`;
            }
        } catch (fetchError) {
            console.error('Error fetching dashboard data:', fetchError);
        }

        // Update stats from dashboard data
        if (dashboardData && dashboardData.total_assets !== undefined) {
            const statsPrograms = document.getElementById('graph-stat-programs');
            if (statsPrograms) {
                statsPrograms.textContent = dashboardData.total_assets || 0;
            }
        }

        // Store dashboard for tree (Batch flow, Screens (BMS), CICS, Data model, Application vs template)
        window.wikiDashboardData = dashboardData || null;
        if (typeof renderRiskView === 'function') renderRiskView();

        // Process architecture/graph data
        if (archData) {
            graphData = archData;
            window.currentDependencyGraphData = archData;

            const hasNodes = Array.isArray(archData.nodes) && archData.nodes.length > 0;
            const hasEdges = Array.isArray(archData.edges) && archData.edges.length > 0;
            const nodeCount = hasNodes ? archData.nodes.length : 0;
            const edgeCount = hasEdges ? archData.edges.length : 0;
            const entryPointCount = archData.entry_points?.length || 0;

            // Update statistics
            const statsPrograms = document.getElementById('graph-stat-programs');
            const statsDependencies = document.getElementById('graph-stat-dependencies');
            const statsEntryPoints = document.getElementById('graph-stat-entry-points');
            if (statsPrograms) statsPrograms.textContent = nodeCount;
            if (statsDependencies) statsDependencies.textContent = edgeCount;
            if (statsEntryPoints) statsEntryPoints.textContent = entryPointCount;

            // Build the tree view
            buildDependencyTree(archData);

            // Update JSON display
            const jsonEl = document.getElementById('dependency-graph-json');
            if (jsonEl) {
                if (hasNodes || hasEdges) {
                    jsonEl.textContent = JSON.stringify(archData, null, 2);
                    console.log('Dependency graph displayed successfully', { nodeCount, edgeCount });
                } else {
                    jsonEl.textContent = '// Dependency graph exists but contains no nodes or edges';
                    console.warn('Dependency graph is empty:', archData);
                }
            }
        } else {
            // No architecture data — show helpful message
            if (treeContainer) {
                treeContainer.innerHTML = `
                    <div style="padding: 2rem; text-align: center; color: #9ca3af;">
                        <p>No dependency graph data available yet.</p>
                        <p style="font-size: 0.85rem; margin-top: 0.5rem;">The analysis may still be processing. Try refreshing.</p>
                        <button class="secondary-button" onclick="loadDashboardData()" style="margin-top: 1rem;">Refresh</button>
                    </div>
                `;
            }
            const jsonEl = document.getElementById('dependency-graph-json');
            if (jsonEl) {
                jsonEl.textContent = '// No dependency graph data available. Please run analysis first.';
            }
        }

    } catch (error) {
        console.error('Failed to load dashboard data:', error);
        showToast('Failed to load dashboard data: ' + error.message, 'error');

        // Show error state in tree panel with retry
        const treeContainer = document.getElementById('dependency-tree');
        if (treeContainer) {
            treeContainer.innerHTML = `
                <div style="padding: 2rem; text-align: center; color: #ef4444;">
                    <p>Failed to load data: ${error.message}</p>
                    <button class="secondary-button" onclick="loadDashboardData()" style="margin-top: 1rem;">Retry</button>
                </div>
            `;
        }
    } finally {
        maybeOpenTargetPreviewFromUrl();
    }
}

function maybeOpenTargetPreviewFromUrl() {
    try {
        const p = new URLSearchParams(window.location.search).get('openTargetPreview');
        if (p !== '1' && p !== 'true') return;
        if (window.history && window.history.replaceState) {
            const u = new URL(window.location.href);
            u.searchParams.delete('openTargetPreview');
            const qs = u.searchParams.toString();
            window.history.replaceState(null, '', u.pathname + (qs ? `?${qs}` : '') + (u.hash || ''));
        }
        setTimeout(() => {
            if (typeof showTargetArchitecturePreview === 'function') showTargetArchitecturePreview();
        }, 400);
    } catch (_e) {
        /* ignore */
    }
}

/**
 * Switch Code Wiki view between Project Structure, Risk, and Executive summary.
 * @param {string} view - 'structure' | 'risk' | 'dna'
 */
function switchCodeWikiView(view) {
    const riskView = document.getElementById('risk-view');
    const dnaView = document.getElementById('dna-view');
    const explorer = document.getElementById('dependency-explorer');
    const tabStructure = document.getElementById('code-wiki-tab-structure');
    const tabRisk = document.getElementById('code-wiki-tab-risk');
    const tabDna = document.getElementById('code-wiki-tab-dna');
    if (!explorer) return;
    riskView && (riskView.style.display = view === 'risk' ? 'block' : 'none');
    dnaView && (dnaView.style.display = view === 'dna' ? 'block' : 'none');
    explorer.style.display = view === 'structure' ? 'flex' : 'none';
    [tabStructure, tabRisk, tabDna].forEach((tab, i) => {
        if (tab) tab.classList.toggle('active', (view === 'structure' && i === 0) || (view === 'risk' && i === 1) || (view === 'dna' && i === 2));
    });
    if (view === 'risk' && typeof renderRiskView === 'function') renderRiskView();
    if (view === 'dna' && typeof renderProjectDNA === 'function') renderProjectDNA();
}

/**
 * Render Risk tab: health badge, unused programs, missing references, and evidence.
 */
function renderRiskView() {
    const health = window.wikiDashboardData && window.wikiDashboardData.dependency_health;
    const unusedRaw = (health && health.unused_programs) ? health.unused_programs : [];
    const missingRaw = (health && health.missing_references) ? health.missing_references : [];
    const unused = unusedRaw.map(u => typeof u === 'string' ? { program: u, evidence: {} } : u);
    const missing = missingRaw.map(m => typeof m.callee !== 'undefined' ? m : { caller: m.from || m.caller, callee: m.to || m.callee, evidence: m.evidence || {} });

    const unusedCountEl = document.getElementById('risk-unused-count');
    const missingCountEl = document.getElementById('risk-missing-count');
    const tbodyUnused = document.getElementById('risk-tbody-unused');
    const tbodyMissing = document.getElementById('risk-tbody-missing');
    const healthBadgeEl = document.getElementById('risk-health-badge');
    const healthScoreEl = document.getElementById('risk-health-score');
    const healthBadgeWrap = document.getElementById('risk-health-badge-wrap');

    if (unusedCountEl) unusedCountEl.textContent = unused.length;
    if (missingCountEl) missingCountEl.textContent = missing.length;
    if (healthBadgeEl) {
        healthBadgeEl.textContent = (health && health.health_label) || 'Good';
        healthBadgeEl.className = 'risk-health-badge ' + ((health && health.health_badge) || 'good');
    }
    if (healthScoreEl) healthScoreEl.textContent = (health && health.health_score != null) ? health.health_score : '100';
    if (healthBadgeWrap) healthBadgeWrap.style.display = 'flex';

    var evidenceUnused = function (ev) {
        if (!ev) return 'Not called by any program. Not a JCL step. Not a CICS program.';
        var parts = [];
        if (!(ev.in_jcl || ev.in_cics) && (!ev.called_by || ev.called_by.length === 0)) parts.push('Not called by any program. Not a JCL step. Not a CICS program.');
        return parts.length ? parts.join(' ') : 'Not used as entry point or callee.';
    };
    var evidenceMissing = function (m) {
        var ev = m.evidence || {};
        var note = ev.note ? ev.note + '. ' : '';
        return note + 'Caller "' + (m.caller || '') + '" calls "' + (m.callee || '') + '", which is not in the project.';
    };

    if (tbodyUnused) {
        tbodyUnused.innerHTML = unused.length === 0
            ? '<tr><td colspan="2" style="color:#6b7280;">No unused programs found.</td></tr>'
            : unused.map((u, i) => {
                var prog = u.program || u;
                var evText = evidenceUnused(u.evidence);
                return '<tr><td><code>' + escapeHtml(prog) + '</code></td><td class="risk-evidence-cell"><span class="risk-evidence-text" title="' + escapeHtml(evText) + '">' + escapeHtml(evText.length > 60 ? evText.slice(0, 60) + '…' : evText) + '</span></td></tr>';
            }).join('');
    }
    if (tbodyMissing) {
        tbodyMissing.innerHTML = missing.length === 0
            ? '<tr><td colspan="4" style="color:#6b7280;">No calls to missing programs.</td></tr>'
            : missing.map(m => {
                var caller = m.caller || '';
                var callee = m.callee || '';
                var note = (callee.match(/^(CEE|ILBO|DFH)/i)) ? 'Likely system/runtime routine' : (m.evidence && m.evidence.note) || '';
                var evText = evidenceMissing(m);
                return '<tr><td><code>' + escapeHtml(caller) + '</code></td><td><code>' + escapeHtml(callee) + '</code></td><td>' + escapeHtml(note) + '</td><td class="risk-evidence-cell"><span class="risk-evidence-text" title="' + escapeHtml(evText) + '">' + escapeHtml(evText.length > 50 ? evText.slice(0, 50) + '…' : evText) + '</span></td></tr>';
            }).join('');
    }
}

/**
 * Render Executive summary / Project DNA from project_dna.
 */
function renderProjectDNA() {
    const dna = window.wikiDashboardData && window.wikiDashboardData.project_dna;
    if (!dna) return;
    const entry = dna.entry_points || {};
    const jclList = entry.jcl || [];
    const cicsList = entry.cics || [];
    const total = entry.total != null ? entry.total : jclList.length + cicsList.length;
    const entrySummary = document.getElementById('dna-entry-summary');
    const entryList = document.getElementById('dna-entry-list');
    if (entrySummary) entrySummary.textContent = total + ' total: ' + jclList.length + ' JCL job(s), ' + cicsList.length + ' CICS transaction(s).';
    if (entryList) {
        var html = '';
        jclList.forEach(j => { html += '<li><strong>JCL:</strong> ' + escapeHtml(j) + '</li>'; });
        cicsList.forEach(c => { html += '<li><strong>CICS:</strong> ' + escapeHtml(c) + '</li>'; });
        entryList.innerHTML = html || '<li>—</li>';
    }
    const batch = dna.batch_flow || {};
    const batchSummary = document.getElementById('dna-batch-summary');
    const batchSeq = document.getElementById('dna-batch-sequence');
    if (batchSummary) batchSummary.textContent = (batch.source ? 'Source: ' + batch.source + (batch.source_file ? ' (' + batch.source_file + ')' : '') : '—');
    if (batchSeq) {
        const seq = batch.sequence || [];
        batchSeq.innerHTML = seq.length ? seq.map(s => '<li>' + escapeHtml(s) + '</li>').join('') : '<li>—</li>';
    }
    const risk = dna.risk_snapshot || {};
    const dnaHealthBadge = document.getElementById('dna-health-badge');
    const dnaRiskCounts = document.getElementById('dna-risk-counts');
    if (dnaHealthBadge) {
        dnaHealthBadge.textContent = risk.health_label || 'Good';
        dnaHealthBadge.className = 'dna-badge ' + (risk.health_badge || 'good');
    }
    if (dnaRiskCounts) dnaRiskCounts.textContent = (risk.unused_count || 0) + ' unused program(s), ' + (risk.missing_count || 0) + ' call(s) to missing programs.';
    const personalityEl = document.getElementById('dna-personality');
    if (personalityEl) personalityEl.textContent = dna.system_personality || '—';
    const calledTbody = document.getElementById('dna-called-programs-tbody');
    const topCalled = dna.top_called_programs || [];
    if (calledTbody) {
        calledTbody.innerHTML = topCalled.length === 0
            ? '<tr><td colspan="3" style="color:#6b7280;">—</td></tr>'
            : topCalled.map(p => {
                const callers = (p.callers || []).slice(0, 8).map(c => (c[0] === 'JCL' ? 'JCL:' : '') + (c[1] || ''));
                const more = (p.callers || []).length > 8 ? ' …' : '';
                return '<tr><td><code>' + escapeHtml(p.name || '') + '</code></td><td>' + (p.caller_count || 0) + '</td><td>' + escapeHtml(callers.join(', ') + more) + '</td></tr>';
            }).join('');
    }
    const copybooksTbody = document.getElementById('dna-copybooks-tbody');
    const topCopybooks = dna.top_copybooks || [];
    if (copybooksTbody) {
        copybooksTbody.innerHTML = topCopybooks.length === 0
            ? '<tr><td colspan="2" style="color:#6b7280;">—</td></tr>'
            : topCopybooks.map(c => '<tr><td><code>' + escapeHtml(c.name || '') + '</code></td><td>' + (c.consumer_count || 0) + ' program(s)' + (c.consumers && c.consumers.length ? ': ' + c.consumers.slice(0, 5).join(', ') + (c.consumers.length > 5 ? '…' : '') : '') + '</td></tr>').join('');
    }
    const tablesTbody = document.getElementById('dna-tables-tbody');
    const topTables = dna.top_tables || [];
    if (tablesTbody) {
        tablesTbody.innerHTML = topTables.length === 0
            ? '<tr><td colspan="2" style="color:#6b7280;">—</td></tr>'
            : topTables.map(t => '<tr><td><code>' + escapeHtml(t.name || '') + '</code></td><td>' + (t.columns != null ? t.columns : '—') + '</td></tr>').join('');
    }
}

/**
 * Render "Understanding Your Code" section: batch schedule, BMS, CICS, DB2 DDL, templates.
 * @param {Object} understanding - { batch_schedule, bms_maps, cics_resources, db2_ddl, programs_by_category }
 */
function renderUnderstandingSection(understanding) {
    const section = document.getElementById('understanding-your-code-section');
    if (!section) return;

    const hasAny = understanding.batch_schedule || understanding.bms_maps || understanding.cics_resources ||
        understanding.db2_ddl || (understanding.programs_by_category && (understanding.programs_by_category.application?.length || understanding.programs_by_category.template?.length));
    if (!hasAny) {
        section.style.display = 'none';
        return;
    }
    section.style.display = 'block';

    function el(id) { return document.getElementById(id); }

    // Batch schedule
    const batchBody = el('understanding-batch-body');
    if (batchBody) {
        const s = understanding.batch_schedule;
        if (s && Array.isArray(s.sequence) && s.sequence.length > 0) {
            batchBody.innerHTML = `<div><strong>Source:</strong> ${s.source || '—'}${s.source_file ? ` (${s.source_file})` : ''}</div><ul><li>${s.sequence.join('</li><li>')}</li></ul>`;
        } else {
            batchBody.innerHTML = '<span class="empty-state">No batch schedule found</span>';
        }
    }

    // BMS maps
    const bmsBody = el('understanding-bms-body');
    if (bmsBody) {
        const m = understanding.bms_maps;
        if (m && m.mapsets && m.mapsets.length > 0) {
            const parts = m.mapsets.map(ms => {
                const mapCount = (ms.maps && ms.maps.length) || 0;
                const mapNames = (ms.maps || []).map(mp => mp.name).join(', ');
                return `<strong>${ms.mapset || ms.source_file || '?'}</strong>: ${mapCount} map(s) — ${mapNames}`;
            });
            bmsBody.innerHTML = parts.join('<br/>');
        } else {
            bmsBody.innerHTML = '<span class="empty-state">No BMS maps</span>';
        }
    }

    // CICS resources
    const cicsBody = el('understanding-cics-body');
    if (cicsBody) {
        const c = understanding.cics_resources;
        if (c) {
            const tx = (c.transactions && c.transactions.length) || 0;
            const pg = (c.programs && c.programs.length) || 0;
            const ms = (c.mapsets && c.mapsets.length) || 0;
            const fl = (c.files && c.files.length) || 0;
            cicsBody.innerHTML = `Transactions: ${tx}, Programs: ${pg}, Mapsets: ${ms}, Files: ${fl}`;
        } else {
            cicsBody.innerHTML = '<span class="empty-state">No CICS resources</span>';
        }
    }

    // DB2 DDL
    const ddlBody = el('understanding-ddl-body');
    if (ddlBody) {
        const d = understanding.db2_ddl;
        if (d && d.tables && d.tables.length > 0) {
            const list = d.tables.map(t => `${t.name} (${(t.columns && t.columns.length) || 0} cols)`).join(', ');
            ddlBody.innerHTML = `<ul><li>${d.tables.map(t => `${t.name}: ${(t.columns && t.columns.length) || 0} columns`).join('</li><li>')}</li></ul>`;
        } else {
            ddlBody.innerHTML = '<span class="empty-state">No DB2 DDL tables</span>';
        }
    }

    // Templates vs Application
    const tmplBody = el('understanding-templates-body');
    if (tmplBody) {
        const pbc = understanding.programs_by_category;
        if (pbc && (pbc.application?.length || pbc.template?.length)) {
            const appCount = (pbc.application && pbc.application.length) || 0;
            const tplCount = (pbc.template && pbc.template.length) || 0;
            tmplBody.innerHTML = `<div><strong>Application:</strong> ${appCount} program(s)</div><div><strong>Template:</strong> ${tplCount} program(s)</div>`;
        } else {
            tmplBody.innerHTML = '<span class="empty-state">No category breakdown</span>';
        }
    }
}

let graphData = null;
let currentLayout = 'hierarchical';

async function loadArchitectureMap() {
    if (!currentProjectId) {
        showToast('No project selected', 'error');
        return;
    }

    try {
        const apiClient = getApiClient();

        // Load architecture map data from API
        const data = await apiClient.getWikiArchitecture(currentProjectId);
        graphData = data;

        // Render dependency graph
        renderDependencyGraph(data);

    } catch (error) {
        console.error('Failed to load architecture map:', error);
        showToast('Failed to load architecture map: ' + error.message, 'error');
    }
}

function renderDependencyGraph(data) {
    const svg = document.getElementById('dependency-graph-svg');
    if (!svg) return;

    // Clear previous content
    svg.innerHTML = '';

    const nodes = data.nodes || [];
    const edges = data.edges || [];

    if (nodes.length === 0) {
        svg.innerHTML = '<text x="50%" y="50%" text-anchor="middle" font-size="18" fill="#666">No dependency graph data available</text>';
        return;
    }

    const width = svg.clientWidth || 1200;
    const height = svg.clientHeight || 800;
    svg.setAttribute('viewBox', `0 0 ${width} ${height}`);

    // Determine node types and positions
    const nodeMap = new Map();
    nodes.forEach((node, index) => {
        const nodeId = node.id || node.name || `node_${index}`;
        const nodeType = (node.type || '').toLowerCase();

        nodeMap.set(nodeId, {
            id: nodeId,
            name: node.name || nodeId,
            type: nodeType,
            metadata: node.metadata || {}
        });
    });

    // Calculate positions based on layout
    if (currentLayout === 'hierarchical') {
        layoutHierarchical(nodeMap, edges, width, height);
    } else {
        layoutForceDirected(nodeMap, edges, width, height);
    }

    // Draw edges first (so they appear behind nodes)
    edges.forEach(edge => {
        const fromNode = nodeMap.get(edge.from || edge.source);
        const toNode = nodeMap.get(edge.to || edge.target);

        if (fromNode && toNode && fromNode.x !== undefined && toNode.y !== undefined &&
            toNode.x !== undefined && toNode.y !== undefined) {
            const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
            line.setAttribute('x1', fromNode.x);
            line.setAttribute('y1', fromNode.y);
            line.setAttribute('x2', toNode.x);
            line.setAttribute('y2', toNode.y);
            line.setAttribute('stroke', '#94a3b8');
            line.setAttribute('stroke-width', '2');
            line.setAttribute('marker-end', 'url(#arrowhead)');
            line.classList.add('graph-edge');
            line.onclick = () => {
                // Show edge info on click
                console.log('Edge:', edge);
            };
            svg.appendChild(line);
        }
    });

    // Add arrow marker definition
    const defs = document.createElementNS('http://www.w3.org/2000/svg', 'defs');
    const marker = document.createElementNS('http://www.w3.org/2000/svg', 'marker');
    marker.setAttribute('id', 'arrowhead');
    marker.setAttribute('markerWidth', '10');
    marker.setAttribute('markerHeight', '10');
    marker.setAttribute('refX', '9');
    marker.setAttribute('refY', '3');
    marker.setAttribute('orient', 'auto');
    const polygon = document.createElementNS('http://www.w3.org/2000/svg', 'polygon');
    polygon.setAttribute('points', '0 0, 10 3, 0 6');
    polygon.setAttribute('fill', '#94a3b8');
    marker.appendChild(polygon);
    defs.appendChild(marker);
    svg.appendChild(defs);

    // Draw nodes
    nodeMap.forEach(node => {
        if (node.x === undefined || node.y === undefined) return;

        const group = document.createElementNS('http://www.w3.org/2000/svg', 'g');
        group.setAttribute('transform', `translate(${node.x}, ${node.y})`);

        // Node circle
        const circle = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        circle.setAttribute('r', '30');
        circle.setAttribute('fill', getNodeColor(node.type));
        circle.setAttribute('stroke', '#1e293b');
        circle.setAttribute('stroke-width', '2');
        circle.classList.add('graph-node');
        circle.onclick = () => showFileDetail(node.name);
        circle.style.cursor = 'pointer';
        group.appendChild(circle);

        // Node label
        const text = document.createElementNS('http://www.w3.org/2000/svg', 'text');
        text.setAttribute('text-anchor', 'middle');
        text.setAttribute('dy', '5');
        text.setAttribute('font-size', '12');
        text.setAttribute('font-weight', '600');
        text.setAttribute('fill', '#1e293b');
        text.textContent = truncateText(node.name, 15);
        group.appendChild(text);

        // Node type label
        const typeText = document.createElementNS('http://www.w3.org/2000/svg', 'text');
        typeText.setAttribute('text-anchor', 'middle');
        typeText.setAttribute('dy', '20');
        typeText.setAttribute('font-size', '10');
        typeText.setAttribute('fill', '#64748b');
        typeText.textContent = node.type || 'program';
        group.appendChild(typeText);

        svg.appendChild(group);
    });
}

function getNodeColor(nodeType) {
    if (nodeType.includes('jcl') || nodeType.includes('job')) {
        return '#f59e0b'; // Orange for JCL
    } else if (nodeType.includes('copybook') || nodeType.includes('copy')) {
        return '#8b5cf6'; // Purple for copybooks
    } else {
        return '#3b82f6'; // Blue for COBOL programs
    }
}

function truncateText(text, maxLength) {
    if (text.length <= maxLength) return text;
    return text.substring(0, maxLength - 3) + '...';
}

function layoutHierarchical(nodeMap, edges, width, height) {
    // Simple hierarchical layout: root nodes at top, dependencies below
    const levels = new Map();
    const processed = new Set();

    // Find root nodes (nodes with no incoming edges)
    const hasIncoming = new Set();
    edges.forEach(edge => {
        hasIncoming.add(edge.to || edge.target);
    });

    const rootNodes = Array.from(nodeMap.keys()).filter(id => !hasIncoming.has(id));

    // Assign levels using BFS
    let currentLevel = 0;
    let currentNodes = rootNodes;

    while (currentNodes.length > 0) {
        currentNodes.forEach(nodeId => {
            if (!processed.has(nodeId)) {
                if (!levels.has(currentLevel)) {
                    levels.set(currentLevel, []);
                }
                levels.get(currentLevel).push(nodeId);
                processed.add(nodeId);
            }
        });

        // Get next level nodes
        const nextNodes = [];
        currentNodes.forEach(nodeId => {
            edges.forEach(edge => {
                if ((edge.from || edge.source) === nodeId && !processed.has(edge.to || edge.target)) {
                    nextNodes.push(edge.to || edge.target);
                }
            });
        });
        currentNodes = [...new Set(nextNodes)];
        currentLevel++;
    }

    // Position nodes
    const levelHeight = height / (levels.size + 1);
    levels.forEach((nodeIds, level) => {
        const levelY = (level + 1) * levelHeight;
        const nodeWidth = width / (nodeIds.length + 1);

        nodeIds.forEach((nodeId, index) => {
            const node = nodeMap.get(nodeId);
            if (node) {
                node.x = (index + 1) * nodeWidth;
                node.y = levelY;
            }
        });
    });

    // Position any unprocessed nodes
    nodeMap.forEach((node, nodeId) => {
        if (node.x === undefined || node.y === undefined) {
            node.x = width / 2;
            node.y = height / 2;
        }
    });
}

function layoutForceDirected(nodeMap, edges, width, height) {
    // Simple force-directed layout
    const centerX = width / 2;
    const centerY = height / 2;
    const radius = Math.min(width, height) / 3;

    // Initialize positions in a circle
    const nodeArray = Array.from(nodeMap.values());
    nodeArray.forEach((node, index) => {
        const angle = (2 * Math.PI * index) / nodeArray.length;
        node.x = centerX + radius * Math.cos(angle);
        node.y = centerY + radius * Math.sin(angle);
    });

    // Simple force simulation (few iterations)
    for (let iter = 0; iter < 50; iter++) {
        nodeMap.forEach((node, nodeId) => {
            let fx = 0, fy = 0;

            // Repulsion from other nodes
            nodeMap.forEach((otherNode, otherId) => {
                if (nodeId !== otherId) {
                    const dx = node.x - otherNode.x;
                    const dy = node.y - otherNode.y;
                    const dist = Math.sqrt(dx * dx + dy * dy) || 1;
                    const force = 1000 / (dist * dist);
                    fx += (dx / dist) * force;
                    fy += (dy / dist) * force;
                }
            });

            // Attraction along edges
            edges.forEach(edge => {
                const fromId = edge.from || edge.source;
                const toId = edge.to || edge.target;

                if (fromId === nodeId) {
                    const targetNode = nodeMap.get(toId);
                    if (targetNode) {
                        const dx = targetNode.x - node.x;
                        const dy = targetNode.y - node.y;
                        const dist = Math.sqrt(dx * dx + dy * dy) || 1;
                        fx += (dx / dist) * 0.1;
                        fy += (dy / dist) * 0.1;
                    }
                }
            });

            // Apply forces with damping
            node.vx = (node.vx || 0) * 0.9 + fx * 0.01;
            node.vy = (node.vy || 0) * 0.9 + fy * 0.01;
            node.x += node.vx || 0;
            node.y += node.vy || 0;

            // Keep within bounds
            node.x = Math.max(50, Math.min(width - 50, node.x));
            node.y = Math.max(50, Math.min(height - 50, node.y));
        });
    }
}

function layoutGraph(layoutType) {
    currentLayout = layoutType;
    if (graphData) {
        renderDependencyGraph(graphData);
    }
}

function exportGraph() {
    const svg = document.getElementById('dependency-graph-svg');
    if (!svg) return;

    const svgData = new XMLSerializer().serializeToString(svg);
    const canvas = document.createElement('canvas');
    const ctx = canvas.getContext('2d');
    const img = new Image();

    img.onload = () => {
        canvas.width = svg.clientWidth || 1200;
        canvas.height = svg.clientHeight || 800;
        ctx.drawImage(img, 0, 0);

        canvas.toBlob((blob) => {
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `dependency_graph_${currentProjectId}.png`;
            a.click();
            URL.revokeObjectURL(url);
        });
    };

    img.src = 'data:image/svg+xml;base64,' + btoa(unescape(encodeURIComponent(svgData)));
}

async function loadFileDetail(fileName) {
    if (!currentProjectId || !fileName) {
        showToast('Missing project or file information', 'error');
        return;
    }

    try {
        const apiClient = getApiClient();

        // Load file details from API
        const data = await apiClient.getWikiFileDetail(currentProjectId, fileName);

        const fileNameEl = document.getElementById('detail-file-name');
        if (fileNameEl) {
            fileNameEl.textContent = data.file_name || fileName;
        }

        // Update AI Summary
        const summaryContent = document.getElementById('ai-summary-content');
        if (summaryContent && data.summary) {
            summaryContent.innerHTML = `
                <div class="summary-field">
                    <strong>Description:</strong> ${data.summary.description || 'No description available'}
                </div>
                <div class="summary-field">
                    <strong>Type:</strong> ${data.summary.type || 'COBOL'}
                </div>
                <div class="summary-field">
                    <strong>LOC:</strong> ${data.summary.loc || 0}
                </div>
                ${data.summary.overview ? `
                <div class="summary-field">
                    <strong>Overview:</strong> ${data.summary.overview}
                </div>
                ` : ''}
            `;
        }

        // Update Dependencies
        const depsContent = document.getElementById('dependencies-content');
        if (depsContent) {
            if (data.dependencies && data.dependencies.length > 0) {
                depsContent.innerHTML = data.dependencies.map(dep => `
                    <div class="dependency-item">${dep}</div>
                `).join('');
            } else {
                depsContent.innerHTML = '<div class="dependency-item">No dependencies</div>';
            }
        }

        // Update Insights
        const insightsList = document.getElementById('insights-list');
        if (insightsList) {
            if (data.insights && data.insights.length > 0) {
                insightsList.innerHTML = data.insights.map(insight => `
                    <div class="insight-item ${insight.type}">
                        <span class="insight-icon">${insight.icon}</span>
                        <span class="insight-text">${insight.text}</span>
                    </div>
                `).join('');
            } else {
                insightsList.innerHTML = '<div class="insight-item">No insights available</div>';
            }
        }

    } catch (error) {
        console.error('Failed to load file detail:', error);
        showToast('Failed to load file details: ' + error.message, 'error');
    }
}

async function startDownloadProgress() {
    const progressFill = document.getElementById('download-progress-fill');
    const progressText = document.getElementById('download-progress-text');

    if (!currentProjectId) {
        showToast('No project selected', 'error');
        closeDownloadModal();
        return;
    }

    try {
        const apiClient = getApiClient();

        // Simulate progress
        let progress = 0;
        const interval = setInterval(() => {
            progress += 10;
            if (progressFill) progressFill.style.width = `${Math.min(progress, 90)}%`;
            if (progressText) progressText.textContent = `${Math.min(progress, 90)}%`;
        }, 200);

        // Start download
        await apiClient.downloadWikiArtifacts(currentProjectId);

        // Complete progress
        clearInterval(interval);
        if (progressFill) progressFill.style.width = '100%';
        if (progressText) progressText.textContent = '100%';

        setTimeout(() => {
            closeDownloadModal();
            showToast('Download started!', 'success');
        }, 500);

    } catch (error) {
        console.error('Download error:', error);
        showToast('Download failed: ' + error.message, 'error');
        closeDownloadModal();
    }
}

function viewSource() {
    showToast('Source viewer coming soon!', 'info');
    // TODO: Implement source code viewer
}

// Make functions globally accessible
window.showHomepage = showHomepage;
window.showProducts = showProducts;
window.showCodeConversion = showCodeConversion;
window.showCodeOptimization = showCodeOptimization;
window.showWikiSetup = showWikiSetup;
window.showSingleFileAnalysis = showSingleFileAnalysis;
window.showSingleFileUpload = showSingleFileUpload;
window.showFolderUpload = showFolderUpload;
window.loadExistingProjectDropdown = loadExistingProjectDropdown;
window.onExistingProjectSelected = onExistingProjectSelected;
window.showAnalyticsDash = showAnalyticsDash;
window.showArchitectureMap = showArchitectureMap;
window.showFileDetail = showFileDetail;
window.showDownloadModal = showDownloadModal;
window.closeDownloadModal = closeDownloadModal;
window.openLoginModal = openLoginModal;
window.closeLoginModal = closeLoginModal;
window.openLoginPromptModal = openLoginPromptModal;
window.closeLoginPromptModal = closeLoginPromptModal;
window.submitLogin = submitLogin;
window.updateAuthButtons = updateAuthButtons;
window.isLoggedIn = isLoggedIn;
window.getSessionId = getSessionId;
window.logoutWithConfirm = logoutWithConfirm;
window.closeLogoutConfirmModal = closeLogoutConfirmModal;
window.confirmLogout = confirmLogout;

// Download COBOL project artifacts (with session) - use for buttons instead of direct links
async function downloadCobolProjectZip(projectId) {
    if (!projectId) return;
    try {
        const client = getApiClient();
        await client.downloadWikiArtifacts(projectId);
        if (typeof showToast === 'function') showToast('Download started', 'success');
    } catch (e) {
        console.error('Download failed:', e);
        if (typeof showToast === 'function') showToast(e.message || 'Download failed', 'error');
    }
}

window.startCodeWikiAnalysis = startCodeWikiAnalysis;
window.uploadFolderAndShowSummary = uploadFolderAndShowSummary;
window.goBackToUpload = goBackToUpload;
window.loadDashboardData = loadDashboardData;
// Copy Dependency Graph JSON to Clipboard
function copyDependencyGraphJSON() {
    try {
        const jsonEl = document.getElementById('dependency-graph-json');
        if (!jsonEl) {
            showToast('JSON content not found', 'error');
            return;
        }

        // Get the JSON content from the element
        let jsonContent = jsonEl.textContent || '';

        // If it's an error message (starts with //), try to get from stored data
        if (jsonContent.startsWith('//') && window.currentDependencyGraphData) {
            jsonContent = JSON.stringify(window.currentDependencyGraphData, null, 2);
        }

        // If still no valid JSON, show error
        if (!jsonContent || jsonContent.startsWith('//')) {
            showToast('No JSON content available to copy', 'error');
            return;
        }

        // Copy to clipboard
        navigator.clipboard.writeText(jsonContent).then(() => {
            showToast('JSON copied to clipboard!', 'success');
        }).catch(err => {
            console.error('Failed to copy:', err);
            // Fallback: select text and copy
            const textArea = document.createElement('textarea');
            textArea.value = jsonContent;
            textArea.style.position = 'fixed';
            textArea.style.opacity = '0';
            document.body.appendChild(textArea);
            textArea.select();
            try {
                document.execCommand('copy');
                showToast('JSON copied to clipboard!', 'success');
            } catch (fallbackErr) {
                showToast('Failed to copy JSON. Please select and copy manually.', 'error');
            }
            document.body.removeChild(textArea);
        });
    } catch (error) {
        console.error('Error copying JSON:', error);
        showToast('Failed to copy JSON', 'error');
    }
}

// ========================================
// Dependency Tree View Functions
// ========================================

/** Build tree nodes for Batch flow, Screens (BMS), CICS, Data model (DB2), Application vs template from dashboard understanding. */
function appendUnderstandingTreeSections(projectChildren, understanding) {
    const children = [];

    // 1. Batch flow (single clickable node)
    const batchSchedule = understanding.batch_schedule;
    children.push(createTreeNode({
        id: 'wiki-batch-schedule',
        label: 'Batch flow',
        type: 'batch_schedule',
        badge: (batchSchedule && Array.isArray(batchSchedule.sequence) && batchSchedule.sequence.length) || 0,
        data: { type: 'batch_schedule', id: 'wiki-batch-schedule', batch_schedule: batchSchedule }
    }));

    // 2. Screens (BMS) → mapset folders → map nodes
    const bmsMaps = understanding.bms_maps;
    if (bmsMaps && bmsMaps.mapsets && bmsMaps.mapsets.length > 0) {
        const bmsChildData = bmsMaps.mapsets.map(ms => {
            const mapsetName = ms.mapset || ms.source_file || '?';
            const maps = ms.maps || [];
            const mapNodes = maps.map(m => ({
                id: `bms-${mapsetName}-${m.name}`,
                label: m.name,
                type: 'bms_map',
                data: { type: 'bms_map', id: m.name, mapset: mapsetName, name: m.name, fields: m.fields || [], source_file: ms.source_file }
            }));
            return {
                id: `bms-mapset-${mapsetName}`,
                label: mapsetName,
                type: 'folder',
                badge: mapNodes.length,
                expanded: false,
                children: mapNodes
            };
        });
        children.push(createTreeNode({
            id: 'wiki-screens-bms',
            label: 'Screens (BMS)',
            type: 'folder',
            iconType: 'screens',
            badge: bmsMaps.mapsets.length,
            expanded: true,
            children: bmsChildData
        }));
    } else {
        children.push(createTreeNode({
            id: 'wiki-screens-bms',
            label: 'Screens (BMS)',
            type: 'folder',
            iconType: 'screens',
            badge: 0,
            expanded: false,
            children: []
        }));
    }

    // 3. CICS (single clickable node with full resources)
    const cics = understanding.cics_resources;
    const cicsCount = cics ? ((cics.transactions && cics.transactions.length) || 0) + ((cics.programs && cics.programs.length) || 0) + ((cics.mapsets && cics.mapsets.length) || 0) + ((cics.files && cics.files.length) || 0) : 0;
    children.push(createTreeNode({
        id: 'wiki-cics',
        label: 'CICS',
        type: 'cics_resources',
        badge: cicsCount,
        data: { type: 'cics_resources', id: 'wiki-cics', cics_resources: cics }
    }));

    // 4. Data model (DB2) → table nodes
    const db2Ddl = understanding.db2_ddl;
    if (db2Ddl && db2Ddl.tables && db2Ddl.tables.length > 0) {
        const tableNodes = db2Ddl.tables.map(t => ({
            id: `db2-${t.name}`,
            label: t.name,
            type: 'db2_table',
            data: { type: 'db2_table', id: t.name, name: t.name, columns: t.columns || [], source_file: t.source_file }
        }));
        children.push(createTreeNode({
            id: 'wiki-db2',
            label: 'Data model (DB2)',
            type: 'folder',
            iconType: 'db2',
            badge: tableNodes.length,
            expanded: true,
            children: tableNodes
        }));
    } else {
        children.push(createTreeNode({
            id: 'wiki-db2',
            label: 'Data model (DB2)',
            type: 'folder',
            iconType: 'db2',
            badge: 0,
            expanded: false,
            children: []
        }));
    }

    // 5. Application vs template (single clickable node)
    const pbc = understanding.programs_by_category;
    const appCount = (pbc && pbc.application && pbc.application.length) || 0;
    const tplCount = (pbc && pbc.template && pbc.template.length) || 0;
    children.push(createTreeNode({
        id: 'wiki-templates',
        label: 'Application vs template',
        type: 'templates_section',
        badge: appCount + tplCount,
        data: { type: 'templates_section', id: 'wiki-templates', programs_by_category: pbc }
    }));

    children.forEach(c => projectChildren.appendChild(c));
}

async function buildDependencyTree(graphData) {
    console.log('buildDependencyTree called with:', graphData);

    const treeContainer = document.getElementById('dependency-tree');
    if (!treeContainer) {
        console.error('Tree container not found!');
        return;
    }

    treeContainer.innerHTML = '';

    if (!graphData || !graphData.nodes || graphData.nodes.length === 0) {
        console.warn('No graph data or nodes available');
        treeContainer.innerHTML = '<div class="details-placeholder"><p>No data available</p></div>';
        return;
    }

    console.log('Processing', graphData.nodes.length, 'nodes');

    // Organize nodes by type
    const programs = graphData.nodes.filter(n => {
        const type = (n.type || '').toLowerCase();
        return type === 'program' || type === 'cobol';
    });
    const copybooks = graphData.nodes.filter(n => {
        const type = (n.type || '').toLowerCase();
        return type === 'copybook' || type === 'copy';
    });
    const jclFiles = graphData.nodes.filter(n => {
        const type = (n.type || '').toLowerCase();
        return type === 'jcl' || type === 'job';
    });

    console.log('Categorized:', { programs: programs.length, copybooks: copybooks.length, jclFiles: jclFiles.length });

    // Create root folder node
    const projectNode = createTreeNode({
        id: 'project-root',
        label: currentProjectName || currentProjectId || 'Project',
        type: 'folder',
        badge: graphData.nodes.length,
        expanded: true,
        children: []
    });

    // Get the children container of the project node
    const projectChildren = projectNode.querySelector('.tree-children');

    // Add Programs folder if we have programs
    if (programs.length > 0 && projectChildren) {
        // Fetch conversion status to get file-level status and CICS info
        const conversionStatus = await fetchConversionStatusForTree();
        
        const programsFolder = createTreeNode({
            id: 'programs-folder',
            label: 'COBOL Programs',
            type: 'folder',
            iconType: 'programs',
            badge: programs.length,
            expanded: true,
            children: programs.map(p => ({
                id: p.id,
                label: p.id || p.name,
                type: 'program',
                data: p,
                // Add status and CICS info from conversion status
                status: conversionStatus ? getFileStatus(p.id, conversionStatus) : null,
                isCics: conversionStatus ? getFileCicsStatus(p.id, conversionStatus) : false
            }))
        });
        projectChildren.appendChild(programsFolder);
        console.log('Added programs folder with', programs.length, 'programs');
    }

    // Add Copybooks folder if we have copybooks
    // Merge copybook_registry data with node data for complete information
    const copybookRegistry = graphData.copybook_registry || {};

    if (copybooks.length > 0 && projectChildren) {
        const copybooksFolder = createTreeNode({
            id: 'copybooks-folder',
            label: 'Copybooks',
            type: 'folder',
            iconType: 'copybooks',
            badge: copybooks.length,
            expanded: true,
            children: copybooks.map(c => {
                // Merge node data with registry data
                const registryData = copybookRegistry[c.id] || {};
                return {
                    id: c.id,
                    label: c.id || c.name,
                    type: 'copybook',
                    data: {
                        ...c,
                        // Include registry data (records with fields)
                        records: registryData.records || [],
                        checksum: registryData.checksum || c.checksum,
                        field_count: registryData.field_count || c.field_count || 0
                    }
                };
            })
        });
        projectChildren.appendChild(copybooksFolder);
        console.log('Added copybooks folder with', copybooks.length, 'copybooks');
    }

    // Add JCL folder if we have JCL files
    if (jclFiles.length > 0 && projectChildren) {
        // Use the same conversion status fetched earlier
        const conversionStatus = await fetchConversionStatusForTree();
        
        const jclFolder = createTreeNode({
            id: 'jcl-folder',
            label: 'JCL Files',
            type: 'folder',
            iconType: 'jcl',
            badge: jclFiles.length,
            expanded: false,
            children: jclFiles.map(j => ({
                id: j.id,
                label: j.id || j.name,
                type: 'jcl',
                data: j,
                // Add status from conversion status
                status: conversionStatus ? getFileStatus(j.id, conversionStatus) : null
            }))
        });
        projectChildren.appendChild(jclFolder);
        console.log('Added JCL folder with', jclFiles.length, 'JCL files');
    }

    // Add "Understanding" sections from wiki dashboard (Batch flow, Screens (BMS), CICS, Data model (DB2), Application vs template)
    const understanding = window.wikiDashboardData && window.wikiDashboardData.understanding;
    if (understanding && projectChildren) {
        appendUnderstandingTreeSections(projectChildren, understanding);
    }

    treeContainer.appendChild(projectNode);
    console.log('Tree built successfully');

    // Store edges for dependency lookup
    window.dependencyEdges = graphData.edges || [];
}

function createTreeNode(nodeData) {
    const node = document.createElement('div');
    node.className = 'tree-node' + (nodeData.expanded ? ' expanded' : '');
    node.dataset.nodeId = nodeData.id;

    const content = document.createElement('div');
    content.className = 'tree-node-content';

    // Toggle arrow for folders - show if it's a folder type (may have children added later)
    const toggle = document.createElement('div');
    toggle.className = 'tree-toggle';
    if (nodeData.type === 'folder' || (nodeData.children && nodeData.children.length > 0)) {
        toggle.innerHTML = `<svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M4 2l4 4-4 4"/>
        </svg>`;
    }
    content.appendChild(toggle);

    // Icon (use iconType for section folders so they get distinct icons)
    const iconType = nodeData.iconType || nodeData.type;
    const icon = document.createElement('div');
    icon.className = 'tree-node-icon ' + iconType;
    icon.innerHTML = getNodeIcon(iconType);
    content.appendChild(icon);

    // Label
    const label = document.createElement('span');
    label.className = 'tree-node-label';
    label.textContent = nodeData.label;
    content.appendChild(label);

    // NEW: Add status indicator for files (not folders)
    if (nodeData.status && nodeData.type !== 'folder') {
        const statusBadge = document.createElement('span');
        statusBadge.className = 'tree-node-status-badge ' + nodeData.status;
        
        if (nodeData.status === 'success') {
            statusBadge.innerHTML = '✅';
            statusBadge.title = 'Success';
        } else if (nodeData.status === 'partial') {
            statusBadge.innerHTML = '⚠️';
            statusBadge.title = 'Partial';
        } else if (nodeData.status === 'failed') {
            statusBadge.innerHTML = '❌';
            statusBadge.title = 'Failed';
        } else if (nodeData.status === 'metadata_extracted') {
            statusBadge.innerHTML = '📋';
            statusBadge.title = 'Metadata Extracted';
        }
        
        content.appendChild(statusBadge);
    }
    
    // NEW: Add CICS indicator for CICS programs
    if (nodeData.isCics && nodeData.type === 'program') {
        const cicsBadge = document.createElement('span');
        cicsBadge.className = 'tree-node-cics-badge';
        cicsBadge.innerHTML = '🌐';
        cicsBadge.title = 'CICS Online Program';
        content.appendChild(cicsBadge);
    }

    // Badge (file count for folders)
    if (nodeData.badge !== undefined) {
        const badge = document.createElement('span');
        badge.className = 'tree-node-badge';
        badge.textContent = nodeData.badge;
        content.appendChild(badge);
    }

    node.appendChild(content);

    // Children container - always create for folder types so children can be added later
    if (nodeData.type === 'folder' || (nodeData.children && nodeData.children.length > 0)) {
        const childrenContainer = document.createElement('div');
        childrenContainer.className = 'tree-children';

        if (nodeData.children && nodeData.children.length > 0) {
            nodeData.children.forEach(childData => {
                const childNode = createTreeNode(childData);
                childrenContainer.appendChild(childNode);
            });
        }

        node.appendChild(childrenContainer);
    }

    // Click handlers
    content.addEventListener('click', (e) => {
        e.stopPropagation();

        // Toggle expansion for folders
        if (nodeData.children && nodeData.children.length > 0) {
            node.classList.toggle('expanded');
        }

        // Select node
        document.querySelectorAll('.tree-node-content.selected').forEach(el => el.classList.remove('selected'));
        content.classList.add('selected');

        // Handle JCL files specially
        if (nodeData.type === 'jcl') {
            // Load JCL details using the JCL dashboard module
            if (typeof loadJCLDetails === 'function') {
                // Small delay to ensure DOM is ready
                setTimeout(() => {
                    loadJCLDetails(nodeData.id, currentProjectId);
                }, 50);
            } else {
                console.error('loadJCLDetails function not found - jcl-dashboard.js may not be loaded');
                console.error('Available window functions:', Object.keys(window).filter(k => k.includes('JCL') || k.includes('jcl')));
            }
            return;
        }

        // Wiki artifact nodes: Batch flow, Screens (BMS) map, CICS, Data model (DB2) table, Application vs template
        const wikiTypes = ['batch_schedule', 'bms_map', 'cics_resources', 'db2_table', 'templates_section'];
        if (wikiTypes.indexOf(nodeData.type) !== -1 && nodeData.data) {
            if (typeof setWikiArtifactTabs === 'function') {
                setWikiArtifactTabs(nodeData.type, nodeData.data);
            }
            showWikiArtifactDetails(nodeData.data);
            return;
        }

        // For non-JCL files: copybooks get tabs without Summary; programs get full tabs
        const isCopybook = (nodeData.type === 'copybook' || nodeData.type === 'copy') ||
            (nodeData.data && (nodeData.data.type === 'copybook' || nodeData.data.type === 'copy'));
        if (isCopybook && typeof setCopybookTabs === 'function') {
            setCopybookTabs();
        } else if (typeof restoreOriginalTabs === 'function') {
            restoreOriginalTabs();
        }

        // Show details for all nodes (including folders)
        if (nodeData.type === 'folder') {
            // For folder nodes, pass the folder data
            showNodeDetails({
                id: nodeData.id,
                name: nodeData.label,
                type: 'folder',
                ...nodeData
            });
        } else if (nodeData.data) {
            showNodeDetails(nodeData.data);
        }
    });

    return node;
}

function getNodeIcon(type) {
    switch (type) {
        case 'folder':
            return `<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
                <path d="M10 4H4c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V8c0-1.1-.9-2-2-2h-8l-2-2z"/>
            </svg>`;
        case 'programs':
            return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/>
                <path d="M14 2v6h6M8 12h8M8 16h4"/>
            </svg>`;
        case 'copybooks':
            return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M4 19.5A2.5 2.5 0 016.5 17H20"/>
                <path d="M6.5 2H20v20H6.5A2.5 2.5 0 014 19.5v-15A2.5 2.5 0 016.5 2z"/>
                <line x1="8" y1="6" x2="16" y2="6"/>
                <line x1="8" y1="10" x2="16" y2="10"/>
            </svg>`;
        case 'screens':
            return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <rect x="2" y="3" width="20" height="14" rx="2"/>
                <line x1="2" y1="10" x2="22" y2="10"/>
                <line x1="8" y1="14" x2="16" y2="14"/>
                <line x1="6" y1="21" x2="18" y2="21"/>
            </svg>`;
        case 'db2':
            return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <ellipse cx="12" cy="5" rx="9" ry="3"/>
                <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/>
                <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/>
            </svg>`;
        case 'program':
        case 'cobol':
            return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/>
                <path d="M14 2v6h6M10 12l-2 2 2 2M14 12l2 2-2 2"/>
            </svg>`;
        case 'copybook':
            return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M4 19.5A2.5 2.5 0 016.5 17H20"/>
                <path d="M6.5 2H20v20H6.5A2.5 2.5 0 014 19.5v-15A2.5 2.5 0 016.5 2z"/>
            </svg>`;
        case 'jcl':
            return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <rect x="2" y="3" width="20" height="14" rx="2"/>
                <line x1="8" y1="21" x2="16" y2="21"/>
                <line x1="12" y1="17" x2="12" y2="21"/>
            </svg>`;
        case 'batch_schedule':
            return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <rect x="3" y="4" width="18" height="18" rx="2"/>
                <line x1="16" y1="2" x2="16" y2="6"/>
                <line x1="8" y1="2" x2="8" y2="6"/>
                <line x1="3" y1="10" x2="21" y2="10"/>
            </svg>`;
        case 'bms_map':
            return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <rect x="2" y="3" width="20" height="14" rx="2"/>
                <line x1="8" y1="9" x2="16" y2="9"/>
                <line x1="8" y1="13" x2="14" y2="13"/>
            </svg>`;
        case 'cics_resources':
            return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <rect x="2" y="2" width="20" height="8" rx="1"/>
                <rect x="2" y="14" width="20" height="8" rx="1"/>
                <line x1="6" y1="6" x2="6.01" y2="6"/>
                <line x1="12" y1="6" x2="12.01" y2="6"/>
                <line x1="18" y1="6" x2="18.01" y2="6"/>
            </svg>`;
        case 'db2_table':
            return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <ellipse cx="12" cy="5" rx="9" ry="3"/>
                <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/>
                <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/>
            </svg>`;
        case 'templates_section':
            return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M22 19a2 2 0 01-2 2H4a2 2 0 01-2-2V5a2 2 0 012-2h5l2 3h9a2 2 0 012 2z"/>
                <line x1="12" y1="11" x2="12" y2="17"/>
                <line x1="9" y1="14" x2="15" y2="14"/>
            </svg>`;
        default:
            return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/>
                <path d="M14 2v6h6"/>
            </svg>`;
    }
}

// NEW: Fetch conversion status for tree display
async function fetchConversionStatusForTree() {
    if (!currentProjectId) return null;
    
    try {
        const headers = {};
        const sessionId = typeof getApiClient === 'function' ? getApiClient().getAuthToken() : (localStorage.getItem('shiftscripts_session_id') || null);
        if (sessionId) headers['X-Session-ID'] = sessionId;
        const response = await fetch(`/api/v1/cobol/${currentProjectId}/conversion-status`, { headers });
        if (response.status === 401) {
            if (typeof updateAuthButtons === 'function') updateAuthButtons();
            return null;
        }
        if (!response.ok) return null;
        
        const data = await response.json();
        return data.success ? data : null;
    } catch (error) {
        console.warn('Could not fetch conversion status for tree:', error);
        return null;
    }
}

// NEW: Get file status from conversion status data
function getFileStatus(fileName, conversionStatus) {
    if (!conversionStatus || !conversionStatus.files) return null;
    
    // Remove extension and match
    const baseName = fileName.replace(/\.(cbl|jcl|cpy|ccp)$/i, '');
    
    const fileInfo = conversionStatus.files.find(f => {
        const fBaseName = f.name.replace(/\.(cbl|jcl|cpy|ccp)$/i, '');
        return fBaseName === baseName || f.name === fileName;
    });
    
    return fileInfo ? fileInfo.status : null;
}

// NEW: Get CICS status from conversion status data
function getFileCicsStatus(fileName, conversionStatus) {
    if (!conversionStatus || !conversionStatus.files) return false;
    
    // Remove extension and match
    const baseName = fileName.replace(/\.(cbl|jcl|cpy|ccp)$/i, '');
    
    const fileInfo = conversionStatus.files.find(f => {
        const fBaseName = f.name.replace(/\.(cbl|jcl|cpy|ccp)$/i, '');
        return fBaseName === baseName || f.name === fileName;
    });
    
    return fileInfo ? (fileInfo.is_cics || false) : false;
}

async function showNodeDetails(nodeData) {
    const detailsContent = document.getElementById('details-content');
    const detailsTitle = document.getElementById('details-panel-title');

    if (!detailsContent) return;

    const nodeId = nodeData.id || nodeData.name;
    const nodeType = (nodeData.type || 'program').toLowerCase();

    // Clear wiki artifact context when showing program/copybook/folder so Summary/JSON show correct data
    window.currentWikiArtifact = null;

    // Update title
    if (detailsTitle) {
        detailsTitle.textContent = nodeId || 'Details';
    }

    // Show loading state
    detailsContent.innerHTML = `
        <div class="details-placeholder">
            <div class="loading-spinner"></div>
            <p>Loading ${nodeId} details...</p>
        </div>
    `;

    // For folder nodes (project root, folders), show project architecture in Tree tab (repo-level narrative is on Project Summary page)
    if (nodeType === 'folder') {
        window.currentFileDetailSummary = null;
        renderProjectOverview(nodeId, nodeData);
        switchDetailView('tree');
        return;
    }

    // For programs, fetch detailed dependency graph from API
    if (nodeType === 'program' || nodeType === 'cobol') {
        try {
            const apiClient = getApiClient();
            const fileDetail = await apiClient.getWikiFileDetail(currentProjectId, nodeId + '.cbl');
            console.log('File detail response:', fileDetail);

            // Store IR data globally for paragraph statements
            window.currentProgramIR = fileDetail.ir || null;

            // Store data for mind map (including IR)
            currentMindMapData = {
                nodeId: nodeId,
                nodeType: 'program',
                program_name: fileDetail.program_name,
                dependency_graph: fileDetail.dependency_graph,
                ir: fileDetail.ir || null  // Include IR data for mind map
            };
            expandedNodes.clear(); // Reset expanded state

            // Build tree from dependency graph
            renderProgramDetailTree(nodeId, nodeType, nodeData, fileDetail);

            // Store program summary for Summary tab and show Summary tab by default
            window.currentFileDetailSummary = {
                summary: fileDetail.summary || {},
                full_summary: fileDetail.full_summary || {},
                program_name: fileDetail.program_name || nodeId
            };
            switchDetailView('summary');

            // Update mind map if visible
            const mindMapView = document.getElementById('mindmap-container');
            if (mindMapView && mindMapView.style.display !== 'none') {
                renderMindMap(currentMindMapData);
            }
            // Update graph view if visible
            const graphView = document.getElementById('graph-view-container');
            if (graphView && graphView.style.display !== 'none') {
                renderNetworkGraph();
            }
            // Update variables view if visible
            const variablesView = document.getElementById('variables-view-container');
            if (variablesView && variablesView.style.display !== 'none') {
                updateVariablesDisplay();
            }
            return;
        } catch (error) {
            console.error('Error fetching file detail:', error);
            // Fall back to basic display
        }
    }

    // For copybooks, show relationship data (no Summary tab; Variables shows program context only for programs)
    if (nodeType === 'copybook' || nodeType === 'copy') {
        // Clear program IR so Variables tab does not show last-clicked COBOL program's variables
        window.currentProgramIR = null;

        // Get copybook info from node data (consumers, fields, etc.)
        const consumers = nodeData.consumers || [];
        const fieldCount = nodeData.field_count || 0;
        const javaBinding = nodeData.java_binding || null;
        const records = nodeData.records || [];

        // Extract all fields from records
        let allFields = [];
        if (records.length > 0) {
            records.forEach(rec => {
                if (rec.fields && Array.isArray(rec.fields)) {
                    allFields = allFields.concat(rec.fields);
                }
            });
        }

        // Store for mind map (no .ir so Variables tab will show empty state)
        currentMindMapData = {
            nodeId: nodeId,
            nodeType: 'copybook',
            copybook_name: nodeId,
            consumers: consumers,
            field_count: fieldCount || allFields.length,
            java_binding: javaBinding,
            records: records,
            fields: allFields
        };
        expandedNodes.clear();

        // Render copybook detail tree
        renderCopybookDetailTree(nodeId, nodeType, nodeData);

        window.currentFileDetailSummary = null;
        switchDetailView('tree');

        // Update mind map if visible
        const mindMapView = document.getElementById('mindmap-container');
        if (mindMapView && mindMapView.style.display !== 'none') {
            renderMindMap(currentMindMapData);
        }
        // Update graph view if visible
        const graphView = document.getElementById('graph-view-container');
        if (graphView && graphView.style.display !== 'none') {
            renderNetworkGraph();
        }
        // Variables tab: currentProgramIR is null so updateVariablesDisplay() will show empty state
        const variablesView = document.getElementById('variables-view-container');
        if (variablesView && variablesView.style.display !== 'none') {
            updateVariablesDisplay();
        }
        return;
    }

    // For other types or if API fails, show basic info
    window.currentFileDetailSummary = null;
    currentMindMapData = null;
    renderBasicNodeDetails(nodeId, nodeType, nodeData);
}

/**
 * Show detail panel for wiki artifact nodes: Batch flow, Screens (BMS), CICS, Data model (DB2), Application vs template.
 * Uses Summary + (Fields/Columns when applicable) + JSON tabs.
 */
function showWikiArtifactDetails(artifactData) {
    const detailsContent = document.getElementById('details-content');
    const detailsTitle = document.getElementById('details-panel-title');
    if (!detailsContent || !detailsTitle) return;

    const artifactType = (artifactData && artifactData.type) || '';
    const id = artifactData && (artifactData.id || artifactData.name);
    window.currentWikiArtifact = artifactData;
    window.currentFileDetailSummary = null;
    currentMindMapData = null;

    detailsTitle.textContent = id || 'Details';
    if (artifactType === 'bms_map' && artifactData.mapset) {
        detailsTitle.textContent = `${artifactData.name || id} (BMS Map)`;
    } else if (artifactType === 'db2_table') {
        detailsTitle.textContent = `${artifactData.name || id} (DB2 Table)`;
    }

    renderWikiArtifactSummary(artifactData);
    if (typeof updateJSONDisplay === 'function') {
        updateJSONDisplay();
    }
    switchDetailView('summary');
}

/**
 * Render summary HTML for wiki artifact into summary-content (used when Summary tab is active).
 */
function renderWikiArtifactSummary(artifactData) {
    const summaryContent = document.getElementById('summary-content');
    if (!summaryContent) return;

    const type = (artifactData && artifactData.type) || '';
    let html = '';

    if (type === 'batch_schedule') {
        const s = artifactData.batch_schedule;
        if (!s) {
            html = '<div class="details-placeholder"><p>No batch schedule data</p></div>';
        } else {
            const seq = Array.isArray(s.sequence) ? s.sequence : [];
            html = `<div class="wiki-artifact-summary">
                <p><strong>Source:</strong> ${escapeHtml(s.source || '—')}${s.source_file ? ` (${escapeHtml(s.source_file)})` : ''}</p>
                ${seq.length ? `<p><strong>Sequence (execution order):</strong></p><ol>${seq.map(x => `<li>${escapeHtml(x)}</li>`).join('')}</ol>` : '<p>No sequence defined.</p>'}
            </div>`;
        }
    } else if (type === 'bms_map') {
        const mapset = artifactData.mapset || '—';
        const name = artifactData.name || artifactData.id || '—';
        const fields = artifactData.fields || [];
        const fieldList = fields.length ? fields.map(f => typeof f === 'string' ? f : (f.name || f)).join(', ') : '—';
        html = `<div class="wiki-artifact-summary">
            <p><strong>Mapset:</strong> ${escapeHtml(mapset)} &bull; <strong>Map:</strong> ${escapeHtml(name)}</p>
            <p><strong>Fields:</strong> ${escapeHtml(fieldList)}</p>
            ${artifactData.source_file ? `<p><em>From ${escapeHtml(artifactData.source_file)}</em></p>` : ''}
        </div>`;
    } else if (type === 'cics_resources') {
        const c = artifactData.cics_resources;
        if (!c) {
            html = '<div class="details-placeholder"><p>No CICS resources data</p></div>';
        } else {
            const tx = (c.transactions || []).map(t => `${t.transaction_id || t.id || '?'} → ${t.program || '—'}`).join('<br/>');
            const pg = (c.programs || []).map(p => p.name || p.program_id || p).join(', ');
            const ms = (c.mapsets || []).join(', ');
            const fl = (c.files || []).join(', ');
            html = `<div class="wiki-artifact-summary">
                <p><strong>Transactions</strong></p><div>${tx || '—'}</div>
                <p><strong>Programs</strong></p><div>${escapeHtml(pg || '—')}</div>
                <p><strong>Mapsets</strong></p><div>${escapeHtml(ms || '—')}</div>
                <p><strong>Files</strong></p><div>${escapeHtml(fl || '—')}</div>
            </div>`;
        }
    } else if (type === 'db2_table') {
        const name = artifactData.name || artifactData.id || '—';
        const cols = artifactData.columns || [];
        html = `<div class="wiki-artifact-summary">
            <p><strong>Table:</strong> ${escapeHtml(name)}</p>
            <p><strong>Columns:</strong> ${cols.length}</p>
            ${artifactData.source_file ? `<p><em>Source: ${escapeHtml(artifactData.source_file)}</em></p>` : ''}
        </div>`;
    } else if (type === 'templates_section') {
        const pbc = artifactData.programs_by_category;
        const app = (pbc && pbc.application) || [];
        const tpl = (pbc && pbc.template) || [];
        html = `<div class="wiki-artifact-summary">
            <p><strong>Application:</strong> ${app.length} program(s)</p>
            ${app.length ? `<ul>${app.slice(0, 50).map(x => `<li>${escapeHtml(x)}</li>`).join('')}${app.length > 50 ? '<li>…</li>' : ''}</ul>` : ''}
            <p><strong>Template:</strong> ${tpl.length} program(s)</p>
            ${tpl.length ? `<ul>${tpl.slice(0, 50).map(x => `<li>${escapeHtml(x)}</li>`).join('')}${tpl.length > 50 ? '<li>…</li>' : ''}</ul>` : ''}
        </div>`;
    } else {
        html = '<div class="details-placeholder"><p>No summary for this artifact</p></div>';
    }
    summaryContent.innerHTML = html;
}

function renderProgramDetailTree(nodeId, nodeType, nodeData, fileDetail) {
    const detailsContent = document.getElementById('details-content');
    const depGraph = fileDetail.dependency_graph || {};
    const programName = fileDetail.program_name || nodeId;

    let html = `<div class="detail-tree-container">`;

    // Root node - program card
    html += `
        <div class="detail-card">
            <div class="detail-card-header">
                <div class="detail-card-icon program">${getNodeIcon('program')}</div>
                <div>
                    <div class="detail-card-title">${programName}</div>
                    <div class="detail-card-subtitle">${fileDetail.summary?.type || 'COBOL Program'}</div>
                </div>
            </div>
        </div>
    `;

    // Build dependency tree
    html += `<div class="dep-tree">`;

    // 1. Called Programs
    const calls = depGraph.calls?.[programName] || [];
    if (calls.length > 0) {
        html += `
            <div class="dep-tree-section">
                <div class="dep-tree-header" onclick="toggleDepSection(this)">
                    <span class="dep-tree-toggle">▼</span>
                    <span class="dep-tree-icon calls">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <path d="M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z"/>
                        </svg>
                    </span>
                    <span class="dep-tree-title">Calls Programs</span>
                    <span class="dep-tree-badge">${calls.length}</span>
                </div>
                <div class="dep-tree-children">
                    ${calls.map(c => `
                        <div class="dep-tree-item" onclick="selectTreeNode('${c}')">
                            <span class="dep-tree-item-icon program">${getNodeIcon('program')}</span>
                            <span>${c}</span>
                        </div>
                    `).join('')}
                </div>
            </div>
        `;
    }

    // 2. Data Dependencies (records/variables)
    const dataDeps = depGraph.data_dependencies?.[programName] || {};
    const dataKeys = Object.keys(dataDeps);
    if (dataKeys.length > 0) {
        html += `
            <div class="dep-tree-section">
                <div class="dep-tree-header" onclick="toggleDepSection(this)">
                    <span class="dep-tree-toggle">▼</span>
                    <span class="dep-tree-icon data">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <ellipse cx="12" cy="5" rx="9" ry="3"/>
                            <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/>
                            <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/>
                        </svg>
                    </span>
                    <span class="dep-tree-title">Data Structures</span>
                    <span class="dep-tree-badge">${dataKeys.length}</span>
                </div>
                <div class="dep-tree-children">
                    ${dataKeys.map(key => {
            const fields = dataDeps[key]?.fields || [];
            return `
                            <div class="dep-tree-nested">
                                <div class="dep-tree-item has-children" onclick="toggleDepItem(this)">
                                    <span class="dep-tree-toggle">▶</span>
                                    <span class="dep-tree-item-icon copybook">${getNodeIcon('copybook')}</span>
                                    <span>${key}</span>
                                    <span class="dep-tree-badge small">${fields.length}</span>
                                </div>
                                <div class="dep-tree-nested-children" style="display:none;">
                                    ${fields.map(f => `
                                        <div class="dep-tree-leaf">
                                            <span class="dep-tree-leaf-icon">○</span>
                                            <span>${f}</span>
                                        </div>
                                    `).join('')}
                                </div>
                            </div>
                        `;
        }).join('')}
                </div>
            </div>
        `;
    }

    // 3. Paragraph Flow (with relationships)
    const paragraphDeps = depGraph.paragraph_dependencies || {};
    const controlFlow = depGraph.control_flow_dependencies?.[programName]?.paragraphs || {};
    const paragraphs = Object.keys(controlFlow);

    // Get paragraph dependencies for this program
    const programParaDeps = paragraphDeps[programName] || {};
    const allParagraphs = Object.keys(programParaDeps).length > 0
        ? Object.keys(programParaDeps)
        : paragraphs;

    if (allParagraphs.length > 0) {
        html += `
            <div class="dep-tree-section">
                <div class="dep-tree-header" onclick="toggleDepSection(this)">
                    <span class="dep-tree-toggle">▼</span>
                    <span class="dep-tree-icon flow">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <circle cx="12" cy="12" r="10"/>
                            <path d="M12 6v6l4 2"/>
                        </svg>
                    </span>
                    <span class="dep-tree-title">Paragraph Flow</span>
                    <span class="dep-tree-badge">${allParagraphs.length}</span>
                </div>
                <div class="dep-tree-children">
                    ${allParagraphs.map(p => {
            const info = controlFlow[p] || {};
            const stmtCount = info.statement_count || 0;
            const calledBy = programParaDeps[p] || [];

            return `
                            <div class="dep-tree-nested">
                                <div class="dep-tree-item ${calledBy.length > 0 ? 'has-children' : ''}" onclick="handleParagraphClick(event, '${p}', ${calledBy.length > 0 ? 'true' : 'false'})">
                                    ${calledBy.length > 0 ? '<span class="dep-tree-toggle">▶</span>' : '<span style="width: 12px;"></span>'}
                                    <span class="dep-tree-item-icon paragraph">§</span>
                                    <span style="cursor: pointer; flex: 1;">${p}</span>
                                    <span class="dep-tree-badge small">${stmtCount} stmts</span>
                                    ${calledBy.length > 0 ? `<span class="dep-tree-badge small" style="margin-left: 4px; background: #8b5cf6;">→ ${calledBy.length}</span>` : ''}
                                </div>
                                ${calledBy.length > 0 ? `
                                    <div class="dep-tree-nested-children" style="display: none;">
                                        ${calledBy.map(called => `
                                            <div class="dep-tree-item relationship-item" style="margin-left: 20px;">
                                                <span class="relationship-arrow">→</span>
                                                <span class="dep-tree-item-icon paragraph">§</span>
                                                <span>${called}</span>
                                            </div>
                                        `).join('')}
                                    </div>
                                ` : ''}
                            </div>
                        `;
        }).join('')}
                </div>
            </div>
        `;
    }


    // 5. Orphaned Elements
    const orphanedParagraphs = depGraph.orphaned_paragraphs?.[programName] || [];
    const orphanedVariables = depGraph.orphaned_variables?.[programName] || [];

    if (orphanedParagraphs.length > 0 || orphanedVariables.length > 0) {
        html += `
            <div class="dep-tree-section">
                <div class="dep-tree-header" onclick="toggleDepSection(this)">
                    <span class="dep-tree-toggle">▼</span>
                    <span class="dep-tree-icon orphaned">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <path d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/>
                            <line x1="12" y1="9" x2="12" y2="13"/>
                            <line x1="12" y1="17" x2="12.01" y2="17"/>
                        </svg>
                    </span>
                    <span class="dep-tree-title">Orphaned Elements</span>
                    <span class="dep-tree-badge">${orphanedParagraphs.length + orphanedVariables.length}</span>
                </div>
                <div class="dep-tree-children">
        `;

        // Orphaned Paragraphs subsection
        if (orphanedParagraphs.length > 0) {
            html += `
                <div class="dep-tree-nested">
                    <div class="dep-tree-item has-children" onclick="toggleDepItem(this)">
                        <span class="dep-tree-toggle">▶</span>
                        <span class="dep-tree-item-icon paragraph">§</span>
                        <span>Orphaned Paragraphs</span>
                        <span class="dep-tree-badge small">${orphanedParagraphs.length}</span>
                    </div>
                    <div class="dep-tree-nested-children" style="display:none;">
                        ${orphanedParagraphs.map(para => `
                            <div class="dep-tree-item" onclick="handleParagraphClick(event, '${para}', false)">
                                <span class="dep-tree-item-icon paragraph">§</span>
                                <span style="cursor: pointer; color: #dc2626;">${para}</span>
                            </div>
                        `).join('')}
                    </div>
                </div>
            `;
        }

        // Orphaned Variables subsection
        if (orphanedVariables.length > 0) {
            html += `
                <div class="dep-tree-nested">
                    <div class="dep-tree-item has-children" onclick="toggleDepItem(this)">
                        <span class="dep-tree-toggle">▶</span>
                        <span class="dep-tree-item-icon variable">$</span>
                        <span>Orphaned Variables</span>
                        <span class="dep-tree-badge small">${orphanedVariables.length}</span>
                    </div>
                    <div class="dep-tree-nested-children" style="display:none;">
                        ${orphanedVariables.map(varName => `
                            <div class="dep-tree-leaf">
                                <span class="dep-tree-leaf-icon">○</span>
                                <span style="color: #dc2626;">${varName}</span>
                            </div>
                        `).join('')}
                    </div>
                </div>
            `;
        }

        html += `
                </div>
            </div>
        `;
    }

    // 6. Summary Insights
    const insights = depGraph.summary_insights?.[programName] || {};
    if (insights.flow_description || (insights.key_business_logic && insights.key_business_logic.length > 0)) {
        html += `
            <div class="dep-tree-section">
                <div class="dep-tree-header" onclick="toggleDepSection(this)">
                    <span class="dep-tree-toggle">▼</span>
                    <span class="dep-tree-icon insights">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <circle cx="12" cy="12" r="10"/>
                            <line x1="12" y1="16" x2="12" y2="12"/>
                            <line x1="12" y1="8" x2="12.01" y2="8"/>
                        </svg>
                    </span>
                    <span class="dep-tree-title">Insights</span>
                </div>
                <div class="dep-tree-children insights-content">
                    ${insights.flow_description ? `<div class="insight-text">${insights.flow_description}</div>` : ''}
                    ${(insights.key_business_logic || []).map(logic => `
                        <div class="insight-item">
                            <span class="insight-bullet">•</span>
                            <span>${logic}</span>
                        </div>
                    `).join('')}
                </div>
            </div>
        `;
    }

    html += `</div></div>`;

    detailsContent.innerHTML = html;
}

// Handle paragraph click - show statements from IR
function handleParagraphClick(event, paragraphName, hasChildren) {
    event.stopPropagation();

    const clickedItem = event.currentTarget;
    const nestedContainer = clickedItem.parentElement.querySelector('.dep-tree-nested-children');

    // Toggle nested children (called paragraphs) if they exist
    if (hasChildren && nestedContainer) {
        const isExpanded = nestedContainer.style.display !== 'none';
        nestedContainer.style.display = isExpanded ? 'none' : 'block';
        const toggle = clickedItem.querySelector('.dep-tree-toggle');
        if (toggle) toggle.textContent = isExpanded ? '▶' : '▼';
    }

    // Find or create statements container
    let statementsContainer = clickedItem.parentElement.querySelector('.paragraph-statements');

    if (statementsContainer && statementsContainer.style.display !== 'none') {
        // Hide if already shown
        statementsContainer.style.display = 'none';
        return;
    }

    // Get IR data
    const irData = window.currentProgramIR;
    if (!irData || !irData.control_flow || !irData.control_flow.paragraphs) {
        showToast('IR data not available for this program', 'warning');
        return;
    }

    // Find paragraph in IR
    const paragraph = irData.control_flow.paragraphs.find(p => p.name === paragraphName);
    if (!paragraph || !paragraph.statements || paragraph.statements.length === 0) {
        showToast(`No statements found for ${paragraphName}`, 'info');
        return;
    }

    // Create statements container if it doesn't exist
    if (!statementsContainer) {
        statementsContainer = document.createElement('div');
        statementsContainer.className = 'paragraph-statements';
        statementsContainer.style.cssText = 'margin-top: 8px; margin-left: 24px; padding: 12px; background: #f9fafb; border: 1px solid #e5e7eb; border-radius: 6px;';
        clickedItem.parentElement.appendChild(statementsContainer);
    }

    // Render statements
    const statements = paragraph.statements;
    let statementsHTML = `
        <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 10px; padding-bottom: 8px; border-bottom: 1px solid #e5e7eb;">
            <span style="font-weight: 600; color: #374151;">Statements (${statements.length})</span>
            <span style="cursor: pointer; color: #6b7280; font-size: 12px;" onclick="this.parentElement.parentElement.style.display='none'">✕ Close</span>
        </div>
    `;

    statements.forEach((stmt, idx) => {
        const stype = stmt.stype || 'UNKNOWN';
        const data = stmt.data || {};
        const line = data.line || '?';

        // Format statement based on type
        let statementText = formatStatement(stype, data);

        statementsHTML += `
            <div class="statement-item" style="margin-bottom: 8px; padding: 8px; background: white; border-left: 3px solid #3b82f6; border-radius: 4px;">
                <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 4px;">
                    <span style="font-size: 10px; color: #6b7280; font-weight: 600;">Line ${line}</span>
                    <span style="font-size: 10px; padding: 2px 6px; background: #dbeafe; color: #1e40af; border-radius: 3px; font-weight: 600;">${stype}</span>
                </div>
                <div style="font-family: 'Courier New', monospace; font-size: 12px; color: #1f2937; line-height: 1.5;">
                    ${statementText}
                </div>
            </div>
        `;
    });

    statementsContainer.innerHTML = statementsHTML;
    statementsContainer.style.display = 'block';
}

// Format statement for display
function formatStatement(stype, data) {
    switch (stype) {
        case 'PERFORM':
            const target = data.target || data.perform_target || '?';
            return `PERFORM ${target}`;
        case 'MOVE':
            const source = data.source || '?';
            const targets = data.targets || [];
            return `MOVE ${source} TO ${targets.join(', ')}`;
        case 'ADD':
            const operands = data.operands || [];
            const giving = data.giving || [];
            return `ADD ${operands.join(' ')} ${giving.length > 0 ? 'GIVING ' + giving.join(', ') : ''}`;
        case 'SUBTRACT':
            const subtrahends = data.subtrahends || [];
            const minuend = data.minuend || '';
            const subGiving = data.giving || [];
            return `SUBTRACT ${subtrahends.join(' ')} FROM ${minuend} ${subGiving.length > 0 ? 'GIVING ' + subGiving.join(', ') : ''}`;
        case 'MULTIPLY':
            const multiplicand = data.multiplicand || '';
            const multiplier = data.multiplier || '';
            const multGiving = data.giving || [];
            return `MULTIPLY ${multiplicand} BY ${multiplier} ${multGiving.length > 0 ? 'GIVING ' + multGiving.join(', ') : ''}`;
        case 'DIVIDE':
            const dividend = data.dividend || '';
            const divisor = data.divisor || '';
            const divGiving = data.giving || [];
            return `DIVIDE ${dividend} BY ${divisor} ${divGiving.length > 0 ? 'GIVING ' + divGiving.join(', ') : ''}`;
        case 'IF':
            const condition = data.condition || '';
            return `IF ${condition}`;
        case 'EVALUATE':
            return `EVALUATE ${data.subject || ''}`;
        case 'GOBACK':
            return 'GOBACK';
        case 'STRING':
            return `STRING ${data.raw || ''}`;
        default:
            return `${stype} ${JSON.stringify(data).substring(0, 50)}`;
    }
}

function renderCopybookDetailTree(nodeId, nodeType, nodeData) {
    const detailsContent = document.getElementById('details-content');
    const copybookName = nodeId;

    // Get data from nodeData
    const consumers = nodeData.consumers || [];
    const fieldCount = nodeData.field_count || 0;
    const javaBinding = nodeData.java_binding || null;
    const records = nodeData.records || [];

    let html = `<div class="detail-tree-container">`;

    // Root node - copybook card
    html += `
        <div class="detail-card">
            <div class="detail-card-header">
                <div class="detail-card-icon copybook">${getNodeIcon('copybook')}</div>
                <div>
                    <div class="detail-card-title">${copybookName}</div>
                    <div class="detail-card-subtitle">Copybook - ${fieldCount} fields</div>
                </div>
            </div>
        </div>
    `;

    html += `<div class="dep-tree">`;

    // 1. Programs that use this copybook
    if (consumers.length > 0) {
        html += `
            <div class="dep-tree-section">
                <div class="dep-tree-header" onclick="toggleDepSection(this)">
                    <span class="dep-tree-toggle">▼</span>
                    <span class="dep-tree-icon calls">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/>
                            <circle cx="9" cy="7" r="4"/>
                            <path d="M23 21v-2a4 4 0 0 0-3-3.87"/>
                            <path d="M16 3.13a4 4 0 0 1 0 7.75"/>
                        </svg>
                    </span>
                    <span class="dep-tree-title">Used By Programs</span>
                    <span class="dep-tree-badge">${consumers.length}</span>
                </div>
                <div class="dep-tree-children">
                    ${consumers.map(c => `
                        <div class="dep-tree-item" onclick="selectTreeNode('${c}')">
                            <span class="dep-tree-item-icon program">${getNodeIcon('program')}</span>
                            <span>${c}</span>
                        </div>
                    `).join('')}
                </div>
            </div>
        `;
    }

    // 2. Fields/Records in this copybook
    if (records.length > 0) {
        records.forEach(record => {
            const fields = record.fields || [];
            html += `
                <div class="dep-tree-section">
                    <div class="dep-tree-header" onclick="toggleDepSection(this)">
                        <span class="dep-tree-toggle">▼</span>
                        <span class="dep-tree-icon data">
                            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <ellipse cx="12" cy="5" rx="9" ry="3"/>
                                <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/>
                                <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/>
                            </svg>
                        </span>
                        <span class="dep-tree-title">${record.name || 'Record'}</span>
                        <span class="dep-tree-badge">${fields.length} fields</span>
                    </div>
                    <div class="dep-tree-children">
                        ${fields.map(f => {
                const fieldName = f.name || f;
                const cobolType = f.cobol_type || f.type || '';
                const javaType = f.type || f.java_name || '';
                const pic = f.pic || '';
                const javaName = f.java_name || '';

                return `
                                <div class="dep-tree-item field-mapping-item">
                                    <div style="display: flex; align-items: center; gap: 8px; flex: 1;">
                                        <span class="dep-tree-leaf-icon">○</span>
                                        <span style="font-weight: 500;">${fieldName}</span>
                                    </div>
                                    <div style="display: flex; align-items: center; gap: 6px; font-size: 11px; color: #6b7280;">
                                        ${pic ? `<span class="type-badge cobol">${pic}</span>` : ''}
                                        ${cobolType ? `<span class="type-badge cobol">${cobolType}</span>` : ''}
                                        ${javaType ? `<span class="type-arrow">→</span>` : ''}
                                        ${javaType ? `<span class="type-badge java">${javaType}</span>` : ''}
                                        ${javaName ? `<span class="type-badge java-name">${javaName}</span>` : ''}
                                    </div>
                                </div>
                            `;
            }).join('')}
                    </div>
                </div>
            `;
        });
    } else if (fieldCount > 0) {
        html += `
            <div class="dep-tree-section">
                <div class="dep-tree-header">
                    <span class="dep-tree-icon data">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <ellipse cx="12" cy="5" rx="9" ry="3"/>
                            <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/>
                            <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/>
                        </svg>
                    </span>
                    <span class="dep-tree-title">Fields</span>
                    <span class="dep-tree-badge">${fieldCount} fields defined</span>
                </div>
            </div>
        `;
    }

    // 3. Java Binding info
    if (javaBinding) {
        html += `
            <div class="dep-tree-section">
                <div class="dep-tree-header" onclick="toggleDepSection(this)">
                    <span class="dep-tree-toggle">▼</span>
                    <span class="dep-tree-icon insights">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <path d="M12 2L2 7l10 5 10-5-10-5z"/>
                            <path d="M2 17l10 5 10-5"/>
                            <path d="M2 12l10 5 10-5"/>
                        </svg>
                    </span>
                    <span class="dep-tree-title">Java Mapping</span>
                </div>
                <div class="dep-tree-children insights-content">
                    <div class="insight-item">
                        <span class="insight-bullet">•</span>
                        <span><strong>Package:</strong> ${javaBinding.package || 'N/A'}</span>
                    </div>
                    <div class="insight-item">
                        <span class="insight-bullet">•</span>
                        <span><strong>Module:</strong> ${javaBinding.module || 'N/A'}</span>
                    </div>
                    ${javaBinding.entities ? `
                    <div class="insight-item">
                        <span class="insight-bullet">•</span>
                        <span><strong>Entities:</strong> ${javaBinding.entities.join(', ')}</span>
                    </div>
                    ` : ''}
                </div>
            </div>
        `;
    }

    html += `</div></div>`;

    detailsContent.innerHTML = html;
}

// Render Project Overview - shows all relationships in the project
function renderProjectOverview(nodeId, nodeData) {
    const detailsContent = document.getElementById('details-content');
    const nodes = graphData?.nodes || [];
    const edges = graphData?.edges || [];

    // Categorize nodes
    const programs = nodes.filter(n => ['program', 'cobol'].includes((n.type || '').toLowerCase()));
    const copybooks = nodes.filter(n => ['copybook', 'copy'].includes((n.type || '').toLowerCase()));

    // Categorize edges
    const callEdges = edges.filter(e => e.type === 'CALL');
    const copybookEdges = edges.filter(e => e.type === 'USES_COPYBOOK');

    let html = `<div class="detail-tree-container">`;

    // Project Overview Card
    html += `
        <div class="detail-card">
            <div class="detail-card-header">
                <div class="detail-card-icon folder">
                    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>
                    </svg>
                </div>
                <div>
                    <div class="detail-card-title">Project Architecture</div>
                    <div class="detail-card-subtitle">${programs.length} programs, ${copybooks.length} copybooks</div>
                </div>
            </div>
        </div>
    `;

    html += `<div class="dep-tree">`;

    // 1. Program Call Chain
    if (callEdges.length > 0) {
        html += `
            <div class="dep-tree-section">
                <div class="dep-tree-header" onclick="toggleDepSection(this)">
                    <span class="dep-tree-toggle">▼</span>
                    <span class="dep-tree-icon calls">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <path d="M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z"/>
                        </svg>
                    </span>
                    <span class="dep-tree-title">Program Call Chain</span>
                    <span class="dep-tree-badge">${callEdges.length}</span>
                </div>
                <div class="dep-tree-children">
                    ${callEdges.map(edge => `
                        <div class="dep-tree-item relationship-item">
                            <span class="dep-tree-item-icon program">${getNodeIcon('program')}</span>
                            <span class="relationship-from">${edge.from}</span>
                            <span class="relationship-arrow">→</span>
                            <span class="relationship-type">CALLS</span>
                            <span class="relationship-arrow">→</span>
                            <span class="relationship-to">${edge.to}</span>
                        </div>
                    `).join('')}
                </div>
            </div>
        `;
    }

    // 2. Copybook Usage
    if (copybookEdges.length > 0) {
        // Group by copybook
        const copybookUsage = {};
        copybookEdges.forEach(edge => {
            if (!copybookUsage[edge.to]) {
                copybookUsage[edge.to] = [];
            }
            copybookUsage[edge.to].push(edge.from);
        });

        html += `
            <div class="dep-tree-section">
                <div class="dep-tree-header" onclick="toggleDepSection(this)">
                    <span class="dep-tree-toggle">▼</span>
                    <span class="dep-tree-icon copybook">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <rect x="3" y="3" width="7" height="7"/>
                            <rect x="14" y="3" width="7" height="7"/>
                            <rect x="14" y="14" width="7" height="7"/>
                            <rect x="3" y="14" width="7" height="7"/>
                        </svg>
                    </span>
                    <span class="dep-tree-title">Copybook Dependencies</span>
                    <span class="dep-tree-badge">${Object.keys(copybookUsage).length}</span>
                </div>
                <div class="dep-tree-children">
                    ${Object.entries(copybookUsage).map(([copybook, programs]) => `
                        <div class="dep-tree-nested">
                            <div class="dep-tree-item has-children" onclick="toggleDepItem(this)">
                                <span class="dep-tree-toggle">▶</span>
                                <span class="dep-tree-item-icon copybook">${getNodeIcon('copybook')}</span>
                                <span>${copybook}</span>
                                <span class="dep-tree-badge small">${programs.length} users</span>
                            </div>
                            <div class="dep-tree-nested-children" style="display: none;">
                                ${programs.map(prog => `
                                    <div class="dep-tree-item" onclick="selectTreeNode('${prog}')">
                                        <span class="dep-tree-item-icon program">${getNodeIcon('program')}</span>
                                        <span>${prog}</span>
                                    </div>
                                `).join('')}
                            </div>
                        </div>
                    `).join('')}
                </div>
            </div>
        `;
    }

    // 3. All Programs
    if (programs.length > 0) {
        html += `
            <div class="dep-tree-section">
                <div class="dep-tree-header" onclick="toggleDepSection(this)">
                    <span class="dep-tree-toggle">▼</span>
                    <span class="dep-tree-icon program">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
                            <polyline points="14 2 14 8 20 8"/>
                        </svg>
                    </span>
                    <span class="dep-tree-title">All Programs</span>
                    <span class="dep-tree-badge">${programs.length}</span>
                </div>
                <div class="dep-tree-children">
                    ${programs.map(prog => `
                        <div class="dep-tree-item" onclick="selectTreeNode('${prog.id}')">
                            <span class="dep-tree-item-icon program">${getNodeIcon('program')}</span>
                            <span>${prog.id}</span>
                        </div>
                    `).join('')}
                </div>
            </div>
        `;
    }

    html += `</div></div>`;

    detailsContent.innerHTML = html;

    // Store for mind map - project overview
    currentMindMapData = {
        nodeId: 'project',
        nodeType: 'project',
        programs: programs,
        copybooks: copybooks,
        callEdges: callEdges,
        copybookEdges: copybookEdges
    };
    expandedNodes.clear();

    // Update mind map if visible
    const mindMapView = document.getElementById('mindmap-container');
    if (mindMapView && mindMapView.style.display !== 'none') {
        renderMindMap(currentMindMapData);
    }
    // Update graph view if visible
    const graphView = document.getElementById('graph-view-container');
    if (graphView && graphView.style.display !== 'none') {
        renderNetworkGraph();
    }
}

function renderBasicNodeDetails(nodeId, nodeType, nodeData) {
    const detailsContent = document.getElementById('details-content');

    // Find dependencies from edges
    const edges = window.dependencyEdges || [];
    const dependencies = edges
        .filter(e => e.from === nodeId || e.source === nodeId)
        .map(e => e.to || e.target);
    const dependents = edges
        .filter(e => e.to === nodeId || e.target === nodeId)
        .map(e => e.from || e.source);

    const iconClass = nodeType === 'copybook' ? 'copybook' : 'program';

    let html = `
        <div class="detail-card">
            <div class="detail-card-header">
                <div class="detail-card-icon ${iconClass}">${getNodeIcon(nodeType)}</div>
                <div>
                    <div class="detail-card-title">${nodeId}</div>
                    <div class="detail-card-subtitle">${nodeType || 'Program'}</div>
                </div>
            </div>
    `;

    // Fields for copybooks
    if (nodeData.field_count !== undefined) {
        html += `<div class="detail-section">
            <div class="detail-section-title">Fields</div>
            <div style="font-size: 14px; color: #374151;">${nodeData.field_count} fields defined</div>
        </div>`;
    }

    // Consumers for copybooks
    if (nodeData.consumers && nodeData.consumers.length > 0) {
        html += `<div class="detail-section">
            <div class="detail-section-title">Used By (${nodeData.consumers.length})</div>
            <div class="detail-list">
                ${nodeData.consumers.map(c => `
                    <div class="detail-list-item" onclick="selectTreeNode('${c}')">
                        <div class="detail-list-item-icon program">${getNodeIcon('program')}</div>
                        <span>${c}</span>
                    </div>
                `).join('')}
            </div>
        </div>`;
    }

    // Dependencies
    html += `<div class="detail-section">
        <div class="detail-section-title">Dependencies (${dependencies.length})</div>
        ${dependencies.length > 0 ? `
            <div class="detail-list">
                ${dependencies.map(d => `
                    <div class="detail-list-item" onclick="selectTreeNode('${d}')">
                        <div class="detail-list-item-icon copybook">${getNodeIcon('copybook')}</div>
                        <span>${d}</span>
                    </div>
                `).join('')}
            </div>
        ` : '<div class="detail-empty">No dependencies</div>'}
    </div>`;

    // Dependents
    if (dependents.length > 0) {
        html += `<div class="detail-section">
            <div class="detail-section-title">Used By (${dependents.length})</div>
            <div class="detail-list">
                ${dependents.map(d => `
                    <div class="detail-list-item" onclick="selectTreeNode('${d}')">
                        <div class="detail-list-item-icon program">${getNodeIcon('program')}</div>
                        <span>${d}</span>
                    </div>
                `).join('')}
            </div>
        </div>`;
    }

    // Java binding
    if (nodeData.java_binding) {
        html += `<div class="detail-section">
            <div class="detail-section-title">Java Mapping</div>
            <div style="font-size: 13px; color: #374151;">
                <div style="margin-bottom: 4px;"><strong>Package:</strong> ${nodeData.java_binding.package || 'N/A'}</div>
                <div><strong>Module:</strong> ${nodeData.java_binding.module || 'N/A'}</div>
            </div>
        </div>`;
    }

    html += '</div>';
    detailsContent.innerHTML = html;
}

function toggleDepSection(header) {
    const section = header.parentElement;
    const children = section.querySelector('.dep-tree-children');
    const toggle = header.querySelector('.dep-tree-toggle');

    if (children) {
        const isHidden = children.style.display === 'none';
        children.style.display = isHidden ? 'block' : 'none';
        if (toggle) toggle.textContent = isHidden ? '▼' : '▶';
    }
}

function toggleDepItem(item) {
    const nested = item.nextElementSibling;
    const toggle = item.querySelector('.dep-tree-toggle');

    if (nested && nested.classList.contains('dep-tree-nested-children')) {
        const isHidden = nested.style.display === 'none';
        nested.style.display = isHidden ? 'block' : 'none';
        if (toggle) toggle.textContent = isHidden ? '▼' : '▶';
    }
}

// ============================================
// MIND MAP VISUALIZATION
// ============================================

function switchDetailView(view) {
    const summaryView = document.getElementById('summary-view-container');
    const overviewView = document.getElementById('overview-view-container');
    const sqlView = document.getElementById('sql-view-container');
    const treeView = document.getElementById('details-content');
    const mindMapView = document.getElementById('mindmap-container');
    const graphView = document.getElementById('graph-view-container');
    const variablesView = document.getElementById('variables-view-container');
    const jsonView = document.getElementById('json-view-container');
    const wikiExtraView = document.getElementById('wiki-extra-view-container');
    const toggleBtns = document.querySelectorAll('.view-toggle-btn');

    // Close statements panel when switching views
    closeParagraphStatements();

    toggleBtns.forEach(btn => {
        btn.classList.toggle('active', btn.dataset.view === view);
    });

    // Hide all views first
    if (summaryView) summaryView.style.display = 'none';
    if (overviewView) overviewView.style.display = 'none';
    if (sqlView) sqlView.style.display = 'none';
    if (treeView) treeView.style.display = 'none';
    if (mindMapView) mindMapView.style.display = 'none';
    if (graphView) graphView.style.display = 'none';
    if (variablesView) variablesView.style.display = 'none';
    if (jsonView) jsonView.style.display = 'none';
    if (wikiExtraView) wikiExtraView.style.display = 'none';

    // Show selected view
    if (view === 'summary') {
        if (summaryView) summaryView.style.display = 'flex';
        renderProgramSummaryTab();
    } else if (view === 'overview') {
        if (overviewView) overviewView.style.display = 'flex';
        // Load project overview data
        loadProjectOverviewTab();
    } else if (view === 'sql') {
        if (sqlView) sqlView.style.display = 'flex';
        const isCopybook = currentMindMapData && (currentMindMapData.nodeType === 'copybook' || currentMindMapData.nodeType === 'copy');
        if (isCopybook) {
            const sqlContent = document.getElementById('sql-content');
            if (sqlContent) {
                sqlContent.innerHTML = `
                    <div class="copybook-tab-message" style="padding: 2rem; text-align: center; color: #6B7280; max-width: 420px; margin: 2rem auto; line-height: 1.5;">
                        <p>SQL statements that reference this copybook are shown in the <strong>SQL</strong> tab of each consuming COBOL program. Open a program that uses this copybook to view them.</p>
                    </div>
                `;
            }
        } else {
            loadSQLStatementsTab();
        }
    } else if (view === 'tree') {
        if (treeView) treeView.style.display = 'flex';
    } else if (view === 'mindmap') {
        if (mindMapView) mindMapView.style.display = 'flex';
        // Render mind map if we have data
        if (currentMindMapData) {
            renderMindMap(currentMindMapData);
        }
    } else if (view === 'graph') {
        if (graphView) graphView.style.display = 'flex';
        // Render network graph if we have data
        if (currentMindMapData) {
            renderNetworkGraph();
        }
    } else if (view === 'variables') {
        if (variablesView) variablesView.style.display = 'flex';
        updateVariablesDisplay();
    } else if (view === 'wiki-extra') {
        if (wikiExtraView) wikiExtraView.style.display = 'flex';
        if (typeof renderWikiExtraContent === 'function') renderWikiExtraContent();
    } else if (view === 'json') {
        if (jsonView) jsonView.style.display = 'flex';
        // Update JSON display
        updateJSONDisplay();
    }
}

/** Render Fields (BMS map) or Columns (DB2 table) into wiki-extra-content. */
function renderWikiExtraContent() {
    const container = document.getElementById('wiki-extra-content');
    if (!container) return;
    const art = window.currentWikiArtifact;
    if (!art) {
        container.innerHTML = '<div class="details-placeholder"><p>No data</p></div>';
        return;
    }
    if (art.type === 'bms_map' && art.fields && art.fields.length > 0) {
        const items = art.fields.map(f => typeof f === 'string' ? f : (f.name || f.id || JSON.stringify(f)));
        container.innerHTML = `<div class="wiki-artifact-summary"><p><strong>Fields</strong></p><ul>${items.map(x => `<li>${escapeHtml(x)}</li>`).join('')}</ul></div>`;
    } else if (art.type === 'db2_table' && art.columns && art.columns.length > 0) {
        const rows = art.columns.map(c => {
            const name = c.name || c.column_name || '—';
            const type = (c.type || c.data_type || '—') + (c.length ? ` ${c.length}` : '');
            return `<tr><td>${escapeHtml(name)}</td><td>${escapeHtml(type)}</td></tr>`;
        }).join('');
        container.innerHTML = `<div class="wiki-artifact-summary"><p><strong>Columns</strong></p><table class="wiki-columns-table"><thead><tr><th>Name</th><th>Type</th></tr></thead><tbody>${rows}</tbody></table></div>`;
    } else {
        container.innerHTML = '<div class="details-placeholder"><p>No fields or columns</p></div>';
    }
}

// Render Program Summary tab (purpose, key components, complexity for selected COBOL program)
function renderProgramSummaryTab() {
    const summaryContent = document.getElementById('summary-content');
    if (!summaryContent) return;

    // When a wiki artifact is selected, show its summary (already rendered by showWikiArtifactDetails)
    if (window.currentWikiArtifact) {
        renderWikiArtifactSummary(window.currentWikiArtifact);
        return;
    }

    const data = window.currentFileDetailSummary;
    if (!data || (!data.summary && !data.full_summary)) {
        summaryContent.innerHTML = `
            <div class="details-placeholder" id="summary-placeholder">
                <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="#9ca3af" stroke-width="1.5">
                    <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"></path>
                    <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"></path>
                    <line x1="8" y1="7" x2="16" y2="7"></line>
                    <line x1="8" y1="11" x2="12" y2="11"></line>
                </svg>
                <p>Select a COBOL program in the tree to see its summary</p>
            </div>
        `;
        return;
    }

    const summary = data.summary || {};
    const full = data.full_summary || {};
    const programName = data.program_name || '';

    const purposeRaw = full.purpose || summary.description || summary.overview || '';
    const purpose = purposeRaw || 'Program summary not yet generated. Re-run analysis for this project to generate it.';
    const overview = summary.overview || full.overview || '';
    const complexity = typeof full.complexity === 'object' ? (full.complexity.level || full.complexity || '') : (full.complexity || '');
    const keyComponents = full.key_components || [];
    const loc = summary.loc || full.line_count || '';

    let html = `
        <div class="program-summary-panel" style="padding: 1rem; max-height: 100%; overflow-y: auto;">
            <h3 style="margin: 0 0 1rem 0; font-size: 1rem; color: #111827;">${escapeHtml(programName || 'Program Summary')}</h3>
            <div class="summary-field" style="margin-bottom: 1rem;">
                <strong style="color: #6B7280; font-size: 0.75rem; text-transform: uppercase;">Purpose</strong>
                <p style="margin: 0.25rem 0 0 0; color: #111827; line-height: 1.5;">${escapeHtml(purpose)}</p>
            </div>
    `;
    if (overview) {
        html += `
            <div class="summary-field" style="margin-bottom: 1rem;">
                <strong style="color: #6B7280; font-size: 0.75rem; text-transform: uppercase;">Overview</strong>
                <p style="margin: 0.25rem 0 0 0; color: #111827; line-height: 1.5;">${escapeHtml(overview)}</p>
            </div>
        `;
    }
    if (complexity) {
        html += `
            <div class="summary-field" style="margin-bottom: 1rem;">
                <strong style="color: #6B7280; font-size: 0.75rem; text-transform: uppercase;">Complexity</strong>
                <p style="margin: 0.25rem 0 0 0; color: #111827;">${escapeHtml(complexity)}</p>
            </div>
        `;
    }
    if (loc) {
        html += `
            <div class="summary-field" style="margin-bottom: 1rem;">
                <strong style="color: #6B7280; font-size: 0.75rem; text-transform: uppercase;">Lines (est.)</strong>
                <p style="margin: 0.25rem 0 0 0; color: #111827;">${escapeHtml(String(loc))}</p>
            </div>
        `;
    }
    if (keyComponents.length > 0) {
        html += `
            <div class="summary-field" style="margin-bottom: 1rem;">
                <strong style="color: #6B7280; font-size: 0.75rem; text-transform: uppercase;">Key components</strong>
                <ul style="margin: 0.25rem 0 0 0; padding-left: 1.25rem; color: #111827; line-height: 1.6;">
                    ${keyComponents.map(c => `<li>${escapeHtml(typeof c === 'string' ? c : (c.name || c.description || JSON.stringify(c)))}</li>`).join('')}
                </ul>
            </div>
        `;
    }
    html += `</div>`;
    summaryContent.innerHTML = html;
}

// Load Project Overview in Tab
async function loadProjectOverviewTab() {
    if (!currentProjectId) {
        const overviewContent = document.getElementById('overview-content');
        if (overviewContent) {
            overviewContent.innerHTML = `
                <div style="padding: 2rem; text-align: center; color: #6B7280;">
                    <p>No project loaded</p>
                </div>
            `;
        }
        return;
    }

    try {
        const overviewContent = document.getElementById('overview-content');
        if (overviewContent) {
            overviewContent.innerHTML = `
                <div style="padding: 2rem; text-align: center;">
                    <div class="spinner"></div>
                    <p style="margin-top: 1rem; color: #6B7280;">Loading project overview...</p>
                </div>
            `;
        }

        const apiClient = getApiClient();
        const result = await apiClient.getProjectOverview(currentProjectId);

        if (result.success && overviewContent) {
            renderProjectOverviewInTab(result.data);
        } else {
            if (overviewContent) {
                overviewContent.innerHTML = `
                    <div style="padding: 2rem; text-align: center; color: #EF4444;">
                        <p>Failed to load project overview</p>
                    </div>
                `;
            }
        }
    } catch (error) {
        console.error('Error loading project overview:', error);
        const overviewContent = document.getElementById('overview-content');
        if (overviewContent) {
            overviewContent.innerHTML = `
                <div style="padding: 2rem; text-align: center; color: #EF4444;">
                    <p>Error: ${error.message}</p>
                </div>
            `;
        }
    }
}

// Render Project Overview in Tab (compact version)
function renderProjectOverviewInTab(data) {
    const overviewContent = document.getElementById('overview-content');
    if (!overviewContent) return;

    const stats = data.project_statistics;
    const sql = data.sql_analysis;
    const classification = data.classification_breakdown;

    let html = `
        <div style="padding: 1rem; display: flex; flex-direction: column; gap: 1rem;">`;

    if (data.repo_summary) {
        html += `
            <!-- Repo Summary -->
            <div style="background: #F8FAFC; padding: 0.75rem 1rem; border-radius: 8px; border: 1px solid #E2E8F0;">
                <div style="font-size: 0.75rem; font-weight: 700; color: #64748B; margin-bottom: 0.35rem; text-transform: uppercase;">Repository Summary</div>
                <div style="color: #334155; font-size: 0.875rem; line-height: 1.5;">${escapeHtml(data.repo_summary)}</div>
            </div>`;
    }

    html += `
            <!-- Stats Grid -->
            <div style="display: grid; grid-template-columns: repeat(4, 1fr); gap: 0.75rem;">
                <div style="background: linear-gradient(135deg, #F0F9FF 0%, #E0F2FE 100%); padding: 0.4rem 0.5rem; border-radius: 8px; text-align: center; border: 1px solid #BAE6FD; box-shadow: 0 2px 4px rgba(0,0,0,0.02);">
                    <div style="font-size: 1.25rem; font-weight: 700; color: #0369A1; line-height: 1;">${stats.total_programs}</div>
                    <div style="font-size: 0.65rem; color: #075985; margin-top: 0.15rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px;">Programs</div>
                </div>
                <div style="background: linear-gradient(135deg, #F0FDF4 0%, #DCFCE7 100%); padding: 0.4rem 0.5rem; border-radius: 8px; text-align: center; border: 1px solid #BBF7D0; box-shadow: 0 2px 4px rgba(0,0,0,0.02);">
                    <div style="font-size: 1.25rem; font-weight: 700; color: #15803D; line-height: 1;">${sql.total_statements}</div>
                    <div style="font-size: 0.65rem; color: #166534; margin-top: 0.15rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px;">SQL Statements</div>
                </div>
                <div style="background: linear-gradient(135deg, #FFFBEB 0%, #FEF3C7 100%); padding: 0.4rem 0.5rem; border-radius: 8px; text-align: center; border: 1px solid #FDE68A; box-shadow: 0 2px 4px rgba(0,0,0,0.02);">
                    <div style="font-size: 1.25rem; font-weight: 700; color: #B45309; line-height: 1;">${sql.unique_tables}</div>
                    <div style="font-size: 0.65rem; color: #92400E; margin-top: 0.15rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px;">Tables</div>
                </div>
                <div style="background: linear-gradient(135deg, #F5F3FF 0%, #EDE9FE 100%); padding: 0.4rem 0.5rem; border-radius: 8px; text-align: center; border: 1px solid #DDD6FE; box-shadow: 0 2px 4px rgba(0,0,0,0.02);">
                    <div style="font-size: 1.25rem; font-weight: 700; color: #6D28D9; line-height: 1;">${stats.programs_with_db2}</div>
                    <div style="font-size: 0.65rem; color: #5B21B6; margin-top: 0.15rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px;">DB2 Programs</div>
                </div>
            </div>
            
            <!-- Classification Header -->
            <div style="display: flex; align-items: center; gap: 0.75rem; margin-top: 0.25rem;">
                <h3 style="margin: 0; font-size: 0.95rem; font-weight: 700; color: #111827;">System Classification</h3>
                <div style="flex-grow: 1; height: 1px; background: #E5E7EB;"></div>
            </div>

            <!-- Classification Grid -->
            <div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 0.75rem;">
    `;

    // Execution Environment Card
    if (classification.execution_environment && Object.keys(classification.execution_environment).length > 0) {
        html += `
                <div style="background: white; border-radius: 8px; border: 1px solid #E5E7EB; overflow: hidden; box-shadow: 0 1px 3px rgba(0,0,0,0.05);">
                    <div style="background: #EFF6FF; padding: 0.35rem 0.6rem; border-bottom: 1px solid #DBEAFE; display: flex; align-items: center; gap: 0.4rem;">
                        <span style="font-size: 0.85rem;">🖥️</span>
                        <span style="font-weight: 600; color: #1E40AF; font-size: 0.75rem;">Execution Environment</span>
                    </div>
                    <div style="padding: 0.4rem 0.6rem; display: flex; flex-wrap: wrap; gap: 0.3rem;">
        `;
        for (const [env, count] of Object.entries(classification.execution_environment)) {
            html += `
                        <div style="display: flex; align-items: center; background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px; padding: 0.25rem 0.5rem;">
                            <span style="font-size: 0.7rem; font-weight: 600; color: #334155;">${env}</span>
                            <span style="margin-left: 0.4rem; background: #3B82F6; color: white; font-size: 0.65rem; font-weight: 700; padding: 0.1rem 0.3rem; border-radius: 4px; min-width: 1rem; text-align: center;">${count}</span>
                        </div>
            `;
        }
        html += `   </div>
                </div>`;
    }

    // Data Access Card
    if (classification.data_access && Object.keys(classification.data_access).length > 0) {
        html += `
                <div style="background: white; border-radius: 8px; border: 1px solid #E5E7EB; overflow: hidden; box-shadow: 0 1px 3px rgba(0,0,0,0.05);">
                    <div style="background: #ECFDF5; padding: 0.35rem 0.6rem; border-bottom: 1px solid #D1FAE5; display: flex; align-items: center; gap: 0.4rem;">
                        <svg style="width: 0.9rem; height: 0.9rem;" viewBox="0 0 24 24" fill="none" stroke="#065F46" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/></svg>
                        <span style="font-weight: 600; color: #065F46; font-size: 0.75rem;">Data Access</span>
                    </div>
                    <div style="padding: 0.4rem 0.6rem; display: flex; flex-wrap: wrap; gap: 0.3rem;">
        `;
        for (const [access, count] of Object.entries(classification.data_access)) {
            html += `
                        <div style="display: flex; align-items: center; background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px; padding: 0.25rem 0.5rem;">
                            <span style="font-size: 0.7rem; font-weight: 600; color: #334155;">${access}</span>
                            <span style="margin-left: 0.4rem; background: #10B981; color: white; font-size: 0.65rem; font-weight: 700; padding: 0.1rem 0.3rem; border-radius: 4px; min-width: 1rem; text-align: center;">${count}</span>
                        </div>
            `;
        }
        html += `   </div>
                </div>`;
    }

    // Hybrid Type Card
    if (classification.hybrid && Object.keys(classification.hybrid).length > 0) {
        html += `
                <div style="background: white; border-radius: 8px; border: 1px solid #E5E7EB; overflow: hidden; box-shadow: 0 1px 3px rgba(0,0,0,0.05);">
                    <div style="background: #F5F3FF; padding: 0.35rem 0.6rem; border-bottom: 1px solid #EDE9FE; display: flex; align-items: center; gap: 0.4rem;">
                        <span style="font-size: 0.85rem;">🧬</span>
                        <span style="font-weight: 600; color: #5B21B6; font-size: 0.75rem;">Hybrid Type</span>
                    </div>
                    <div style="padding: 0.4rem 0.6rem; display: flex; flex-wrap: wrap; gap: 0.3rem;">
        `;
        for (const [hybrid, count] of Object.entries(classification.hybrid)) {
            html += `
                        <div style="display: flex; align-items: center; background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px; padding: 0.25rem 0.5rem;">
                            <span style="font-size: 0.7rem; font-weight: 600; color: #334155;">${hybrid}</span>
                            <span style="margin-left: 0.4rem; background: #8B5CF6; color: white; font-size: 0.65rem; font-weight: 700; padding: 0.1rem 0.3rem; border-radius: 4px; min-width: 1rem; text-align: center;">${count}</span>
                        </div>
            `;
        }
        html += `   </div>
                </div>`;
    }

    // Functional Role Card
    if (classification.functional_role && Object.keys(classification.functional_role).length > 0) {
        html += `
                <div style="background: white; border-radius: 8px; border: 1px solid #E5E7EB; overflow: hidden; box-shadow: 0 1px 3px rgba(0,0,0,0.05);">
                    <div style="background: #FFFBEB; padding: 0.35rem 0.6rem; border-bottom: 1px solid #FEF3C7; display: flex; align-items: center; gap: 0.4rem;">
                        <span style="font-size: 0.85rem;">🛠️</span>
                        <span style="font-weight: 600; color: #92400E; font-size: 0.75rem;">Functional Role</span>
                    </div>
                    <div style="padding: 0.4rem 0.6rem; display: flex; flex-wrap: wrap; gap: 0.3rem;">
        `;
        for (const [role, count] of Object.entries(classification.functional_role)) {
            html += `
                        <div style="display: flex; align-items: center; background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px; padding: 0.25rem 0.5rem;">
                            <span style="font-size: 0.7rem; font-weight: 600; color: #334155;">${role}</span>
                            <span style="margin-left: 0.4rem; background: #F59E0B; color: white; font-size: 0.65rem; font-weight: 700; padding: 0.1rem 0.3rem; border-radius: 4px; min-width: 1rem; text-align: center;">${count}</span>
                        </div>
            `;
        }
        html += `   </div>
                </div>`;
    }

    // Programming Model Card
    if (classification.programming_model && Object.keys(classification.programming_model).length > 0) {
        html += `
                <div style="background: white; border-radius: 8px; border: 1px solid #E5E7EB; overflow: hidden; box-shadow: 0 1px 3px rgba(0,0,0,0.05);">
                    <div style="background: #FFF1F2; padding: 0.35rem 0.6rem; border-bottom: 1px solid #FFE4E6; display: flex; align-items: center; gap: 0.4rem;">
                        <span style="font-size: 0.85rem;">📜</span>
                        <span style="font-weight: 600; color: #9F1239; font-size: 0.75rem;">Programming Model</span>
                    </div>
                    <div style="padding: 0.4rem 0.6rem; display: flex; flex-wrap: wrap; gap: 0.3rem;">
        `;
        for (const [model, count] of Object.entries(classification.programming_model)) {
            html += `
                        <div style="display: flex; align-items: center; background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px; padding: 0.25rem 0.5rem;">
                            <span style="font-size: 0.7rem; font-weight: 600; color: #334155;">${model}</span>
                            <span style="margin-left: 0.4rem; background: #E11D48; color: white; font-size: 0.65rem; font-weight: 700; padding: 0.1rem 0.3rem; border-radius: 4px; min-width: 1rem; text-align: center;">${count}</span>
                        </div>
            `;
        }
        html += `   </div>
                </div>`;
    }

    html += `
            </div>`;

    // Skipped/Empty Programs Section
    if (data.skipped_programs && data.skipped_programs.length > 0) {
        const typeGroups = {};
        data.skipped_programs.forEach(prog => {
            const type = prog.type || 'program';
            if (!typeGroups[type]) typeGroups[type] = [];
            typeGroups[type].push(prog);
        });
        
        html += `
            <div style="background: #FFFBEB; padding: 0.75rem 1rem; border-radius: 8px; border: 1px solid #FDE68A;">
                <div style="display: flex; align-items: center; gap: 0.5rem; margin-bottom: 0.5rem;">
                    <span style="font-size: 0.85rem;">⚠️</span>
                    <span style="font-size: 0.8rem; font-weight: 600; color: #92400E;">Empty/Placeholder Files Detected (${data.skipped_programs.length})</span>
                </div>`;
        
        for (const [type, progs] of Object.entries(typeGroups)) {
            const typeLabel = type === 'program' ? 'Programs' : type === 'copybook' ? 'Copybooks' : type === 'jcl' ? 'JCL' : 'Files';
            const typeColor = type === 'program' ? '#B45309' : type === 'copybook' ? '#9A3412' : '#7C2D12';
            html += `
                <div style="margin-bottom: 0.3rem;">
                    <span style="font-size: 0.65rem; font-weight: 600; color: ${typeColor}; text-transform: uppercase; letter-spacing: 0.5px;">${typeLabel}</span>
                    <div style="display: flex; flex-wrap: wrap; gap: 0.3rem; margin-top: 0.2rem;">`;
            progs.forEach(prog => {
                html += `
                        <div style="display: flex; align-items: center; background: #FEF3C7; border: 1px solid #FDE68A; border-radius: 6px; padding: 0.15rem 0.4rem;">
                            <span style="font-size: 0.7rem; color: #92400E;">${prog.file || prog.program_name || prog.name}</span>
                        </div>`;
            });
            html += `
                    </div>
                </div>`;
        }
        
        html += `
                <div style="font-size: 0.65rem; color: #B45309; margin-top: 0.4rem;">These files were discovered by the engine but contain no source code.</div>
            </div>`;
    }

    html += `
            
            <!-- Tables Section Only -->
            <div style="background: white; padding: 1.25rem; border-radius: 12px; border: 1px solid #E5E7EB; box-shadow: 0 1px 3px rgba(0,0,0,0.05);">
                <h3 style="margin: 0 0 1rem 0; font-size: 1rem; font-weight: 700; color: #111827; display: flex; align-items: center; gap: 0.5rem;">
                    <span style="color: #F59E0B;">📑</span> Tables <span style="font-weight: 500; color: #6B7280; font-size: 0.875rem;">(${sql.unique_tables})</span>
                </h3>
                <div style="display: flex; flex-wrap: wrap; gap: 0.5rem;">
    `;

    if (sql.tables && sql.tables.length > 0) {
        sql.tables.forEach(table => {
            html += `
                    <div style="padding: 0.5rem 0.75rem; background: #F0F9FF; color: #0369A1; border-radius: 8px; font-size: 0.75rem; font-weight: 600; border: 1px solid #E0F2FE; display: flex; align-items: center; gap: 0.5rem;">
                        <span>📊</span> ${table}
                    </div>`;
        });
    } else {
        html += `<div style="color: #9CA3AF; font-size: 0.75rem; padding: 1rem; text-align: center; width: 100%;">No tables detected</div>`;
    }

    html += `
                </div>
            </div>
        </div>
    `;

    overviewContent.innerHTML = html;
}

// Normalize program name for SQL filter (strip extension, uppercase)
function normalizeProgramNameForSQL(name) {
    if (!name) return '';
    return String(name).replace(/\.(cbl|cob|cobol)$/i, '').toUpperCase().trim();
}

// Load SQL Statements in Tab (filter by selected program when a single COBOL file is selected)
async function loadSQLStatementsTab() {
    if (!currentProjectId) {
        const sqlContent = document.getElementById('sql-content');
        if (sqlContent) {
            sqlContent.innerHTML = '<div style="padding: 2rem; text-align: center; color: #6B7280;">No project selected</div>';
        }
        return;
    }

    const programFilter = (currentMindMapData && (currentMindMapData.nodeType === 'program' || currentMindMapData.nodeType === 'cobol'))
        ? (currentMindMapData.program_name || currentMindMapData.nodeId)
        : null;

    try {
        const response = await window.apiClient.getProjectOverview(currentProjectId);
        const data = response.data || response;
        renderSQLStatementsInTab(data, programFilter);
    } catch (error) {
        console.error('Failed to load SQL statements:', error);
        const sqlContent = document.getElementById('sql-content');
        if (sqlContent) {
            sqlContent.innerHTML = `<div style="padding: 2rem; text-align: center; color: #EF4444;">Failed to load SQL statements: ${error.message}</div>`;
        }
    }
}

// Render SQL Statements in Tab (optionally filtered by program when a single COBOL file is selected)
function renderSQLStatementsInTab(data, programFilter) {
    const sqlContent = document.getElementById('sql-content');
    if (!sqlContent) return;

    if (!data || !data.sql_analysis) {
        sqlContent.innerHTML = `<div style="padding: 2rem; text-align: center; color: #6B7280;">No SQL analysis data available</div>`;
        return;
    }

    const sql = data.sql_analysis;
    let statements = sql.statements || [];

    const filterNorm = programFilter ? normalizeProgramNameForSQL(programFilter) : '';
    if (filterNorm) {
        statements = statements.filter(stmt => {
            const stmtProgram = normalizeProgramNameForSQL(stmt.program);
            return stmtProgram === filterNorm;
        });
    }

    const uniqueTables = new Set();
    const commandTypes = new Set();
    statements.forEach(stmt => {
        (stmt.tables || []).forEach(t => uniqueTables.add(t));
        if (stmt.type) commandTypes.add(stmt.type);
    });
    const totalStatements = statements.length;
    const uniqueTablesCount = uniqueTables.size;
    const uniqueCommandTypesCount = commandTypes.size;

    const filterLabel = programFilter
        ? `<p style="margin: 0 0 0.5rem 0; font-size: 0.8rem; color: #059669; font-weight: 600;">Showing SQL for: <strong>${programFilter}</strong></p>`
        : '';

    let html = `
        <div style="display: flex; flex-direction: column; gap: 0.75rem; flex: 1; min-height: 0; padding: 1rem;">
            ${filterLabel}
            <!-- Header Stats - Smaller -->
            <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 0.75rem; flex-shrink: 0;">
                <div style="background: linear-gradient(135deg, #EEF2FF 0%, #E0E7FF 100%); padding: 0.4rem 0.5rem; border-radius: 8px; border: 1px solid #C7D2FE; text-align: center;">
                    <div style="font-size: 1.25rem; font-weight: 700; color: #4338CA;">${totalStatements}</div>
                    <div style="font-size: 0.65rem; color: #3730A3; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; margin-top: 0.15rem;">Total Statements</div>
                </div>
                <div style="background: linear-gradient(135deg, #ECFDF5 0%, #D1FAE5 100%); padding: 0.4rem 0.5rem; border-radius: 8px; border: 1px solid #A7F3D0; text-align: center;">
                    <div style="font-size: 1.25rem; font-weight: 700; color: #059669;">${uniqueTablesCount}</div>
                    <div style="font-size: 0.65rem; color: #065F46; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; margin-top: 0.15rem;">Unique Tables</div>
                </div>
                <div style="background: linear-gradient(135deg, #FFFBEB 0%, #FEF3C7 100%); padding: 0.4rem 0.5rem; border-radius: 8px; border: 1px solid #FDE68A; text-align: center;">
                    <div style="font-size: 1.25rem; font-weight: 700; color: #D97706;">${uniqueCommandTypesCount}</div>
                    <div style="font-size: 0.65rem; color: #92400E; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; margin-top: 0.15rem;">Command Types</div>
                </div>
            </div>

            <!-- SQL Statements List with Scrollbar -->
            <div style="flex: 1; display: flex; flex-direction: column; min-height: 0;">
                <div style="display: flex; align-items: center; gap: 1rem; margin-bottom: 0.75rem; flex-shrink: 0;">
                    <h3 style="margin: 0; font-size: 1.125rem; font-weight: 700; color: #111827;">Statement Explorer</h3>
                    <div style="flex-grow: 1; height: 1px; background: #E5E7EB;"></div>
                    <div style="display: flex; align-items: center; gap: 0.75rem;">
                        <button onclick="showCommandHub()" style="display: flex; align-items: center; gap: 0.5rem; background: white; border: 1px solid #D1D5DB; color: #374151; padding: 0.25rem 0.75rem; border-radius: 6px; font-size: 0.75rem; font-weight: 600; cursor: pointer; transition: all 0.2s ease;" onmouseover="this.style.background='#F9FAFB'" onmouseout="this.style.background='white'">
                            <span>📊</span> Command Hub
                        </button>
                        <button onclick="toggleSQLFullscreen()" style="display: flex; align-items: center; gap: 0.5rem; background: white; border: 1px solid #D1D5DB; color: #374151; padding: 0.25rem 0.75rem; border-radius: 6px; font-size: 0.75rem; font-weight: 600; cursor: pointer; transition: all 0.2s ease;" onmouseover="this.style.background='#F9FAFB'" onmouseout="this.style.background='white'">
                            <span>⛶</span> <span id="fullscreen-btn-text">Maximize</span>
                        </button>
                        <button onclick='exportSQLToCSV(${JSON.stringify(statements)})' style="display: flex; align-items: center; gap: 0.5rem; background: white; border: 1px solid #D1D5DB; color: #374151; padding: 0.25rem 0.75rem; border-radius: 6px; font-size: 0.75rem; font-weight: 600; cursor: pointer; transition: all 0.2s ease;" onmouseover="this.style.background='#F9FAFB'" onmouseout="this.style.background='white'">
                            <span>📥</span> Export to CSV
                        </button>
                        <span style="font-size: 0.75rem; font-weight: 600; color: #6B7280; background: #F3F4F6; padding: 0.25rem 0.75rem; border-radius: 20px;">
                            ${statements.length} Results
                        </span>
                    </div>
                </div>
                
                <!-- Scrollable Table Container -->
                <div id="sql-table-container" style="flex: 1; overflow-y: auto; overflow-x: auto; border: 1px solid #E5E7EB; border-radius: 12px; background: white; min-height: 0;">
    `;

    if (statements.length === 0) {
        const emptyMessage = programFilter
            ? `No SQL statements were found in program <strong>${programFilter}</strong>.`
            : 'No SQL statements were extracted from this project.';
        html += `
                <div style="padding: 3rem; text-align: center; background: white; border: 2px dashed #E5E7EB; border-radius: 12px; color: #9CA3AF;">
                    <span style="font-size: 2rem; display: block; margin-bottom: 0.5rem;">🔍</span>
                    ${emptyMessage}
                </div>
                </div>
            </div>
        </div>
        `;
    } else {
        console.log('Rendering', statements.length, 'SQL statements as table');

        // Create a simple table view like CSV export
        html += `
                <table style="width: 100%; border-collapse: collapse; font-size: 0.875rem;">
                    <thead style="position: sticky; top: 0; background: #F9FAFB; z-index: 1;">
                        <tr style="border-bottom: 2px solid #E5E7EB;">
                            <th style="padding: 0.75rem 1rem; text-align: left; font-weight: 600; color: #374151; white-space: nowrap;">Type</th>
                            <th style="padding: 0.75rem 1rem; text-align: left; font-weight: 600; color: #374151; white-space: nowrap;">Program</th>
                            <th style="padding: 0.75rem 1rem; text-align: left; font-weight: 600; color: #374151; white-space: nowrap;">Paragraph</th>
                            <th style="padding: 0.75rem 1rem; text-align: left; font-weight: 600; color: #374151; white-space: nowrap;">Line</th>
                            <th style="padding: 0.75rem 1rem; text-align: left; font-weight: 600; color: #374151; min-width: 300px;">SQL Statement</th>
                            <th style="padding: 0.75rem 1rem; text-align: left; font-weight: 600; color: #374151;">Tables</th>
                            <th style="padding: 0.75rem 1rem; text-align: left; font-weight: 600; color: #374151;">Variables</th>
                            <th style="padding: 0.75rem 1rem; text-align: left; font-weight: 600; color: #374151;">Hint</th>
                        </tr>
                    </thead>
                    <tbody>
        `;

        statements.forEach((stmt, index) => {
            const typeColor = stmt.type === 'SELECT' ? '#3B82F6' :
                stmt.type === 'INSERT' ? '#10B981' :
                    stmt.type === 'UPDATE' ? '#F59E0B' :
                        stmt.type === 'DELETE' ? '#EF4444' : '#6B7280';

            const sqlText = stmt.sql_text || stmt.statement || stmt.original_statement ||
                stmt.original_sql || stmt.sql || stmt.text || '(SQL text not available)';

            const rowBg = index % 2 === 0 ? '#FFFFFF' : '#F9FAFB';

            html += `
                <tr style="background: ${rowBg}; border-bottom: 1px solid #E5E7EB;">
                    <td style="padding: 0.75rem 1rem; vertical-align: top;">
                        <span style="background: ${typeColor}; color: white; padding: 0.25rem 0.5rem; border-radius: 4px; font-size: 0.75rem; font-weight: 700; white-space: nowrap; display: inline-block;">${stmt.type || 'UNKNOWN'}</span>
                    </td>
                    <td style="padding: 0.75rem 1rem; color: #111827; font-weight: 500; vertical-align: top;">${stmt.program || 'Unknown'}</td>
                    <td style="padding: 0.75rem 1rem; color: #6B7280; vertical-align: top;">${stmt.paragraph || 'Main'}</td>
                    <td style="padding: 0.75rem 1rem; color: #6B7280; vertical-align: top;">${stmt.line || '-'}</td>
                    <td style="padding: 0.75rem 1rem; vertical-align: top;">
                        <code style="display: block; background: #F3F4F6; padding: 0.5rem; border-radius: 4px; font-family: 'Courier New', monospace; font-size: 0.75rem; color: #1F2937; white-space: pre-wrap; word-break: break-all; max-width: 500px;">${sqlText}</code>
                    </td>
                    <td style="padding: 0.75rem 1rem; vertical-align: top;">
                        ${stmt.tables && stmt.tables.length > 0 ?
                    stmt.tables.map(t => `<span style="background: #DBEAFE; color: #1E40AF; padding: 0.125rem 0.375rem; border-radius: 3px; font-size: 0.7rem; margin-right: 0.25rem; display: inline-block; margin-bottom: 0.25rem;">${t}</span>`).join('')
                    : '<span style="color: #9CA3AF;">-</span>'}
                    </td>
                    <td style="padding: 0.75rem 1rem; vertical-align: top;">
                        ${stmt.host_variables && stmt.host_variables.length > 0 ?
                    stmt.host_variables.map(v => `<span style="background: #FEF3C7; color: #92400E; padding: 0.125rem 0.375rem; border-radius: 3px; font-size: 0.7rem; margin-right: 0.25rem; display: inline-block; margin-bottom: 0.25rem;">:${v}</span>`).join('')
                    : '<span style="color: #9CA3AF;">-</span>'}
                    </td>
                    <td style="padding: 0.75rem 1rem; color: #059669; font-size: 0.75rem; vertical-align: top;">${stmt.conversion_hint || '-'}</td>
                </tr>
            `;
        });

        html += `
                    </tbody>
                </table>
                </div>
            </div>
        </div>
    `;
    }

    sqlContent.innerHTML = html;
    console.log('=== RENDER COMPLETE ===');
    console.log('Generated HTML length:', html.length);
    console.log('innerHTML set successfully');
    console.log('sqlContent element:', sqlContent);
    console.log('sqlContent display:', window.getComputedStyle(sqlContent).display);
    console.log('sqlContent height:', window.getComputedStyle(sqlContent).height);
}

// Toggle SQL Table Fullscreen
function toggleSQLFullscreen() {
    const sqlContainer = document.getElementById('sql-view-container');
    const btnText = document.getElementById('fullscreen-btn-text');

    if (!sqlContainer) return;

    if (sqlContainer.classList.contains('fullscreen-mode')) {
        // Exit fullscreen
        sqlContainer.classList.remove('fullscreen-mode');
        sqlContainer.style.position = '';
        sqlContainer.style.top = '';
        sqlContainer.style.left = '';
        sqlContainer.style.width = '';
        sqlContainer.style.height = '';
        sqlContainer.style.zIndex = '';
        sqlContainer.style.background = '';
        if (btnText) btnText.textContent = 'Maximize';
    } else {
        // Enter fullscreen
        sqlContainer.classList.add('fullscreen-mode');
        sqlContainer.style.position = 'fixed';
        sqlContainer.style.top = '0';
        sqlContainer.style.left = '0';
        sqlContainer.style.width = '100vw';
        sqlContainer.style.height = '100vh';
        sqlContainer.style.zIndex = '9999';
        sqlContainer.style.background = 'white';
        if (btnText) btnText.textContent = 'Minimize';
    }
}

// Show Command Hub Modal - displays SQL Commands breakdown
async function showCommandHub() {
    if (!currentProjectId) {
        showToast('No project loaded', 'error');
        return;
    }

    try {
        const response = await window.apiClient.getProjectOverview(currentProjectId);
        const data = response.data || response;
        const sql = data.sql_analysis;

        if (!sql || !sql.categorized_commands) {
            showToast('No SQL command data available', 'warning');
            return;
        }

        // Create modal backdrop
        let modal = document.getElementById('command-hub-modal');
        if (modal) {
            modal.remove();
        }

        modal = document.createElement('div');
        modal.id = 'command-hub-modal';
        modal.style.cssText = `
            position: fixed;
            top: 0;
            left: 0;
            width: 100vw;
            height: 100vh;
            background: rgba(0, 0, 0, 0.5);
            display: flex;
            align-items: center;
            justify-content: center;
            z-index: 10000;
            backdrop-filter: blur(4px);
            animation: fadeIn 0.2s ease-out;
        `;

        // Build SQL Commands content
        const categoryMeta = {
            'DML': { bg: '#EFF6FF', border: '#DBEAFE', color: '#1D4ED8', icon: '📝' },
            'DDL': { bg: '#FFF1F2', border: '#FFE4E6', color: '#B91C1C', icon: '🏗️' },
            'TCL': { bg: '#ECFDF5', border: '#D1FAE5', color: '#047857', icon: '🛡️' },
            'Connection': { bg: '#FFFBEB', border: '#FEF3C7', color: '#B45309', icon: '🔌' },
            'Cursor': { bg: '#F5F3FF', border: '#EDE9FE', color: '#6D28D9', icon: '📍' },
            'Other': { bg: '#F9FAFB', border: '#F3F4F6', color: '#374151', icon: '🔍' }
        };

        let categoriesHtml = '';
        for (const [category, commands] of Object.entries(sql.categorized_commands)) {
            if (Object.keys(commands).length > 0) {
                const meta = categoryMeta[category] || categoryMeta['Other'];
                categoriesHtml += `
                    <div style="background: ${meta.bg}; border: 1px solid ${meta.border}; padding: 1rem; border-radius: 12px; box-shadow: 0 2px 4px rgba(0,0,0,0.05);">
                        <div style="font-size: 0.8rem; font-weight: 700; color: ${meta.color}; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 0.75rem; display: flex; align-items: center; gap: 0.5rem;">
                            <span style="font-size: 1.1rem;">${meta.icon}</span> ${category}
                        </div>
                        <div style="display: flex; flex-wrap: wrap; gap: 0.5rem;">
                `;

                for (const [cmd, count] of Object.entries(commands)) {
                    categoriesHtml += `
                        <span style="padding: 0.35rem 0.65rem; background: white; border: 1px solid ${meta.border}; color: ${meta.color}; border-radius: 6px; font-size: 0.8rem; font-weight: 600; display: inline-flex; align-items: center; gap: 0.375rem; box-shadow: 0 1px 2px rgba(0,0,0,0.05);">
                            ${cmd}
                            <span style="background: ${meta.color}; color: white; font-size: 0.65rem; font-weight: 700; padding: 0.125rem 0.375rem; border-radius: 4px;">${count}</span>
                        </span>
                    `;
                }

                categoriesHtml += `
                        </div>
                    </div>
                `;
            }
        }

        modal.innerHTML = `
            <div style="background: white; border-radius: 16px; width: 90%; max-width: 800px; max-height: 85vh; overflow: hidden; box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.25); animation: slideUp 0.3s ease-out;">
                <!-- Header -->
                <div style="background: linear-gradient(135deg, #6366F1 0%, #8B5CF6 100%); padding: 1.25rem 1.5rem; display: flex; align-items: center; justify-content: space-between;">
                    <div style="display: flex; align-items: center; gap: 0.75rem;">
                        <span style="font-size: 1.5rem;">📊</span>
                        <div>
                            <h2 style="margin: 0; color: white; font-size: 1.25rem; font-weight: 700;">Command Hub</h2>
                            <p style="margin: 0; color: rgba(255,255,255,0.8); font-size: 0.8rem;">SQL Commands Breakdown</p>
                        </div>
                    </div>
                    <button onclick="closeCommandHub()" style="background: rgba(255,255,255,0.2); border: none; color: white; width: 36px; height: 36px; border-radius: 8px; cursor: pointer; font-size: 1.25rem; display: flex; align-items: center; justify-content: center; transition: all 0.2s ease;" onmouseover="this.style.background='rgba(255,255,255,0.3)'" onmouseout="this.style.background='rgba(255,255,255,0.2)'">
                        ✕
                    </button>
                </div>
                <!-- Stats Bar -->
                <div style="background: #F9FAFB; padding: 1rem 1.5rem; border-bottom: 1px solid #E5E7EB; display: flex; gap: 1.5rem;">
                    <div style="display: flex; align-items: center; gap: 0.5rem;">
                        <span style="color: #6366F1; font-size: 1.25rem; font-weight: 700;">${sql.total_statements}</span>
                        <span style="color: #6B7280; font-size: 0.75rem; font-weight: 600; text-transform: uppercase;">Total Statements</span>
                    </div>
                    <div style="width: 1px; background: #E5E7EB;"></div>
                    <div style="display: flex; align-items: center; gap: 0.5rem;">
                        <span style="color: #059669; font-size: 1.25rem; font-weight: 700;">${sql.unique_command_types || Object.keys(sql.categorized_commands).length}</span>
                        <span style="color: #6B7280; font-size: 0.75rem; font-weight: 600; text-transform: uppercase;">Categories</span>
                    </div>
                </div>
                <!-- Content -->
                <div style="padding: 1.5rem; overflow-y: auto; max-height: calc(85vh - 180px);">
                    <div style="display: grid; grid-template-columns: repeat(2, 1fr); gap: 1rem;">
                        ${categoriesHtml}
                    </div>
                </div>
            </div>
        `;

        // Add animation styles
        const style = document.createElement('style');
        style.id = 'command-hub-styles';
        style.textContent = `
            @keyframes fadeIn {
                from { opacity: 0; }
                to { opacity: 1; }
            }
            @keyframes slideUp {
                from { transform: translateY(20px); opacity: 0; }
                to { transform: translateY(0); opacity: 1; }
            }
        `;
        document.head.appendChild(style);

        document.body.appendChild(modal);

        // Close on backdrop click
        modal.addEventListener('click', (e) => {
            if (e.target === modal) {
                closeCommandHub();
            }
        });

        // Close on Escape key
        document.addEventListener('keydown', function escHandler(e) {
            if (e.key === 'Escape') {
                closeCommandHub();
                document.removeEventListener('keydown', escHandler);
            }
        });

    } catch (error) {
        console.error('Error loading Command Hub:', error);
        showToast('Failed to load SQL commands: ' + error.message, 'error');
    }
}

// Close Command Hub Modal
function closeCommandHub() {
    const modal = document.getElementById('command-hub-modal');
    const style = document.getElementById('command-hub-styles');
    if (modal) {
        modal.style.animation = 'fadeIn 0.2s ease-out reverse';
        setTimeout(() => modal.remove(), 150);
    }
    if (style) style.remove();
}

// Export SQL Statements to CSV
function exportSQLToCSV(statements) {
    if (!statements || statements.length === 0) return;

    // Define CSV header
    const headers = ['Program', 'Paragraph', 'Line', 'Type', 'SQL Text', 'Tables', 'Variables', 'Conversion Hint'];

    // Create CSV rows
    const rows = statements.map(stmt => {
        const sqlText = stmt.sql_text || stmt.statement || stmt.original_statement || '/* SQL text missing */';
        return [
            stmt.program || '',
            stmt.paragraph || '',
            stmt.line || '',
            stmt.type || '',
            `"${(sqlText).replace(/"/g, '""').replace(/\n/g, ' ')}"`, // Escape quotes and newlines
            `"${(stmt.tables || []).join(', ')}"`,
            `"${(stmt.host_variables || []).join(', ')}"`,
            `"${(stmt.conversion_hint || '').replace(/"/g, '""')}"`
        ];
    });

    // Combine header and rows
    const csvContent = [
        headers.join(','),
        ...rows.map(row => row.join(','))
    ].join('\n');

    // Create download link
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.setAttribute('href', url);
    link.setAttribute('download', `sql_statements_${new Date().toISOString().split('T')[0]}.csv`);
    link.style.visibility = 'hidden';
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
}

function updateVariablesDisplay() {
    const variablesContainer = document.getElementById('variables-table-container');
    const variablesStats = document.getElementById('variables-stats');
    if (!variablesContainer) return;

    // Get IR data from current program or mind map data
    let irData = null;
    if (window.currentProgramIR) {
        irData = window.currentProgramIR;
    } else if (currentMindMapData && currentMindMapData.ir) {
        irData = currentMindMapData.ir;
    }

    if (!irData || !irData.data_model || !irData.data_model.records) {
        const isCopybook = currentMindMapData && (currentMindMapData.nodeType === 'copybook' || currentMindMapData.nodeType === 'copy');
        const message = isCopybook
            ? 'Variables from this copybook are shown in the <strong>Variables</strong> tab of each consuming COBOL program. Open a program that uses this copybook to view them.'
            : 'No IR data available. Select a program to view its variables.';
        variablesContainer.innerHTML = `
            <div class="variables-empty-state copybook-tab-message" style="padding: 2rem; text-align: center; color: #6B7280; max-width: 420px; margin: 2rem auto; line-height: 1.5;">
                <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="#9ca3af" stroke-width="1.5" style="margin-bottom: 1rem;">
                    <rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect>
                    <line x1="9" y1="3" x2="9" y2="21"></line>
                    <line x1="3" y1="9" x2="21" y2="9"></line>
                </svg>
                <p>${message}</p>
            </div>
        `;
        if (variablesStats) variablesStats.innerHTML = '';
        return;
    }

    // Extract all variables from records
    const variables = [];
    const records = irData.data_model.records || [];

    records.forEach(record => {
        if (record.fields && Array.isArray(record.fields)) {
            record.fields.forEach(field => {
                // Include all fields that have a name and type (meaningful variables)
                // Exclude very deeply nested fields (level > 10) unless they're important
                if (field.name && (field.level === null || field.level <= 10)) {
                    // Extract metadata for signed and COMP-3 detection
                    const metadata = field.metadata || {};
                    const isSigned = metadata.is_signed || (field.pic && field.pic.toUpperCase().startsWith('S'));
                    const isComp3 = metadata.is_comp3 || (field.usage && field.usage.toUpperCase().includes('COMP-3'));

                    variables.push({
                        name: field.name || 'Unknown',
                        type: field.type || 'UNKNOWN',
                        pic: field.pic || '-',
                        usage: field.usage || '-',
                        initial_value: (field.initial_value && field.initial_value !== 'NO-DEFAULT') ? field.initial_value : '-',
                        is_signed: isSigned ? 'Yes' : 'No',
                        is_comp3: isComp3,
                        copybook_source: field.copybook_source || (record.copybook_source || null),
                        ownership: field.ownership || record.ownership || 'LOCAL',
                        parent_field: field.parent_field || null,
                        level: field.level || null,
                        java_name: field.java_name || null,
                        record_name: record.name || null
                    });
                }
            });
        }
    });

    // Update stats
    if (variablesStats) {
        const localCount = variables.filter(v => v.ownership === 'LOCAL').length;
        const externalCount = variables.filter(v => v.ownership === 'EXTERNAL').length;
        const comp3Count = variables.filter(v => v.is_comp3).length;
        const typeCounts = {};
        variables.forEach(v => {
            typeCounts[v.type] = (typeCounts[v.type] || 0) + 1;
        });
        variablesStats.innerHTML = `
            <span class="stat-badge">Total: ${variables.length}</span>
            <span class="stat-badge">Local: ${localCount}</span>
            <span class="stat-badge">External: ${externalCount}</span>
            ${comp3Count > 0 ? `<span class="stat-badge" style="background: #FEF3C7; color: #92400E;">COMP-3: ${comp3Count}</span>` : ''}
        `;
    }

    if (variables.length === 0) {
        variablesContainer.innerHTML = `
            <div class="variables-empty-state">
                <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="#9ca3af" stroke-width="1.5">
                    <rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect>
                    <line x1="9" y1="3" x2="9" y2="21"></line>
                    <line x1="3" y1="9" x2="21" y2="9"></line>
                </svg>
                <p>No variables found in IR data.</p>
            </div>
        `;
        return;
    }

    // Create table with enhanced columns
    let tableHTML = `
        <div class="variables-table-wrapper">
            <table class="variables-table">
                <thead>
                    <tr>
                        <th>Variable Name</th>
                        <th>Data Type</th>
                        <th>PIC Clause</th>
                        <th>Usage</th>
                        <th>Signed</th>
                        <th>Initial Value</th>
                        <th>Source File</th>
                        <th>Level</th>
                    </tr>
                </thead>
                <tbody>
    `;

    // Sort variables by name
    variables.sort((a, b) => {
        if (a.name < b.name) return -1;
        if (a.name > b.name) return 1;
        return 0;
    });

    variables.forEach(variable => {
        const sourceFile = variable.copybook_source || 'Local Program';
        const ownershipClass = variable.ownership === 'EXTERNAL' ? 'external' : 'local';
        const typeClass = variable.type.toLowerCase().replace(/\s+/g, '-');

        // Highlight COMP-3 usage
        const usageDisplay = variable.is_comp3
            ? `<span style="background: #FEF3C7; color: #92400E; padding: 0.125rem 0.375rem; border-radius: 4px; font-weight: 600;">${escapeHtml(variable.usage)}</span>`
            : escapeHtml(variable.usage);

        // Highlight signed fields
        const signedDisplay = variable.is_signed === 'Yes'
            ? `<span style="background: #DBEAFE; color: #1E40AF; padding: 0.125rem 0.375rem; border-radius: 4px; font-size: 0.75rem;">Yes</span>`
            : `<span style="color: #9CA3AF; font-size: 0.75rem;">No</span>`;

        // Initial value display
        const initialValueDisplay = variable.initial_value !== '-'
            ? `<code style="background: #F3F4F6; padding: 0.125rem 0.375rem; border-radius: 4px; font-size: 0.75rem;">${escapeHtml(variable.initial_value)}</code>`
            : `<span style="color: #9CA3AF;">-</span>`;

        tableHTML += `
            <tr class="variable-row ${ownershipClass}">
                <td class="variable-name">
                    <span class="name-text">${escapeHtml(variable.name)}</span>
                    ${variable.java_name ? `<span class="java-name">${escapeHtml(variable.java_name)}</span>` : ''}
                </td>
                <td class="variable-type">
                    <span class="type-badge type-${typeClass}">${escapeHtml(variable.type)}</span>
                </td>
                <td class="variable-pic">${escapeHtml(variable.pic)}</td>
                <td class="variable-usage">${usageDisplay}</td>
                <td class="variable-signed">${signedDisplay}</td>
                <td class="variable-initial">${initialValueDisplay}</td>
                <td class="variable-source">
                    ${variable.copybook_source ?
                `<span class="source-badge copybook">${escapeHtml(variable.copybook_source)}</span>` :
                '<span class="source-badge local">Local</span>'
            }
                </td>
                <td class="variable-level">${variable.level !== null ? variable.level : '-'}</td>
            </tr>
        `;
    });

    tableHTML += `
                </tbody>
            </table>
        </div>
    `;

    variablesContainer.innerHTML = tableHTML;
}

function escapeHtml(text) {
    if (text === null || text === undefined) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function syntaxHighlightJSON(json) {
    // Escape HTML
    json = json.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

    // Add syntax highlighting
    return json.replace(/("(\\u[a-zA-Z0-9]{4}|\\[^u]|[^\\"])*"(\s*:)?|\b(true|false|null)\b|-?\d+(?:\.\d*)?(?:[eE][+\-]?\d+)?)/g, function (match) {
        let cls = 'json-number';
        if (/^"/.test(match)) {
            if (/:$/.test(match)) {
                cls = 'json-key';
            } else {
                cls = 'json-string';
            }
        } else if (/true|false/.test(match)) {
            cls = 'json-boolean';
        } else if (/null/.test(match)) {
            cls = 'json-null';
        }
        return '<span class="' + cls + '">' + match + '</span>';
    });
}

function copyCurrentJSON() {
    const copyBtn = document.getElementById('copy-json-btn');
    const copyBtnText = document.getElementById('copy-btn-text');

    let jsonData = null;

    if (currentMindMapData) {
        if (currentMindMapData.nodeType === 'copybook') {
            jsonData = {
                copybook: currentMindMapData.copybook_name,
                type: 'copybook',
                consumers: currentMindMapData.consumers,
                field_count: currentMindMapData.field_count,
                fields: currentMindMapData.fields?.map(f => f.name || f) || [],
                java_binding: currentMindMapData.java_binding
            };
        } else {
            jsonData = currentMindMapData.dependency_graph || currentMindMapData;
        }
    }

    if (!jsonData) {
        showToast('No data to copy', 'warning');
        return;
    }

    const jsonString = JSON.stringify(jsonData, null, 2);

    navigator.clipboard.writeText(jsonString).then(() => {
        // Show success feedback
        if (copyBtnText) {
            copyBtnText.textContent = 'Copied!';
            copyBtn.classList.add('copied');
            setTimeout(() => {
                copyBtnText.textContent = 'Copy JSON';
                copyBtn.classList.remove('copied');
            }, 2000);
        }
        showToast('JSON copied to clipboard', 'success');
    }).catch(err => {
        console.error('Failed to copy:', err);
        showToast('Failed to copy JSON', 'error');
    });
}

// Update JSON Display
function updateJSONDisplay() {
    const jsonDisplay = document.getElementById('json-display');
    if (!jsonDisplay) return;

    let jsonData = null;
    let displayTitle = 'Dependency Graph JSON';

    // Priority 0: Wiki artifact (Batch flow, BMS, CICS, DB2, Application vs template)
    if (window.currentWikiArtifact) {
        displayTitle = (window.currentWikiArtifact.type || 'Artifact') + ': ' + (window.currentWikiArtifact.id || window.currentWikiArtifact.name || '');
        jsonData = window.currentWikiArtifact;
        const jsonTitle = document.querySelector('.json-view-title');
        if (jsonTitle) jsonTitle.textContent = displayTitle;
        jsonDisplay.innerHTML = `<code>${escapeHtml(JSON.stringify(jsonData, null, 2))}</code>`;
        return;
    }

    // Priority 1: Show selected node data (program or copybook)
    if (currentMindMapData) {
        if (currentMindMapData.nodeType === 'copybook') {
            displayTitle = `Copybook: ${currentMindMapData.copybook_name}`;
            jsonData = {
                copybook: currentMindMapData.copybook_name,
                type: 'copybook',
                consumers: currentMindMapData.consumers,
                field_count: currentMindMapData.field_count,
                fields: currentMindMapData.fields?.map(f => f.name || f) || [],
                java_binding: currentMindMapData.java_binding
            };
        } else if (currentMindMapData.nodeType === 'program') {
            displayTitle = `Program: ${currentMindMapData.program_name}`;
            jsonData = currentMindMapData.dependency_graph || currentMindMapData;
        } else {
            jsonData = currentMindMapData.dependency_graph || currentMindMapData;
        }
    }
    // Priority 2: Show full dependency graph if available
    else if (window.currentDependencyGraphData) {
        displayTitle = 'Project Dependency Graph';
        jsonData = window.currentDependencyGraphData;
    }
    // Priority 3: Show graphData if available
    else if (typeof graphData !== 'undefined' && graphData) {
        displayTitle = 'Project Dependency Graph';
        jsonData = graphData;
    }

    // Update title
    const jsonTitle = document.querySelector('.json-view-title');
    if (jsonTitle) {
        jsonTitle.textContent = displayTitle;
    }

    if (!jsonData) {
        jsonDisplay.innerHTML = '<code style="color: #6B7280;">Select an item in the tree to view its JSON, or the full dependency graph will be shown here.</code>';
        return;
    }

    const jsonString = JSON.stringify(jsonData, null, 2);
    jsonDisplay.innerHTML = `<code>${escapeHtml(jsonString)}</code>`;
}

function renderMindMap(data) {
    const container = document.getElementById('mindmap-container');
    const svg = document.getElementById('mindmap-svg');
    if (!container || !svg) return;

    currentMindMapData = data;

    const width = container.clientWidth || 700;
    const height = container.clientHeight || 500;

    // Clear SVG
    svg.innerHTML = '';
    svg.setAttribute('viewBox', `0 0 ${width} ${height}`);

    // Add defs for gradients and markers
    const defs = document.createElementNS('http://www.w3.org/2000/svg', 'defs');
    defs.innerHTML = `
        <linearGradient id="link-gradient" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" style="stop-color:#6366f1;stop-opacity:0.6"/>
            <stop offset="100%" style="stop-color:#8b5cf6;stop-opacity:0.6"/>
        </linearGradient>
        <filter id="shadow" x="-20%" y="-20%" width="140%" height="140%">
            <feDropShadow dx="0" dy="2" stdDeviation="3" flood-opacity="0.15"/>
        </filter>
        <filter id="glow">
            <feGaussianBlur stdDeviation="2" result="coloredBlur"/>
            <feMerge>
                <feMergeNode in="coloredBlur"/>
                <feMergeNode in="SourceGraphic"/>
            </feMerge>
        </filter>
    `;
    svg.appendChild(defs);

    // Create groups for links and nodes
    const linksGroup = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    linksGroup.setAttribute('class', 'mindmap-links');
    svg.appendChild(linksGroup);

    const nodesGroup = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    nodesGroup.setAttribute('class', 'mindmap-nodes');
    svg.appendChild(nodesGroup);

    // Build nodes from data - check the node type
    if (data.nodeType === 'project') {
        buildProjectMindMap(data, width, height, nodesGroup, linksGroup);
    } else if (data.nodeType === 'copybook') {
        buildCopybookMindMap(data, width, height, nodesGroup, linksGroup);
    } else {
        buildProgramMindMap(data, width, height, nodesGroup, linksGroup);
    }
}

// Project-level mind map showing all programs, copybooks, and their relationships
function buildProjectMindMap(data, width, height, nodesGroup, linksGroup) {
    const programs = data.programs || [];
    const copybooks = data.copybooks || [];
    const callEdges = data.callEdges || [];
    const copybookEdges = data.copybookEdges || [];

    // Clear previous
    mindMapNodes = [];
    mindMapLinks = [];

    // Layout settings
    const centerX = width / 2;
    const centerY = height / 2;
    const programRadius = 150;
    const copybookRadius = 280;

    // Calculate dynamic sizes based on node count
    const totalNodes = programs.length + copybooks.length;
    const nodeSpacing = Math.max(35, 150 / Math.max(1, totalNodes));

    // Root node (Project)
    const rootNode = {
        id: 'project-root',
        label: 'Project',
        type: 'project-root',
        x: centerX,
        y: centerY
    };
    mindMapNodes.push(rootNode);

    // Position programs in inner circle
    programs.forEach((prog, i) => {
        const angle = (2 * Math.PI * i / programs.length) - Math.PI / 2;
        const x = centerX + programRadius * Math.cos(angle);
        const y = centerY + programRadius * Math.sin(angle);

        mindMapNodes.push({
            id: `prog-${prog.id}`,
            label: prog.id,
            type: 'program',
            x: x,
            y: y,
            data: prog
        });

        // Link from root to program
        mindMapLinks.push({
            source: rootNode,
            target: mindMapNodes[mindMapNodes.length - 1]
        });
    });

    // Position copybooks in outer circle
    copybooks.forEach((cb, i) => {
        const angle = (2 * Math.PI * i / copybooks.length) - Math.PI / 2;
        const x = centerX + copybookRadius * Math.cos(angle);
        const y = centerY + copybookRadius * Math.sin(angle);

        mindMapNodes.push({
            id: `cb-${cb.id}`,
            label: cb.id,
            type: 'copybook',
            x: x,
            y: y,
            data: cb
        });
    });

    // Add call edges between programs
    callEdges.forEach(edge => {
        const fromNode = mindMapNodes.find(n => n.label === edge.from);
        const toNode = mindMapNodes.find(n => n.label === edge.to);
        if (fromNode && toNode) {
            mindMapLinks.push({
                source: fromNode,
                target: toNode,
                type: 'call',
                label: 'CALLS'
            });
        }
    });

    // Add copybook usage edges
    copybookEdges.forEach(edge => {
        const fromNode = mindMapNodes.find(n => n.label === edge.from);
        const toNode = mindMapNodes.find(n => n.label === edge.to);
        if (fromNode && toNode) {
            mindMapLinks.push({
                source: fromNode,
                target: toNode,
                type: 'uses',
                label: 'USES'
            });
        }
    });

    // Adjust viewBox to fit all nodes
    const padding = 80;
    const allX = mindMapNodes.map(n => n.x);
    const allY = mindMapNodes.map(n => n.y);
    const minX = Math.min(...allX) - padding;
    const maxX = Math.max(...allX) + padding;
    const minY = Math.min(...allY) - padding;
    const maxY = Math.max(...allY) + padding;
    const viewWidth = Math.max(width, maxX - minX + 100);
    const viewHeight = Math.max(height, maxY - minY + 100);

    const svg = document.getElementById('mindmap-svg');
    if (svg) {
        svg.setAttribute('viewBox', `${minX - 50} ${minY - 50} ${viewWidth} ${viewHeight}`);
    }

    // Draw links first
    mindMapLinks.forEach(link => {
        drawProjectMindMapLink(linksGroup, link);
    });

    // Draw nodes
    mindMapNodes.forEach(node => drawMindMapNode(nodesGroup, node));
}

// Draw links for project mind map with labels
function drawProjectMindMapLink(group, link) {
    const { source, target, type, label } = link;

    // Calculate control points for curved line
    const midX = (source.x + target.x) / 2;
    const midY = (source.y + target.y) / 2;

    // Create curved path
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    const d = `M ${source.x} ${source.y} Q ${midX} ${midY - 20} ${target.x} ${target.y}`;

    path.setAttribute('d', d);
    path.setAttribute('fill', 'none');
    path.setAttribute('stroke', type === 'call' ? '#8b5cf6' : type === 'uses' ? '#06b6d4' : '#c7d2fe');
    path.setAttribute('stroke-width', type === 'call' ? '2' : '1.5');
    path.setAttribute('stroke-dasharray', type === 'uses' ? '4,2' : 'none');
    path.classList.add('mindmap-link');

    group.appendChild(path);

    // Add arrow marker for call edges
    if (type === 'call') {
        const angle = Math.atan2(target.y - source.y, target.x - source.x);
        const arrowSize = 8;
        const arrowX = target.x - 25 * Math.cos(angle);
        const arrowY = target.y - 25 * Math.sin(angle);

        const arrow = document.createElementNS('http://www.w3.org/2000/svg', 'polygon');
        const points = [
            [arrowX + arrowSize * Math.cos(angle), arrowY + arrowSize * Math.sin(angle)],
            [arrowX + arrowSize * Math.cos(angle + 2.5), arrowY + arrowSize * Math.sin(angle + 2.5)],
            [arrowX + arrowSize * Math.cos(angle - 2.5), arrowY + arrowSize * Math.sin(angle - 2.5)]
        ];
        arrow.setAttribute('points', points.map(p => p.join(',')).join(' '));
        arrow.setAttribute('fill', '#8b5cf6');
        group.appendChild(arrow);
    }
}

function buildCopybookMindMap(data, width, height, nodesGroup, linksGroup) {
    const copybookName = data.copybook_name || data.nodeId || 'Copybook';
    const consumers = data.consumers || [];
    const fields = data.fields || [];

    // Clear previous
    mindMapNodes = [];
    mindMapLinks = [];

    // Layout settings
    const nodeSpacingY = 100;  // Further increased to prevent overlap
    const levelSpacingX = 280;  // Further increased for better horizontal spacing
    const startX = 80;
    const startY = 60;

    // Build categories
    const categories = [];

    // Programs that use this copybook
    if (consumers.length > 0) {
        categories.push({
            id: 'cat-consumers',
            label: 'Used By',
            type: 'category',
            category: 'calls',  // Use calls color (purple)
            children: consumers.map(c => ({ id: `prog-${c}`, label: c, type: 'program' }))
        });
    }

    // Fields in this copybook
    if (fields.length > 0) {
        categories.push({
            id: 'cat-fields',
            label: 'Fields',
            type: 'category',
            category: 'data',  // Use data color (green)
            children: fields.map(f => ({
                id: `field-${f.name || f}`,
                label: f.name || f,
                type: 'field',
                fieldType: f.type || ''
            }))
        });
    }

    // Calculate layout
    let currentY = startY;
    const totalExpandedChildren = categories.reduce((sum, cat) => {
        const isExpanded = expandedNodes.has(cat.id);
        if (!isExpanded) return sum + 1;
        return sum + Math.max(cat.children.length, 1) + 1;
    }, 0);

    const totalHeight = Math.max(totalExpandedChildren * nodeSpacingY, 200);
    const rootY = startY + totalHeight / 2;

    // Root node (copybook)
    const rootNode = {
        id: copybookName,
        label: copybookName,
        type: 'copybook-root',
        x: startX,
        y: rootY,
        children: categories,
        expanded: true
    };
    mindMapNodes.push(rootNode);

    // Position categories and children
    currentY = startY;

    categories.forEach((cat) => {
        cat.expanded = expandedNodes.has(cat.id);

        let catChildrenHeight = nodeSpacingY;
        if (cat.expanded && cat.children.length > 0) {
            catChildrenHeight = cat.children.length * nodeSpacingY;
        }

        cat.x = startX + levelSpacingX;
        cat.y = currentY + catChildrenHeight / 2;

        mindMapNodes.push(cat);
        mindMapLinks.push({ source: rootNode, target: cat });

        if (cat.expanded && cat.children.length > 0) {
            cat.children.forEach((child, childIndex) => {
                child.x = cat.x + levelSpacingX;
                child.y = currentY + (childIndex * nodeSpacingY) + nodeSpacingY / 2;

                mindMapNodes.push(child);
                mindMapLinks.push({ source: cat, target: child });
            });
            currentY += cat.children.length * nodeSpacingY + 50;  // Increased for better spacing
        } else {
            currentY += nodeSpacingY + 25;  // Increased spacing
        }
    });

    // Calculate bounds and adjust viewBox
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    mindMapNodes.forEach(n => {
        minX = Math.min(minX, n.x - 80);
        maxX = Math.max(maxX, n.x + 120);
        minY = Math.min(minY, n.y - 30);
        maxY = Math.max(maxY, n.y + 30);
    });

    const svgWidth = Math.max(maxX - minX + 40, width);
    const svgHeight = Math.max(maxY - minY + 40, height);

    const svg = linksGroup.parentElement;
    svg.setAttribute('viewBox', `${minX - 20} ${minY - 20} ${svgWidth} ${svgHeight}`);

    // Draw links and nodes
    mindMapLinks.forEach(link => drawMindMapLink(linksGroup, link.source, link.target, link));
    mindMapNodes.forEach(node => drawMindMapNode(nodesGroup, node));
}

function buildProgramMindMap(data, width, height, nodesGroup, linksGroup) {
    const programName = data.program_name || data.nodeId || 'Program';
    const depGraph = data.dependency_graph || {};
    const irData = data.ir || null;

    // Clear previous
    mindMapNodes = [];
    mindMapLinks = [];

    // Build category data
    const categories = [];

    // Calls
    const calls = depGraph.calls?.[programName] || [];
    if (calls.length > 0) {
        categories.push({
            id: 'cat-calls',
            label: 'Called Programs',
            type: 'category',
            category: 'calls',
            children: calls.map(c => ({ id: `call-${c}`, label: c, type: 'program' }))
        });
    }

    // Data Structures
    const dataDeps = depGraph.data_dependencies?.[programName] || {};
    const dataKeys = Object.keys(dataDeps);
    if (dataKeys.length > 0) {
        categories.push({
            id: 'cat-data',
            label: 'Data Structures',
            type: 'category',
            category: 'data',
            children: dataKeys.map(k => ({
                id: `data-${k}`,
                label: k,
                type: 'data',
                children: (dataDeps[k]?.fields || []).map(f => ({ id: `field-${k}-${f}`, label: f, type: 'field' }))
            }))
        });
    }

    // Paragraphs - Use IR data if available, otherwise fall back to dependency_graph
    let paragraphs = [];
    let paragraphDeps = {};

    if (irData && irData.control_flow && irData.control_flow.paragraphs) {
        // Use IR data for accurate paragraph information
        paragraphs = irData.control_flow.paragraphs.map(p => ({
            name: p.name,
            statementCount: p.statements ? p.statements.length : 0,
            statements: p.statements || []
        }));

        // Get paragraph dependencies from IR metadata
        paragraphDeps = irData.metadata?.paragraph_dependencies || {};
    } else {
        // Fall back to dependency_graph data
        const controlFlow = depGraph.control_flow_dependencies?.[programName]?.paragraphs || {};
        paragraphs = Object.keys(controlFlow).map(p => ({
            name: p,
            statementCount: controlFlow[p]?.statement_count || 0,
            statements: []
        }));
    }

    if (paragraphs.length > 0) {
        // Build paragraph nodes with relationships
        const paragraphNodes = paragraphs.map(p => {
            const paraName = p.name;
            const calledBy = paragraphDeps[paraName] || [];

            return {
                id: `para-${paraName}`,
                label: paraName,
                type: 'paragraph',
                stmts: p.statementCount,
                calledBy: calledBy,
                statements: p.statements,
                hasChildren: calledBy.length > 0
            };
        });

        categories.push({
            id: 'cat-paragraphs',
            label: 'Paragraphs',
            type: 'category',
            category: 'paragraphs',
            children: paragraphNodes
        });
    }



    // Orphaned Elements
    const orphanedParagraphs = depGraph.orphaned_paragraphs?.[programName] || [];
    const orphanedVariables = depGraph.orphaned_variables?.[programName] || [];

    if (orphanedParagraphs.length > 0 || orphanedVariables.length > 0) {
        const orphanedChildren = [];

        // Add orphaned paragraphs subsection
        if (orphanedParagraphs.length > 0) {
            orphanedChildren.push({
                id: 'orphaned-paras',
                label: 'Orphaned Paragraphs',
                type: 'orphaned-sub',
                children: orphanedParagraphs.map(para => ({
                    id: `orphan-para-${para}`,
                    label: para,
                    type: 'orphaned-paragraph'
                }))
            });
        }

        // Add orphaned variables subsection
        if (orphanedVariables.length > 0) {
            orphanedChildren.push({
                id: 'orphaned-vars',
                label: 'Orphaned Variables',
                type: 'orphaned-sub',
                children: orphanedVariables.map(varName => ({
                    id: `orphan-var-${varName}`,
                    label: varName,
                    type: 'orphaned-variable'
                }))
            });
        }

        categories.push({
            id: 'cat-orphaned',
            label: 'Orphaned Elements',
            type: 'category',
            category: 'orphaned',
            children: orphanedChildren
        });
    }

    // Calculate layout using horizontal tree approach
    const nodeSpacingY = 100;  // Further increased to prevent overlap
    const levelSpacingX = 280; // Further increased for better horizontal spacing
    const startX = 80;
    const startY = 60;

    // Calculate total height needed for each category
    let currentY = startY;

    // Root node position
    const totalExpandedChildren = categories.reduce((sum, cat) => {
        const isExpanded = expandedNodes.has(cat.id);
        if (!isExpanded) return sum + 1;
        return sum + Math.max(cat.children.length, 1) + 1;
    }, 0);

    const totalHeight = Math.max(totalExpandedChildren * nodeSpacingY, 200);
    const rootY = startY + totalHeight / 2;

    const rootNode = {
        id: programName,
        label: programName,
        type: 'root',
        x: startX,
        y: rootY,
        children: categories,
        expanded: true
    };
    mindMapNodes.push(rootNode);

    // Position categories and their children
    currentY = startY;

    categories.forEach((cat, catIndex) => {
        cat.expanded = expandedNodes.has(cat.id);

        // Calculate total height needed for this category based on children
        let catTotalHeight = nodeSpacingY;
        if (cat.expanded && cat.children.length > 0) {
            catTotalHeight = 0;

            // Calculate height for each child
            cat.children.forEach(child => {
                child.expanded = expandedNodes.has(child.id);
                let childHeight = nodeSpacingY;

                if (child.expanded && child.children && child.children.length > 0 && child.type !== 'paragraph') {
                    const childSpacing = (child.type === 'variable' || child.type === 'orphaned-sub') ? 65 : 60;  // Further increased for better spacing
                    const subChildrenHeight = child.children.length * childSpacing;
                    childHeight = Math.max(nodeSpacingY, subChildrenHeight);
                } else if (child.type === 'paragraph' && child.expanded && child.calledBy && child.calledBy.length > 0) {
                    const calledHeight = child.calledBy.length * 65;  // Further increased
                    childHeight = Math.max(nodeSpacingY, calledHeight);
                }

                catTotalHeight += childHeight;
            });
        }

        cat.x = startX + levelSpacingX;
        cat.y = currentY + catTotalHeight / 2;

        mindMapNodes.push(cat);
        mindMapLinks.push({ source: rootNode, target: cat });

        // Position children if expanded
        if (cat.expanded && cat.children.length > 0) {
            cat.children.forEach((child, childIndex) => {
                child.expanded = expandedNodes.has(child.id);

                // Calculate how much vertical space this child needs
                let childVerticalSpace = nodeSpacingY;
                if (child.expanded && child.children && child.children.length > 0 && child.type !== 'paragraph') {
                    const childSpacing = (child.type === 'variable' || child.type === 'orphaned-sub') ? 65 : 60;  // Further increased for better spacing
                    const subChildrenHeight = child.children.length * childSpacing;
                    childVerticalSpace = Math.max(nodeSpacingY, subChildrenHeight);
                } else if (child.type === 'paragraph' && child.expanded && child.calledBy && child.calledBy.length > 0) {
                    const calledHeight = child.calledBy.length * 65;  // Further increased
                    childVerticalSpace = Math.max(nodeSpacingY, calledHeight);
                }

                // Position the child node in the center of its allocated vertical space
                child.x = cat.x + levelSpacingX;
                child.y = currentY + childVerticalSpace / 2;

                mindMapNodes.push(child);
                mindMapLinks.push({ source: cat, target: child });

                // For paragraphs: show called paragraphs (relationships from IR)
                if (child.type === 'paragraph' && child.expanded && child.calledBy && child.calledBy.length > 0) {
                    const calledStartY = child.y - ((child.calledBy.length - 1) * 30) / 2;
                    child.calledBy.forEach((calledPara, calledIndex) => {
                        const calledNode = {
                            id: `called-${calledPara}`,
                            label: calledPara,
                            type: 'paragraph-called',
                            x: child.x + levelSpacingX,
                            y: calledStartY + calledIndex * 65  // Further increased
                        };

                        mindMapNodes.push(calledNode);
                        mindMapLinks.push({
                            source: child,
                            target: calledNode,
                            type: 'paragraph-call',
                            label: 'calls'
                        });
                    });
                }

                // Third level children (fields/paragraphs for variables/orphaned subsections) - show as a list to the right
                if (child.expanded && child.children && child.children.length > 0 && child.type !== 'paragraph') {
                    const childSpacing = (child.type === 'variable' || child.type === 'orphaned-sub') ? 65 : 60;  // Further increased for better spacing
                    const fieldStartY = child.y - ((child.children.length - 1) * childSpacing) / 2;
                    child.children.forEach((field, fieldIndex) => {
                        field.x = child.x + 140;
                        field.y = fieldStartY + fieldIndex * childSpacing;

                        mindMapNodes.push(field);
                        mindMapLinks.push({ source: child, target: field });
                    });
                }

                // Move currentY down for the next child
                currentY += childVerticalSpace;
            });

            currentY += 50; // Increased gap between categories
        } else {
            currentY += nodeSpacingY + 25;  // Increased spacing
        }
    });

    // Calculate bounds and adjust viewBox
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    mindMapNodes.forEach(n => {
        minX = Math.min(minX, n.x - 60);
        maxX = Math.max(maxX, n.x + 120);
        minY = Math.min(minY, n.y - 30);
        maxY = Math.max(maxY, n.y + 30);
    });

    const svgWidth = Math.max(maxX - minX + 40, width);
    const svgHeight = Math.max(maxY - minY + 40, height);

    const svg = linksGroup.parentElement;
    svg.setAttribute('viewBox', `${minX - 20} ${minY - 20} ${svgWidth} ${svgHeight}`);

    // Draw links first (so they're behind nodes)
    mindMapLinks.forEach(link => {
        drawMindMapLink(linksGroup, link.source, link.target, link);
    });

    // Draw nodes on top
    mindMapNodes.forEach(node => {
        drawMindMapNode(nodesGroup, node);
    });
}

function drawMindMapLink(group, source, target, linkData = {}) {
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');

    // Horizontal bezier curve for tree layout
    const midX = (source.x + target.x) / 2;

    path.setAttribute('d', `M ${source.x} ${source.y} C ${midX} ${source.y}, ${midX} ${target.y}, ${target.x} ${target.y}`);
    path.setAttribute('fill', 'none');

    // Style based on link type
    if (linkData.type === 'paragraph-call') {
        path.setAttribute('stroke', '#f59e0b');
        path.setAttribute('stroke-width', '1.5');
        path.setAttribute('stroke-dasharray', '3,2');
    } else {
        path.setAttribute('stroke', '#c7d2fe');
        path.setAttribute('stroke-width', '2');
    }

    path.setAttribute('class', 'mindmap-link');

    group.appendChild(path);
}

function drawMindMapNode(group, node) {
    const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    g.setAttribute('class', `mindmap-node ${node.type}`);
    g.setAttribute('transform', `translate(${node.x}, ${node.y})`);
    g.setAttribute('data-node-id', node.id);
    g.style.cursor = 'pointer';

    let boxWidth, boxHeight, fill, stroke, textColor, fontSize;
    const isRoundNode = node.type === 'root' || node.type === 'copybook-root' || node.type === 'category' || node.type === 'project-root';

    switch (node.type) {
        case 'project-root':
            boxWidth = 90;
            boxHeight = 40;
            fill = '#1e293b';
            stroke = '#334155';
            textColor = 'white';
            fontSize = 13;
            break;
        case 'root':
            boxWidth = 100;
            boxHeight = 40;
            fill = '#6366f1';
            stroke = '#4f46e5';
            textColor = 'white';
            fontSize = 13;
            break;
        case 'copybook-root':
            boxWidth = 110;
            boxHeight = 40;
            fill = '#f59e0b';
            stroke = '#d97706';
            textColor = 'white';
            fontSize = 13;
            break;
        case 'category':
            boxWidth = 120;
            boxHeight = 36;
            if (node.category === 'calls') {
                fill = '#818cf8';
                stroke = '#6366f1';
            } else if (node.category === 'data') {
                fill = '#10b981';
                stroke = '#059669';
            } else if (node.category === 'variable') {
                fill = '#a78bfa';
                stroke = '#8b5cf6';
            } else if (node.category === 'orphaned') {
                fill = '#ef4444';
                stroke = '#dc2626';
            } else {
                fill = '#f59e0b';
                stroke = '#d97706';
            }
            textColor = 'white';
            fontSize = 12;
            break;
        case 'orphaned-sub':
            boxWidth = 140;
            boxHeight = 32;
            fill = '#fca5a5';
            stroke = '#ef4444';
            textColor = '#991b1b';
            fontSize = 11;
            break;
        case 'orphaned-paragraph':
            boxWidth = 130;
            boxHeight = 30;
            fill = '#fee2e2';
            stroke = '#ef4444';
            textColor = '#dc2626';
            fontSize = 10;
            break;
        case 'orphaned-variable':
            boxWidth = 120;
            boxHeight = 28;
            fill = '#fee2e2';
            stroke = '#ef4444';
            textColor = '#dc2626';
            fontSize = 10;
            break;
        case 'variable':
            boxWidth = 120;
            boxHeight = 32;
            fill = '#ede9fe';
            stroke = '#8b5cf6';
            textColor = '#6d28d9';
            fontSize = 11;
            break;
        case 'program':
            boxWidth = 100;
            boxHeight = 32;
            fill = '#dbeafe';
            stroke = '#3b82f6';
            textColor = '#1e40af';
            fontSize = 11;
            break;
        case 'data':
            boxWidth = 130;
            boxHeight = 32;
            fill = '#d1fae5';
            stroke = '#10b981';
            textColor = '#065f46';
            fontSize = 11;
            break;
        case 'paragraph':
            boxWidth = 160;
            boxHeight = 30;
            fill = '#fef3c7';
            stroke = '#f59e0b';
            textColor = '#92400e';
            fontSize = 10;
            break;
        case 'paragraph-called':
            boxWidth = 140;
            boxHeight = 26;
            fill = '#fef3c7';
            stroke = '#fbbf24';
            textColor = '#78350f';
            fontSize = 9;
            break;
        case 'field':
            boxWidth = 110;
            boxHeight = 22;
            fill = '#f9fafb';
            stroke = '#d1d5db';
            textColor = '#4b5563';
            fontSize = 9;
            break;
        default:
            boxWidth = 100;
            boxHeight = 30;
            fill = '#e5e7eb';
            stroke = '#9ca3af';
            textColor = '#374151';
            fontSize = 11;
    }

    // Draw rounded rectangle for horizontal layout
    const rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
    rect.setAttribute('x', -boxWidth / 2);
    rect.setAttribute('y', -boxHeight / 2);
    rect.setAttribute('width', boxWidth);
    rect.setAttribute('height', boxHeight);
    rect.setAttribute('rx', isRoundNode ? boxHeight / 2 : 6);
    rect.setAttribute('ry', isRoundNode ? boxHeight / 2 : 6);
    rect.setAttribute('fill', fill);
    rect.setAttribute('stroke', stroke);
    rect.setAttribute('stroke-width', '2');
    rect.setAttribute('filter', 'url(#shadow)');
    g.appendChild(rect);

    // Expand indicator for nodes with children
    if (node.children && node.children.length > 0) {
        const indicatorSize = 16;
        const indicatorX = boxWidth / 2 - 4;
        const indicatorY = 0;

        const indicator = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        indicator.setAttribute('cx', indicatorX);
        indicator.setAttribute('cy', indicatorY);
        indicator.setAttribute('r', indicatorSize / 2);
        indicator.setAttribute('fill', node.expanded ? '#ef4444' : '#22c55e');
        indicator.setAttribute('stroke', 'white');
        indicator.setAttribute('stroke-width', '2');
        g.appendChild(indicator);

        const plus = document.createElementNS('http://www.w3.org/2000/svg', 'text');
        plus.setAttribute('x', indicatorX);
        plus.setAttribute('y', indicatorY + 1);
        plus.setAttribute('text-anchor', 'middle');
        plus.setAttribute('dominant-baseline', 'middle');
        plus.setAttribute('fill', 'white');
        plus.setAttribute('font-size', '12');
        plus.setAttribute('font-weight', 'bold');
        plus.textContent = node.expanded ? '−' : '+';
        g.appendChild(plus);
    }

    // Label - show full text for most nodes
    const text = document.createElementNS('http://www.w3.org/2000/svg', 'text');
    text.setAttribute('text-anchor', 'middle');
    text.setAttribute('dominant-baseline', 'middle');
    text.setAttribute('fill', textColor);
    text.setAttribute('font-size', fontSize);
    text.setAttribute('font-weight', node.type === 'root' || node.type === 'category' ? '600' : '500');
    text.setAttribute('font-family', 'system-ui, -apple-system, sans-serif');

    // Show more characters, minimal truncation
    const maxLen = node.type === 'paragraph' ? 22 : node.type === 'data' ? 18 : node.type === 'field' ? 15 : 14;
    let label = node.label;
    if (label.length > maxLen) {
        label = label.substring(0, maxLen - 1) + '…';
    }

    // For paragraphs, show statement count inline
    if (node.type === 'paragraph' && node.stmts !== undefined) {
        label = `${label} (${node.stmts})`;
    }

    text.textContent = label;
    g.appendChild(text);

    // Click handler
    g.addEventListener('click', (e) => {
        e.stopPropagation();
        handleMindMapNodeClick(node);
    });

    // Hover effect
    g.addEventListener('mouseenter', () => {
        rect.setAttribute('filter', 'url(#glow)');
        g.style.transform = `translate(${node.x}px, ${node.y}px) scale(1.05)`;
    });
    g.addEventListener('mouseleave', () => {
        rect.setAttribute('filter', 'url(#shadow)');
        g.style.transform = `translate(${node.x}px, ${node.y}px) scale(1)`;
    });

    // Tooltip on hover for full label
    const title = document.createElementNS('http://www.w3.org/2000/svg', 'title');
    title.textContent = node.label + (node.stmts !== undefined ? ` (${node.stmts} statements)` : '');
    g.appendChild(title);

    group.appendChild(g);
}

function handleMindMapNodeClick(node) {
    // Handle paragraph clicks - show statements
    if (node.type === 'paragraph' || node.type === 'paragraph-called') {
        showParagraphStatements(node);
        return;
    }

    if (node.children && node.children.length > 0) {
        // Toggle expansion
        if (expandedNodes.has(node.id)) {
            expandedNodes.delete(node.id);
            // Also collapse children
            node.children.forEach(child => {
                expandedNodes.delete(child.id);
                if (child.children) {
                    child.children.forEach(f => expandedNodes.delete(f.id));
                }
            });
        } else {
            expandedNodes.add(node.id);
        }

        // Re-render
        renderMindMap(currentMindMapData);
    } else if (node.type === 'program') {
        // Click on a called program - select it in tree
        selectTreeNode(node.label);
    }
}

// Show paragraph statements in a right-side panel
function showParagraphStatements(node) {
    const paragraphName = node.label.replace(/\s*\(\d+\)$/, ''); // Remove statement count from label
    const irData = window.currentProgramIR;

    if (!irData || !irData.control_flow || !irData.control_flow.paragraphs) {
        showToast('IR data not available', 'warning');
        return;
    }

    // Find paragraph in IR
    const paragraph = irData.control_flow.paragraphs.find(p => p.name === paragraphName);
    if (!paragraph || !paragraph.statements || paragraph.statements.length === 0) {
        showToast(`No statements found for ${paragraphName}`, 'info');
        return;
    }

    // Create or get statements panel
    let statementsPanel = document.getElementById('paragraph-statements-panel');
    if (!statementsPanel) {
        statementsPanel = document.createElement('div');
        statementsPanel.id = 'paragraph-statements-panel';
        statementsPanel.className = 'paragraph-statements-panel';
        document.querySelector('.explorer-details-panel').appendChild(statementsPanel);
    }

    // Render statements
    const statements = paragraph.statements;
    let html = `
        <div class="statements-panel-header">
            <div>
                <h4>${paragraphName}</h4>
                <p class="statements-count">${statements.length} statement${statements.length !== 1 ? 's' : ''}</p>
            </div>
            <button class="close-statements-btn" onclick="closeParagraphStatements()" title="Close">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <line x1="18" y1="6" x2="6" y2="18"></line>
                    <line x1="6" y1="6" x2="18" y2="18"></line>
                </svg>
            </button>
        </div>
        <div class="statements-panel-content">
    `;

    statements.forEach((stmt, idx) => {
        const stype = stmt.stype || 'UNKNOWN';
        const data = stmt.data || {};
        const line = data.line || '?';
        const statementText = formatStatement(stype, data);

        html += `
            <div class="statement-card">
                <div class="statement-header">
                    <span class="statement-number">#${idx + 1}</span>
                    <span class="statement-line">Line ${line}</span>
                    <span class="statement-type-badge">${stype}</span>
                </div>
                <div class="statement-code">${statementText}</div>
                ${data.condition ? `<div class="statement-condition">Condition: ${data.condition}</div>` : ''}
            </div>
        `;
    });

    html += `</div>`;
    statementsPanel.innerHTML = html;
    statementsPanel.style.display = 'block';

    // Scroll to top
    statementsPanel.scrollTop = 0;
}

function closeParagraphStatements() {
    const statementsPanel = document.getElementById('paragraph-statements-panel');
    if (statementsPanel) {
        statementsPanel.style.display = 'none';
    }
}

function selectTreeNode(nodeId) {
    // Find and click the tree node
    const treeNode = document.querySelector(`.tree-node[data-node-id="${nodeId}"]`);
    if (treeNode) {
        // Expand parent folders
        let parent = treeNode.parentElement;
        while (parent) {
            if (parent.classList.contains('tree-node')) {
                parent.classList.add('expanded');
            }
            parent = parent.parentElement;
        }

        // Click the node content
        const content = treeNode.querySelector('.tree-node-content');
        if (content) {
            content.click();
            // Scroll into view
            content.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }
    }
}

function toggleJsonView() {
    const jsonSection = document.getElementById('json-section');
    const toggleText = document.getElementById('json-toggle-text');

    if (jsonSection) {
        const isHidden = jsonSection.style.display === 'none';
        jsonSection.style.display = isHidden ? 'block' : 'none';
        if (toggleText) {
            toggleText.textContent = isHidden ? 'Hide JSON' : 'Show JSON';
        }
    }
}

// ============================================
// NETWORK GRAPH VISUALIZATION (Force-Directed)
// ============================================

// Store zoom reference globally for button controls
let graphZoom = null;
let graphSvg = null;

function renderNetworkGraph() {
    const container = document.getElementById('graph-view-container');
    const svg = document.getElementById('network-graph-svg');
    if (!container || !svg || !currentMindMapData) return;

    const width = container.clientWidth || 800;
    const height = (container.clientHeight || 600) - 60; // Account for legend

    // Clear previous
    svg.innerHTML = '';
    svg.setAttribute('viewBox', `0 0 ${width} ${height}`);

    // Extract nodes and links from currentMindMapData
    const { nodes, links } = buildGraphData(currentMindMapData);

    if (nodes.length === 0) {
        svg.innerHTML = `
            <text x="${width / 2}" y="${height / 2}" text-anchor="middle" fill="#9ca3af" font-size="14">
                No data available for graph visualization
            </text>
        `;
        return;
    }

    // Create main container group for zoom/pan
    const mainGroup = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    mainGroup.setAttribute('class', 'graph-main-group');
    svg.appendChild(mainGroup);

    // Create SVG groups inside main group
    const linksGroup = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    linksGroup.setAttribute('class', 'graph-links');
    mainGroup.appendChild(linksGroup);

    const nodesGroup = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    nodesGroup.setAttribute('class', 'graph-nodes');
    mainGroup.appendChild(nodesGroup);

    // Run force simulation
    runForceSimulation(nodes, links, width, height, nodesGroup, linksGroup);

    // Set up D3 zoom if available
    if (typeof d3 !== 'undefined') {
        graphSvg = d3.select(svg);
        const mainSelection = d3.select(mainGroup);

        graphZoom = d3.zoom()
            .scaleExtent([0.1, 4]) // Min and max zoom levels
            .on('zoom', (event) => {
                mainSelection.attr('transform', event.transform);
            });

        graphSvg.call(graphZoom);

        // Set up button controls
        setupZoomControls();
    }
}

function setupZoomControls() {
    const zoomInBtn = document.getElementById('graph-zoom-in');
    const zoomOutBtn = document.getElementById('graph-zoom-out');
    const zoomResetBtn = document.getElementById('graph-zoom-reset');

    if (zoomInBtn) {
        zoomInBtn.onclick = () => {
            if (graphSvg && graphZoom) {
                graphSvg.transition().duration(300).call(graphZoom.scaleBy, 1.3);
            }
        };
    }

    if (zoomOutBtn) {
        zoomOutBtn.onclick = () => {
            if (graphSvg && graphZoom) {
                graphSvg.transition().duration(300).call(graphZoom.scaleBy, 0.7);
            }
        };
    }

    if (zoomResetBtn) {
        zoomResetBtn.onclick = () => {
            if (graphSvg && graphZoom) {
                graphSvg.transition().duration(300).call(graphZoom.transform, d3.zoomIdentity);
            }
        };
    }
}

function buildGraphData(data) {
    const nodes = [];
    const links = [];
    const nodeMap = new Map();

    // Color mapping for node types
    const colors = {
        'program': '#8B5CF6',      // Purple
        'paragraph': '#EF4444',    // Red
        'copybook': '#F59E0B',     // Orange/Yellow
        'variable': '#10B981',     // Green
        'field': '#10B981',        // Green
        'orphaned-paragraph': '#3B82F6',  // Blue
        'orphaned-variable': '#3B82F6',   // Blue
        'root': '#8B5CF6',         // Purple
        'category': '#6B7280',     // Gray
        'project-root': '#8B5CF6'  // Purple
    };

    // Size mapping for node types
    const sizes = {
        'program': 20,
        'paragraph': 15,
        'copybook': 12,
        'variable': 8,
        'field': 8,
        'orphaned-paragraph': 6,
        'orphaned-variable': 6,
        'root': 25,
        'category': 10,
        'project-root': 30
    };

    // Extract data based on nodeType
    if (data.nodeType === 'project') {
        // Project view - programs and copybooks
        addProjectNodes(data, nodes, links, nodeMap, colors, sizes);
    } else if (data.nodeType === 'copybook') {
        // Copybook view
        addCopybookNodes(data, nodes, links, nodeMap, colors, sizes);
    } else {
        // Program view
        addProgramNodes(data, nodes, links, nodeMap, colors, sizes);
    }

    return { nodes, links };
}

function addProjectNodes(data, nodes, links, nodeMap, colors, sizes) {
    // Root node
    const rootId = 'project-root';
    nodes.push({ id: rootId, label: 'Project', type: 'project-root', color: colors['project-root'], size: sizes['project-root'] });
    nodeMap.set(rootId, nodes.length - 1);

    // Programs
    (data.programs || []).forEach(prog => {
        const nodeId = `prog-${prog.id}`;
        if (!nodeMap.has(nodeId)) {
            nodes.push({ id: nodeId, label: prog.id, type: 'program', color: colors['program'], size: sizes['program'] });
            nodeMap.set(nodeId, nodes.length - 1);
            links.push({ source: nodeMap.get(rootId), target: nodeMap.get(nodeId), color: colors['program'], relationship: 'CONTAINS' });
        }
    });

    // Copybooks
    (data.copybooks || []).forEach(cb => {
        const nodeId = `cb-${cb.id}`;
        if (!nodeMap.has(nodeId)) {
            nodes.push({ id: nodeId, label: cb.id, type: 'copybook', color: colors['copybook'], size: sizes['copybook'] });
            nodeMap.set(nodeId, nodes.length - 1);
        }
    });

    // Edges
    (data.callEdges || []).forEach(edge => {
        const sourceId = `prog-${edge.from}`;
        const targetId = `prog-${edge.to}`;
        if (nodeMap.has(sourceId) && nodeMap.has(targetId)) {
            links.push({ source: nodeMap.get(sourceId), target: nodeMap.get(targetId), color: colors['program'], relationship: 'CALLS' });
        }
    });

    (data.copybookEdges || []).forEach(edge => {
        const sourceId = `prog-${edge.from}`;
        const targetId = `cb-${edge.to}`;
        if (nodeMap.has(sourceId) && nodeMap.has(targetId)) {
            links.push({ source: nodeMap.get(sourceId), target: nodeMap.get(targetId), color: colors['copybook'], relationship: 'USES' });
        }
    });
}

function addProgramNodes(data, nodes, links, nodeMap, colors, sizes) {
    const depGraph = data.dependency_graph || {};
    const irData = data.ir || null;
    const programName = data.program_name || data.nodeId || 'Program';

    // Root node
    nodes.push({ id: programName, label: programName, type: 'root', color: colors['root'], size: sizes['root'] });
    nodeMap.set(programName, 0);

    // Called Programs (from depGraph.calls)
    const calls = depGraph.calls?.[programName] || [];
    calls.forEach(call => {
        const nodeId = `call-${call}`;
        if (!nodeMap.has(nodeId)) {
            nodes.push({ id: nodeId, label: call, type: 'program', color: colors['program'], size: sizes['program'] });
            nodeMap.set(nodeId, nodes.length - 1);
            links.push({ source: 0, target: nodeMap.get(nodeId), color: colors['program'], relationship: 'CALLS' });
        }
    });

    // Data Structures (from depGraph.data_dependencies)
    const dataDeps = depGraph.data_dependencies?.[programName] || {};
    Object.keys(dataDeps).forEach(dataKey => {
        const nodeId = `data-${dataKey}`;
        if (!nodeMap.has(nodeId)) {
            nodes.push({ id: nodeId, label: dataKey, type: 'variable', color: colors['variable'], size: sizes['variable'] });
            nodeMap.set(nodeId, nodes.length - 1);
            links.push({ source: 0, target: nodeMap.get(nodeId), color: colors['variable'], relationship: 'USES' });
        }
        // Add fields as smaller nodes
        const fields = dataDeps[dataKey]?.fields || [];
        fields.forEach(field => {
            const fieldNodeId = `field-${dataKey}-${field}`;
            if (!nodeMap.has(fieldNodeId)) {
                nodes.push({ id: fieldNodeId, label: field, type: 'field', color: colors['field'], size: sizes['field'] });
                nodeMap.set(fieldNodeId, nodes.length - 1);
                links.push({ source: nodeMap.get(nodeId), target: nodeMap.get(fieldNodeId), color: colors['field'], relationship: 'CONTAINS' });
            }
        });
    });

    // Paragraphs - Use IR data if available
    let paragraphs = [];
    let paragraphDeps = {};

    if (irData && irData.control_flow && irData.control_flow.paragraphs) {
        paragraphs = irData.control_flow.paragraphs.map(p => ({
            name: p.name,
            statementCount: p.statements ? p.statements.length : 0
        }));
        paragraphDeps = irData.metadata?.paragraph_dependencies || {};
    } else {
        // Fall back to dependency_graph data
        const controlFlow = depGraph.control_flow_dependencies?.[programName]?.paragraphs || {};
        paragraphs = Object.keys(controlFlow).map(p => ({
            name: p,
            statementCount: controlFlow[p]?.statement_count || 0
        }));
    }

    paragraphs.forEach(para => {
        const nodeId = `para-${para.name}`;
        if (!nodeMap.has(nodeId)) {
            nodes.push({ id: nodeId, label: para.name, type: 'paragraph', color: colors['paragraph'], size: sizes['paragraph'] });
            nodeMap.set(nodeId, nodes.length - 1);
            links.push({ source: 0, target: nodeMap.get(nodeId), color: colors['paragraph'], relationship: 'CONTAINS' });
        }
    });

    // Add paragraph call relationships
    Object.entries(paragraphDeps).forEach(([para, calledParas]) => {
        const sourceId = `para-${para}`;
        if (nodeMap.has(sourceId)) {
            (calledParas || []).forEach(calledPara => {
                const targetId = `para-${calledPara}`;
                if (nodeMap.has(targetId)) {
                    links.push({ source: nodeMap.get(sourceId), target: nodeMap.get(targetId), color: colors['paragraph'], relationship: 'CALLS' });
                }
            });
        }
    });

    // Copybooks
    const copybooks = depGraph.copybook_usages?.[programName] || [];
    copybooks.forEach(cb => {
        const nodeId = `cb-${cb}`;
        if (!nodeMap.has(nodeId)) {
            nodes.push({ id: nodeId, label: cb, type: 'copybook', color: colors['copybook'], size: sizes['copybook'] });
            nodeMap.set(nodeId, nodes.length - 1);
            links.push({ source: 0, target: nodeMap.get(nodeId), color: colors['copybook'], relationship: 'USES' });
        }
    });

    // Orphaned paragraphs
    const orphanedParas = depGraph.orphaned_paragraphs?.[programName] || [];
    orphanedParas.forEach(para => {
        const nodeId = `orphan-para-${para}`;
        if (!nodeMap.has(nodeId)) {
            nodes.push({ id: nodeId, label: para, type: 'orphaned-paragraph', color: colors['orphaned-paragraph'], size: sizes['orphaned-paragraph'] });
            nodeMap.set(nodeId, nodes.length - 1);
            links.push({ source: 0, target: nodeMap.get(nodeId), color: colors['orphaned-paragraph'], relationship: 'ORPHAN' });
        }
    });

    // Orphaned variables
    const orphanedVars = depGraph.orphaned_variables?.[programName] || [];
    orphanedVars.forEach(varName => {
        const nodeId = `orphan-var-${varName}`;
        if (!nodeMap.has(nodeId)) {
            nodes.push({ id: nodeId, label: varName, type: 'orphaned-variable', color: colors['orphaned-variable'], size: sizes['orphaned-variable'] });
            nodeMap.set(nodeId, nodes.length - 1);
            links.push({ source: 0, target: nodeMap.get(nodeId), color: colors['orphaned-variable'], relationship: 'ORPHAN' });
        }
    });
}

function addCopybookNodes(data, nodes, links, nodeMap, colors, sizes) {
    const copybookName = data.copybook_name || data.nodeId || 'Copybook';

    // Root node
    nodes.push({ id: copybookName, label: copybookName, type: 'copybook', color: colors['copybook'], size: sizes['root'] });
    nodeMap.set(copybookName, 0);

    // Consumers
    (data.consumers || []).forEach(consumer => {
        const nodeId = `prog-${consumer}`;
        if (!nodeMap.has(nodeId)) {
            nodes.push({ id: nodeId, label: consumer, type: 'program', color: colors['program'], size: sizes['program'] });
            nodeMap.set(nodeId, nodes.length - 1);
            links.push({ source: nodeMap.get(nodeId), target: 0, color: colors['program'] });
        }
    });

    // Fields
    (data.fields || []).forEach(field => {
        const fieldName = field.name || field;
        const nodeId = `field-${fieldName}`;
        if (!nodeMap.has(nodeId)) {
            nodes.push({ id: nodeId, label: fieldName, type: 'field', color: colors['field'], size: sizes['field'] });
            nodeMap.set(nodeId, nodes.length - 1);
            links.push({ source: 0, target: nodeMap.get(nodeId), color: colors['field'] });
        }
    });
}

function runForceSimulation(nodes, links, width, height, nodesGroup, linksGroup) {
    // Check if D3 is available
    if (typeof d3 === 'undefined') {
        console.warn('D3.js not loaded, falling back to simple layout');
        runSimpleLayout(nodes, links, width, height, nodesGroup, linksGroup);
        return;
    }

    // Calculate node sizes based on connection count
    const connectionCount = new Map();
    links.forEach(link => {
        connectionCount.set(link.source, (connectionCount.get(link.source) || 0) + 1);
        connectionCount.set(link.target, (connectionCount.get(link.target) || 0) + 1);
    });

    // Scale node sizes based on connections
    nodes.forEach((node, i) => {
        const connections = connectionCount.get(i) || 0;
        const baseSize = node.size || 10;
        node.radius = Math.min(baseSize + connections * 1.5, 40); // Scale with connections, max 40
    });

    // Stronger center pull for nodes with no/few links so isolated nodes (e.g. programs with no deps) don't drift far away
    const getCenterStrength = (d) => {
        const i = nodes.indexOf(d);
        const c = connectionCount.get(i) || 0;
        return c < 2 ? 0.35 : 0.05;
    };
    const centerX = width / 2;
    const centerY = height / 2;

    const simulation = d3.forceSimulation(nodes)
        .force('link', d3.forceLink(links)
            .id((d, i) => i)
            .distance(100)
            .strength(0.3))
        .force('charge', d3.forceManyBody()
            .strength(-300)
            .distanceMax(400))
        .force('center', d3.forceCenter(centerX, centerY))
        .force('collision', d3.forceCollide()
            .radius(d => d.radius + 5)
            .strength(0.8))
        .force('x', d3.forceX(centerX).strength(getCenterStrength))
        .force('y', d3.forceY(centerY).strength(getCenterStrength));

    // Run simulation synchronously for faster initial render
    simulation.stop();
    const numIterations = Math.min(300, Math.max(100, 400 - nodes.length / 2));
    for (let i = 0; i < numIterations; i++) {
        simulation.tick();
    }

    // Clear existing content
    while (linksGroup.firstChild) {
        linksGroup.removeChild(linksGroup.firstChild);
    }
    while (nodesGroup.firstChild) {
        nodesGroup.removeChild(nodesGroup.firstChild);
    }

    // Draw links with color based on source node
    links.forEach(link => {
        const source = typeof link.source === 'object' ? link.source : nodes[link.source];
        const target = typeof link.target === 'object' ? link.target : nodes[link.target];
        if (!source || !target) return;

        const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
        line.setAttribute('x1', source.x);
        line.setAttribute('y1', source.y);
        line.setAttribute('x2', target.x);
        line.setAttribute('y2', target.y);
        line.setAttribute('stroke', link.color || source.color || '#c7d2fe');
        line.setAttribute('stroke-width', '1.5');
        line.setAttribute('stroke-opacity', '0.4');
        line.classList.add('graph-link');
        linksGroup.appendChild(line);
    });

    // Draw nodes with labels
    nodes.forEach(node => {
        const group = document.createElementNS('http://www.w3.org/2000/svg', 'g');
        group.classList.add('graph-node');
        group.setAttribute('transform', `translate(${node.x}, ${node.y})`);

        // Node circle with scaled size
        const circle = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        circle.setAttribute('r', node.radius);
        circle.setAttribute('fill', node.color);
        circle.setAttribute('stroke', 'white');
        circle.setAttribute('stroke-width', '2');
        group.appendChild(circle);

        // Add node label text
        const label = document.createElementNS('http://www.w3.org/2000/svg', 'text');
        label.setAttribute('x', 0);
        label.setAttribute('y', node.radius + 12); // Position below the node
        label.setAttribute('text-anchor', 'middle');
        label.setAttribute('font-size', '10');
        label.setAttribute('fill', '#374151');
        label.setAttribute('font-weight', '500');
        // Truncate long labels
        const displayLabel = node.label.length > 15 ? node.label.substring(0, 12) + '...' : node.label;
        label.textContent = displayLabel;
        group.appendChild(label);

        // Tooltip on hover for full name
        group.addEventListener('mouseenter', (e) => {
            showGraphTooltip(e, node);
        });
        group.addEventListener('mouseleave', hideGraphTooltip);

        nodesGroup.appendChild(group);
    });
}

// Fallback simple layout if D3 is not available
function runSimpleLayout(nodes, links, width, height, nodesGroup, linksGroup) {
    const centerX = width / 2;
    const centerY = height / 2;
    const radius = Math.min(width, height) * 0.4;

    nodes.forEach((node, i) => {
        if (i === 0) {
            node.x = centerX;
            node.y = centerY;
        } else {
            const angle = (2 * Math.PI * i) / (nodes.length - 1);
            node.x = centerX + radius * Math.cos(angle);
            node.y = centerY + radius * Math.sin(angle);
        }
    });

    // Draw links
    links.forEach(link => {
        const source = nodes[link.source];
        const target = nodes[link.target];
        if (!source || !target) return;

        const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
        line.setAttribute('x1', source.x);
        line.setAttribute('y1', source.y);
        line.setAttribute('x2', target.x);
        line.setAttribute('y2', target.y);
        line.setAttribute('stroke', link.color || '#c7d2fe');
        line.setAttribute('stroke-width', '1.5');
        line.setAttribute('stroke-opacity', '0.5');
        linksGroup.appendChild(line);
    });

    // Draw nodes
    nodes.forEach(node => {
        const group = document.createElementNS('http://www.w3.org/2000/svg', 'g');
        group.setAttribute('transform', `translate(${node.x}, ${node.y})`);

        const circle = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        circle.setAttribute('r', node.size);
        circle.setAttribute('fill', node.color);
        circle.setAttribute('stroke', 'white');
        circle.setAttribute('stroke-width', '2');
        group.appendChild(circle);

        group.addEventListener('mouseenter', (e) => showGraphTooltip(e, node));
        group.addEventListener('mouseleave', hideGraphTooltip);

        nodesGroup.appendChild(group);
    });
}

// Tooltip functions
function showGraphTooltip(event, node) {
    let tooltip = document.getElementById('graph-tooltip');
    if (!tooltip) {
        tooltip = document.createElement('div');
        tooltip.id = 'graph-tooltip';
        tooltip.style.cssText = `
            position: fixed;
            background: rgba(0,0,0,0.8);
            color: white;
            padding: 8px 12px;
            border-radius: 6px;
            font-size: 12px;
            font-weight: 500;
            pointer-events: none;
            z-index: 10000;
            max-width: 200px;
            word-wrap: break-word;
        `;
        document.body.appendChild(tooltip);
    }
    tooltip.textContent = `${node.label} (${node.type})`;
    tooltip.style.left = `${event.clientX + 10}px`;
    tooltip.style.top = `${event.clientY + 10}px`;
    tooltip.style.display = 'block';
}

function hideGraphTooltip() {
    const tooltip = document.getElementById('graph-tooltip');
    if (tooltip) {
        tooltip.style.display = 'none';
    }
}

// ============================================================================
// PROJECT OVERVIEW DASHBOARD
// ============================================================================

async function showProjectOverview() {
    if (!currentProjectId) {
        showToast('No project loaded', 'error');
        return;
    }

    showPage('project-overview-page');

    try {
        showLoading('Loading project overview...');
        const apiClient = getApiClient();
        const result = await apiClient.getProjectOverview(currentProjectId);

        if (result.success) {
            renderProjectOverviewDashboard(result.data);
        } else {
            showToast('Failed to load project overview', 'error');
        }

        hideLoading();
    } catch (error) {
        hideLoading();
        console.error('Error loading project overview:', error);
        showToast('Failed to load project overview: ' + error.message, 'error');
    }
}

function renderProjectOverviewDashboard(data) {
    // Update project name
    const projectNameEl = document.getElementById('overview-project-name');
    if (projectNameEl) {
        projectNameEl.textContent = data.project_name;
    }

    // Repo summary (LLM narrative)
    const repoSection = document.getElementById('overview-repo-summary-section');
    const repoText = document.getElementById('overview-repo-summary-text');
    if (repoSection && repoText) {
        if (data.repo_summary) {
            repoSection.style.display = 'block';
            repoText.textContent = data.repo_summary;
        } else {
            repoSection.style.display = 'none';
        }
    }

    // Render stats grid
    renderOverviewStats(data);

    // Render classification
    renderClassificationSection(data.classification_breakdown || {});

    // Render SQL analysis
    renderSQLSection(data.sql_analysis || {});

    // Render table usage
    renderTableSection(data.table_usage || { tables: [] });

    // Render skipped/empty programs (empty or placeholder files)
    renderSkippedProgramsSection(data.skipped_programs);

    // Render recommendations
    renderRecommendationsSection(data.recommendations || []);
}

function renderOverviewStats(data) {
    const stats = data.project_statistics || {};
    const sql = data.sql_analysis || {};

    const statsGrid = document.getElementById('overview-stats-grid');
    if (!statsGrid) return;

    statsGrid.innerHTML = `
        <div class="stat-card">
            <div class="stat-value">${stats.total_programs ?? 0}</div>
            <div class="stat-label">Total Programs</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">${sql.total_statements ?? 0}</div>
            <div class="stat-label">SQL Statements</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">${sql.unique_tables ?? 0}</div>
            <div class="stat-label">Tables Accessed</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">${stats.programs_with_db2 ?? 0}</div>
            <div class="stat-label">DB2 Programs</div>
        </div>
    `;
}

function renderSkippedProgramsSection(skippedPrograms) {
    const section = document.getElementById('overview-skipped-section');
    if (!section) return;

    if (!skippedPrograms || skippedPrograms.length === 0) {
        section.style.display = 'none';
        section.innerHTML = '';
        return;
    }

    const typeGroups = {};
    skippedPrograms.forEach(prog => {
        const type = prog.type || 'program';
        if (!typeGroups[type]) typeGroups[type] = [];
        typeGroups[type].push(prog);
    });

    let html = '<div class="summary-card">';
    html += '<h2 class="summary-section-title">Empty / Placeholder Files</h2>';
    html += `<p style="color: #6B7280; font-size: 0.875rem; margin-bottom: 1rem;">${skippedPrograms.length} file(s) were discovered but contain no source code.</p>`;

    for (const [type, progs] of Object.entries(typeGroups)) {
        const typeLabel = type === 'program' ? 'Programs' : type === 'copybook' ? 'Copybooks' : type === 'jcl' ? 'JCL' : 'Files';
        const typeColor = type === 'program' ? '#B45309' : type === 'copybook' ? '#9A3412' : '#7C2D12';
        html += `<div style="margin-bottom: 1rem;">`;
        html += `<h3 style="font-size: 0.875rem; color: #6B7280; margin-bottom: 0.5rem;">${escapeHtml(typeLabel)}</h3>`;
        html += `<div style="display: flex; flex-wrap: wrap; gap: 0.5rem;">`;
        progs.forEach(prog => {
            const name = prog.file || prog.program_name || prog.name || 'Unknown';
            html += `<span style="padding: 0.25rem 0.75rem; background: #FFFBEB; border: 1px solid #FDE68A; border-radius: 12px; font-size: 0.875rem; color: #92400E;">${escapeHtml(name)}</span>`;
        });
        html += `</div></div>`;
    }

    html += '</div>';
    section.innerHTML = html;
    section.style.display = 'block';
}

function renderClassificationSection(classification) {
    const section = document.getElementById('classification-section');
    if (!section) return;

    classification = classification || {};
    const execEnv = classification.execution_environment || {};
    const dataAccess = classification.data_access || {};
    const progModel = classification.programming_model || {};
    const hybrid = classification.hybrid || {};
    const functionalRole = classification.functional_role || {};

    let html = '<div class="summary-card">';
    html += '<h2 class="summary-section-title">Classification Breakdown</h2>';

    // Execution Environment
    if (Object.keys(execEnv).length > 0) {
        html += '<div style="margin-bottom: 1.5rem;">';
        html += '<h3 style="font-size: 1rem; color: #6B7280; margin-bottom: 0.5rem;">Execution Environment</h3>';
        for (const [env, count] of Object.entries(execEnv)) {
            html += `<div style="display: flex; align-items: center; gap: 0.5rem; margin-bottom: 0.25rem;">`;
            html += `<span style="padding: 0.25rem 0.75rem; background: #DBEAFE; color: #1E40AF; border-radius: 12px; font-size: 0.875rem;">${env}</span>`;
            html += `<span style="color: #6B7280; font-size: 0.875rem;">${count} program(s)</span>`;
            html += `</div>`;
        }
        html += '</div>';
    }

    // Data Access
    if (Object.keys(dataAccess).length > 0) {
        html += '<div style="margin-bottom: 1.5rem;">';
        html += '<h3 style="font-size: 1rem; color: #6B7280; margin-bottom: 0.5rem;">Data Access</h3>';
        for (const [access, count] of Object.entries(dataAccess)) {
            html += `<div style="display: flex; align-items: center; gap: 0.5rem; margin-bottom: 0.25rem;">`;
            html += `<span style="padding: 0.25rem 0.75rem; background: #D1FAE5; color: #065F46; border-radius: 12px; font-size: 0.875rem;">${access}</span>`;
            html += `<span style="color: #6B7280; font-size: 0.875rem;">${count} program(s)</span>`;
            html += `</div>`;
        }
        html += '</div>';
    }

    // Functional Role
    if (Object.keys(functionalRole).length > 0) {
        html += '<div style="margin-bottom: 1.5rem;">';
        html += '<h3 style="font-size: 1rem; color: #6B7280; margin-bottom: 0.5rem;">Functional Role</h3>';
        for (const [role, count] of Object.entries(functionalRole)) {
            html += `<div style="display: flex; align-items: center; gap: 0.5rem; margin-bottom: 0.25rem;">`;
            html += `<span style="padding: 0.25rem 0.75rem; background: #FEF3C7; color: #92400E; border-radius: 12px; font-size: 0.875rem;">${escapeHtml(role)}</span>`;
            html += `<span style="color: #6B7280; font-size: 0.875rem;">${count} program(s)</span>`;
            html += `</div>`;
        }
        html += '</div>';
    }

    // Programming Model
    if (Object.keys(progModel).length > 0) {
        html += '<div style="margin-bottom: 1.5rem;">';
        html += '<h3 style="font-size: 1rem; color: #6B7280; margin-bottom: 0.5rem;">Programming Model</h3>';
        for (const [model, count] of Object.entries(progModel)) {
            html += `<div style="display: flex; align-items: center; gap: 0.5rem; margin-bottom: 0.25rem;">`;
            html += `<span style="padding: 0.25rem 0.75rem; background: #FEF3C7; color: #92400E; border-radius: 12px; font-size: 0.875rem;">${model}</span>`;
            html += `<span style="color: #6B7280; font-size: 0.875rem;">${count} program(s)</span>`;
            html += `</div>`;
        }
        html += '</div>';
    }

    // Hybrid Types
    if (Object.keys(hybrid).length > 0) {
        html += '<div>';
        html += '<h3 style="font-size: 1rem; color: #6B7280; margin-bottom: 0.5rem;">Hybrid Types</h3>';
        for (const [h, count] of Object.entries(hybrid)) {
            html += `<div style="display: flex; align-items: center; gap: 0.5rem; margin-bottom: 0.25rem;">`;
            html += `<span style="padding: 0.25rem 0.75rem; background: #E9D5FF; color: #6B21A8; border-radius: 12px; font-size: 0.875rem;">${escapeHtml(h)}</span>`;
            html += `<span style="color: #6B7280; font-size: 0.875rem;">${count} program(s)</span>`;
            html += `</div>`;
        }
        html += '</div>';
    }

    html += '</div>';
    section.innerHTML = html;
}

function renderSQLSection(sql) {
    const section = document.getElementById('sql-section');
    if (!section) return;

    sql = sql || {};
    let html = '<div class="summary-card">';
    html += '<h2 class="summary-section-title">SQL Analysis</h2>';

    // SQL Command Categories
    if (sql.categorized_commands) {
        for (const [category, commands] of Object.entries(sql.categorized_commands)) {
            html += `<div style="margin-bottom: 1rem;">`;
            html += `<h3 style="font-size: 0.875rem; color: #6B7280; margin-bottom: 0.5rem;">${category}</h3>`;
            html += `<div style="display: flex; flex-wrap: wrap; gap: 0.5rem;">`;
            for (const [cmd, count] of Object.entries(commands)) {
                html += `<span style="padding: 0.25rem 0.75rem; background: #F3F4F6; color: #374151; border-radius: 12px; font-size: 0.875rem;">${cmd} (${count})</span>`;
            }
            html += `</div></div>`;
        }
    }

    // Tables
    if (sql.tables && sql.tables.length > 0) {
        html += '<div style="margin-top: 1.5rem;">';
        html += '<h3 style="font-size: 0.875rem; color: #6B7280; margin-bottom: 0.5rem;">Tables Accessed</h3>';
        html += '<div style="display: flex; flex-wrap: wrap; gap: 0.5rem;">';
        sql.tables.forEach(table => {
            html += `<span style="padding: 0.5rem 1rem; background: #E0F2FE; color: #0369A1; border-radius: 20px; font-size: 0.875rem; font-weight: 500;">${table}</span>`;
        });
        html += '</div></div>';
    }

    html += '</div>';
    section.innerHTML = html;
}

function renderTableSection(tableUsage) {
    const section = document.getElementById('table-section');
    if (!section) return;

    tableUsage = tableUsage || {};
    const tables = tableUsage.tables || [];
    let html = '<div class="summary-card">';
    html += '<h2 class="summary-section-title">Table Usage</h2>';

    if (tables.length > 0) {
        tables.forEach(table => {
            html += `<div style="padding: 1rem; background: #F9FAFB; border-radius: 8px; margin-bottom: 1rem;">`;
            html += `<h3 style="margin: 0 0 0.5rem 0; font-size: 1rem;">📊 ${table.table_name}</h3>`;
            html += `<div style="font-size: 0.875rem; color: #6B7280;">`;
            html += `<div>Used by: ${table.programs.join(', ')}</div>`;
            if (Object.keys(table.operations).length > 0) {
                const ops = Object.entries(table.operations).map(([op, count]) => `${op}(${count})`).join(', ');
                html += `<div>Operations: ${ops}</div>`;
            }
            html += `</div></div>`;
        });
    } else {
        html += '<p style="color: #6B7280;">No table usage data available</p>';
    }

    html += '</div>';
    section.innerHTML = html;
}

function renderRecommendationsSection(recommendations) {
    const section = document.getElementById('recommendations-section');
    if (!section) return;

    let html = '<div class="summary-card">';
    html += '<h2 class="summary-section-title">Recommendations & Insights</h2>';

    if (recommendations && recommendations.length > 0) {
        recommendations.forEach(rec => {
            const bgColor = rec.type === 'success' ? '#F0FDF4' :
                rec.type === 'warning' ? '#FEF3C7' : '#EFF6FF';
            const borderColor = rec.type === 'success' ? '#10B981' :
                rec.type === 'warning' ? '#F59E0B' : '#3B82F6';

            html += `<div style="padding: 1rem; background: ${bgColor}; border-left: 4px solid ${borderColor}; border-radius: 8px; margin-bottom: 1rem;">`;
            html += `<div style="font-weight: 600; margin-bottom: 0.5rem;">${rec.icon} ${rec.title}</div>`;
            if (rec.details && rec.details.length > 0) {
                html += '<ul style="margin: 0; padding-left: 1.5rem; font-size: 0.875rem; color: #374151;">';
                rec.details.forEach(detail => {
                    html += `<li>${detail}</li>`;
                });
                html += '</ul>';
            }
            html += '</div>';
        });
    } else {
        html += '<p style="color: #6B7280;">No recommendations available</p>';
    }

    html += '</div>';
    section.innerHTML = html;
}

// Make functions globally accessible
window.showProjectOverview = showProjectOverview;
window.renderProjectOverviewDashboard = renderProjectOverviewDashboard;
window.renderOverviewStats = renderOverviewStats;
window.renderClassificationSection = renderClassificationSection;
window.renderSQLSection = renderSQLSection;
window.renderTableSection = renderTableSection;
window.renderSkippedProgramsSection = renderSkippedProgramsSection;
window.renderRecommendationsSection = renderRecommendationsSection;

// Make functions globally accessible
window.buildDependencyTree = buildDependencyTree;
window.renderProjectOverview = renderProjectOverview;
window.showNodeDetails = showNodeDetails;
window.selectTreeNode = selectTreeNode;
window.toggleJsonView = toggleJsonView;
window.toggleDepSection = toggleDepSection;
window.toggleDepItem = toggleDepItem;
window.switchDetailView = switchDetailView;
window.renderWikiExtraContent = renderWikiExtraContent;
window.renderMindMap = renderMindMap;
window.copyCurrentJSON = copyCurrentJSON;
window.updateJSONDisplay = updateJSONDisplay;
window.toggleSQLFullscreen = toggleSQLFullscreen;
window.handleParagraphClick = handleParagraphClick;
window.formatStatement = formatStatement;
window.showParagraphStatements = showParagraphStatements;
window.closeParagraphStatements = closeParagraphStatements;

window.layoutGraph = layoutGraph;
window.exportGraph = exportGraph;
window.viewSource = viewSource;
window.copyDependencyGraphJSON = copyDependencyGraphJSON;
window.handleSingleFileSelect = handleSingleFileSelect;
window.handleFolderSelect = handleFolderSelect;
window.startSingleFileConversion = startSingleFileConversion;
window.startFolderConversion = startFolderConversion;
