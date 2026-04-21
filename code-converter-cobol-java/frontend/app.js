// ShiftScripts - COBOL to Java Conversion Engine Frontend

// State Management
let currentPage = 'homepage';
let selectedFolder = null;
let selectedZip = null;
let currentJobId = null;

// Initialize on DOM load
document.addEventListener('DOMContentLoaded', () => {
    initializeApp();
    setupDragAndDrop();
});

// Initialize Application
function initializeApp() {
    showPage('homepage');
    console.log('✅ Conversion Engine Frontend initialized');
}

// Page Navigation
function showPage(pageId) {
    document.querySelectorAll('.page').forEach(page => {
        page.classList.remove('active');
    });

    const page = document.getElementById(pageId);
    if (page) {
        page.classList.add('active');
        currentPage = pageId;
        window.scrollTo({ top: 0, behavior: 'smooth' });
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
    showPage('products-page');
}

function showConversionOptions() {
    showPage('conversion-options-page');
}

function showFolderUpload() {
    showPage('folder-page');
    resetFolderUpload();
}

function showZipUpload() {
    showPage('zip-page');
    resetZipUpload();
}

// Reset State
function resetState() {
    selectedFolder = null;
    selectedZip = null;
    currentJobId = null;
}

function resetFolderUpload() {
    const uploadArea = document.getElementById('folder-upload-area');
    const folderInfo = document.getElementById('folder-info');
    const folderReview = document.getElementById('folder-review');
    const folderProgress = document.getElementById('folder-progress');
    const folderResults = document.getElementById('folder-results');

    // Reset step title
    const stepTitle = document.getElementById('folder-step-title');
    const stepSubtitle = document.getElementById('folder-step-subtitle');
    if (stepTitle) stepTitle.textContent = 'Step 2: Upload Artifacts';
    if (stepSubtitle) stepSubtitle.textContent = 'Select your COBOL artifacts folder';

    if (uploadArea) uploadArea.style.display = 'block';
    if (folderInfo) folderInfo.style.display = 'none';
    if (folderReview) folderReview.style.display = 'none';
    if (folderProgress) folderProgress.style.display = 'none';
    if (folderResults) folderResults.style.display = 'none';

    selectedFolder = null;
}

function resetZipUpload() {
    const uploadArea = document.getElementById('zip-upload-area');
    const zipInfo = document.getElementById('zip-info');
    const zipReview = document.getElementById('zip-review');
    const zipProgress = document.getElementById('zip-progress');
    const zipResults = document.getElementById('zip-results');

    // Reset step title
    const stepTitle = document.getElementById('zip-step-title');
    const stepSubtitle = document.getElementById('zip-step-subtitle');
    if (stepTitle) stepTitle.textContent = 'Step 2: Upload Artifacts';
    if (stepSubtitle) stepSubtitle.textContent = 'Upload a ZIP file containing your COBOL artifacts';

    if (uploadArea) uploadArea.style.display = 'block';
    if (zipInfo) zipInfo.style.display = 'none';
    if (zipReview) zipReview.style.display = 'none';
    if (zipProgress) zipProgress.style.display = 'none';
    if (zipResults) zipResults.style.display = 'none';

    selectedZip = null;
}

// Setup Drag and Drop
function setupDragAndDrop() {
    const folderArea = document.getElementById('folder-upload-area');
    const zipArea = document.getElementById('zip-upload-area');

    if (folderArea) {
        setupFileDragDrop(folderArea, handleFolderDrop);
    }

    if (zipArea) {
        setupFileDragDrop(zipArea, handleZipDrop);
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

// File Handling - Folder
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
    // Filter COBOL files
    const validExtensions = ['.cob', '.cbl', '.cobol', '.jcl', '.cpy', '.ccp', '.sqb', '.pco'];
    const cobolFiles = files.filter(file => {
        const ext = '.' + file.name.split('.').pop().toLowerCase();
        return validExtensions.includes(ext);
    });

    if (cobolFiles.length === 0) {
        showToast('No COBOL files found in the folder', 'error');
        return;
    }

    selectedFolder = files; // Store all files to preserve structure

    // Display folder info
    const folderName = files[0].webkitRelativePath ? files[0].webkitRelativePath.split('/')[0] : 'Selected Folder';
    document.getElementById('folder-name').textContent = folderName;
    document.getElementById('folder-file-count').textContent = `${cobolFiles.length} COBOL file${cobolFiles.length > 1 ? 's' : ''} found (${files.length} total files)`;

    // Auto-fill output name
    const outputNameInput = document.getElementById('folder-output-name');
    if (outputNameInput && !outputNameInput.value.trim()) {
        const folderNameSanitized = folderName.toLowerCase().replace(/[^a-zA-Z0-9_-]/g, '_');
        outputNameInput.value = folderNameSanitized + '_converted' || 'converted-java-project';
    }

    // Hide upload area and show info
    const uploadArea = document.getElementById('folder-upload-area');
    if (uploadArea) uploadArea.style.display = 'none';

    document.getElementById('folder-info').style.display = 'block';
}

// File Handling - ZIP
function handleZipSelect(event) {
    const file = event.target.files[0];
    if (file) {
        processZip(file);
    }
}

function handleZipDrop(e) {
    const dt = e.dataTransfer;
    const files = dt.files;

    if (files.length > 0) {
        processZip(files[0]);
    }
}

function processZip(file) {
    // Validate file type
    if (!file.name.toLowerCase().endsWith('.zip')) {
        showToast('Please upload a valid ZIP file', 'error');
        return;
    }

    selectedZip = file;

    // Display ZIP info
    document.getElementById('zip-name').textContent = file.name;
    document.getElementById('zip-size').textContent = formatFileSize(file.size);

    // Auto-fill output name
    const outputNameInput = document.getElementById('zip-output-name');
    if (outputNameInput && !outputNameInput.value.trim()) {
        const zipNameWithoutExt = file.name.replace(/\.zip$/i, '').toLowerCase().replace(/[^a-zA-Z0-9_-]/g, '_');
        outputNameInput.value = zipNameWithoutExt + '_converted' || 'converted-java-project';
    }

    // Hide upload area and show info
    const uploadArea = document.getElementById('zip-upload-area');
    if (uploadArea) uploadArea.style.display = 'none';

    document.getElementById('zip-info').style.display = 'block';
}

// Show Folder Preview - Step 3: Review Files
async function uploadFolderAndShowReview() {
    if (!selectedFolder || selectedFolder.length === 0) {
        showToast('No folder selected', 'error');
        return;
    }

    const outputNameInput = document.getElementById('folder-output-name');
    let outputName = outputNameInput ? outputNameInput.value.trim() : '';

    if (!outputName) {
        showToast('Please enter an output folder name', 'error');
        outputNameInput?.focus();
        return;
    }

    // Sanitize output name
    outputName = outputName.replace(/[^a-zA-Z0-9_-]/g, '_').toLowerCase();
    if (outputName.length === 0) {
        showToast('Output folder name must contain at least one letter or number', 'error');
        outputNameInput?.focus();
        return;
    }

    try {
        showLoading('Analyzing artifacts...');

        // Create FormData for analysis
        const formData = new FormData();
        for (const file of selectedFolder) {
            const relativePath = file.webkitRelativePath || file.name;
            formData.append('folder_files', file, relativePath);
        }

        // Call analyze-artifacts endpoint
        const response = await fetch('/analyze-artifacts', {
            method: 'POST',
            body: formData
        });

        if (!response.ok) {
            throw new Error('Failed to analyze artifacts');
        }

        const result = await response.json();
        hideLoading();

        if (result.success) {
            // Hide folder info, show review
            document.getElementById('folder-info').style.display = 'none';
            document.getElementById('folder-upload-area').style.display = 'none';

            // Update step title to Step 3
            const stepTitle = document.getElementById('folder-step-title');
            const stepSubtitle = document.getElementById('folder-step-subtitle');
            if (stepTitle) stepTitle.textContent = 'Step 3: Review Artifacts';
            if (stepSubtitle) stepSubtitle.textContent = 'Analysis artifacts have been detected and validated.';

            // Show artifact analysis
            showArtifactAnalysis(result.analysis);
            document.getElementById('folder-review').style.display = 'block';
        } else {
            showToast('Failed to analyze artifacts', 'error');
        }

    } catch (error) {
        console.error('Analysis error:', error);
        hideLoading();
        showToast(error.message || 'Failed to analyze artifacts', 'error');
    }
}

// Show artifact analysis in Step 3
function showArtifactAnalysis(analysis) {
    const hasIRFiles = analysis.ir_files > 0;
    const hasSummaries = analysis.program_summaries > 0;
    const artifactType = analysis.artifact_type || 'unknown';
    
    let warningMessage = '';
    if (!hasIRFiles && !hasSummaries) {
        if (artifactType === 'raw_cobol') {
            warningMessage = `
                <div class="warning-message" style="background: #FEF3C7; border-left: 4px solid #F59E0B; padding: 1rem; margin-bottom: 1rem; border-radius: 6px;">
                    <div style="display: flex; align-items: start; gap: 0.75rem;">
                        <div style="font-size: 1.5rem;">⚠️</div>
                        <div>
                            <div style="font-weight: 600; color: #92400E; margin-bottom: 0.25rem;">Raw COBOL Files Detected</div>
                            <div style="color: #78350F; font-size: 0.875rem;">
                                This appears to be raw COBOL source code. The conversion engine expects pre-processed artifacts from the Analysis Engine.
                                Please run the Analysis Engine first to generate IR files and program summaries.
                            </div>
                        </div>
                    </div>
                </div>
            `;
        } else {
            warningMessage = `
                <div class="info-message" style="background: #DBEAFE; border-left: 4px solid #3B82F6; padding: 1rem; margin-bottom: 1rem; border-radius: 6px;">
                    <div style="display: flex; align-items: start; gap: 0.75rem;">
                        <div style="font-size: 1.5rem;">ℹ️</div>
                        <div>
                            <div style="font-weight: 600; color: #1E40AF; margin-bottom: 0.25rem;">Partial Artifacts Detected</div>
                            <div style="color: #1E3A8A; font-size: 0.875rem;">
                                IR files and program summaries were not found. The conversion will proceed with available artifacts.
                                For best results, ensure your artifacts include IR files from the Analysis Engine.
                            </div>
                        </div>
                    </div>
                </div>
            `;
        }
    }
    
    const reviewContent = `
        ${warningMessage}
        <div class="files-ready-section">
            <div class="files-ready-header">
                <div class="files-ready-icon">📦</div>
                <div class="files-ready-text">
                    <h4>Artifacts Ready</h4>
                    <p>Ready for conversion</p>
                </div>
                <div class="files-ready-count">${analysis.total_files}</div>
            </div>

            <div class="artifact-info-grid">
                <div class="artifact-info-card ${analysis.enriched_manifest ? 'available' : 'missing'}">
                    <div class="artifact-info-icon">${analysis.enriched_manifest ? '✅' : '❌'}</div>
                    <div class="artifact-info-label">Enriched Manifest</div>
                    <div class="artifact-info-status">${analysis.enriched_manifest ? 'Available' : 'Missing'}</div>
                </div>
                <div class="artifact-info-card ${analysis.unified_architecture ? 'available' : 'missing'}">
                    <div class="artifact-info-icon">${analysis.unified_architecture ? '✅' : '❌'}</div>
                    <div class="artifact-info-label">Unified Architecture</div>
                    <div class="artifact-info-status">${analysis.unified_architecture ? 'Available' : 'Missing'}</div>
                </div>
                <div class="artifact-info-card ${analysis.dependency_graph ? 'available' : 'missing'}">
                    <div class="artifact-info-icon">${analysis.dependency_graph ? '✅' : '❌'}</div>
                    <div class="artifact-info-label">Dependency Graph</div>
                    <div class="artifact-info-status">${analysis.dependency_graph ? 'Available' : 'Missing'}</div>
                </div>
            </div>

            <div class="file-type-grid">
                <div class="file-type-card">
                    <div class="file-type-icon" style="background: #3B82F6;">📄</div>
                    <div class="file-type-count">${analysis.ir_files}</div>
                    <div class="file-type-label">IR Files (Programs)</div>
                    ${!hasIRFiles ? '<div style="font-size: 0.75rem; color: #6B7280; margin-top: 0.25rem;">Not found in artifacts</div>' : ''}
                </div>
                <div class="file-type-card">
                    <div class="file-type-icon" style="background: #8B5CF6;">📊</div>
                    <div class="file-type-count">${analysis.program_summaries}</div>
                    <div class="file-type-label">Program Summaries</div>
                    ${!hasSummaries ? '<div style="font-size: 0.75rem; color: #6B7280; margin-top: 0.25rem;">Not found in artifacts</div>' : ''}
                </div>
                <div class="file-type-card">
                    <div class="file-type-icon" style="background: #10B981;">📁</div>
                    <div class="file-type-count">${analysis.total_files}</div>
                    <div class="file-type-label">Total Files</div>
                </div>
            </div>

            ${analysis.cobol_programs && analysis.cobol_programs.length > 0 ? `
                <div class="programs-list-section">
                    <h5>COBOL Programs Detected:</h5>
                    <div class="programs-list">
                        ${analysis.cobol_programs.map(prog => `<span class="program-badge">${prog}</span>`).join('')}
                    </div>
                </div>
            ` : ''}
        </div>
    `;

    document.getElementById('file-review-content').innerHTML = reviewContent;
}

// Analyze file types from selected folder
function analyzeFileTypes(files) {
    const summary = {
        total: files.length,
        cobol: 0,
        copybook: 0,
        jcl: 0,
        other: 0
    };

    files.forEach(file => {
        const ext = '.' + file.name.split('.').pop().toLowerCase();
        if (['.cob', '.cbl', '.cobol'].includes(ext)) {
            summary.cobol++;
        } else if (['.cpy', '.copy', '.ccp'].includes(ext)) {
            summary.copybook++;
        } else if (['.jcl'].includes(ext)) {
            summary.jcl++;
        } else {
            summary.other++;
        }
    });

    return summary;
}

function goBackToFolderUpload() {
    document.getElementById('folder-review').style.display = 'none';
    document.getElementById('folder-info').style.display = 'block';
    document.getElementById('folder-upload-area').style.display = 'block';

    // Reset step title
    const stepTitle = document.getElementById('folder-step-title');
    const stepSubtitle = document.getElementById('folder-step-subtitle');
    if (stepTitle) stepTitle.textContent = 'Step 2: Upload Artifacts';
    if (stepSubtitle) stepSubtitle.textContent = 'Select your COBOL artifacts folder';
}

// Show ZIP Preview - Step 3: Review Files
async function uploadZipAndShowReview() {
    if (!selectedZip) {
        showToast('No ZIP file selected', 'error');
        return;
    }

    const outputNameInput = document.getElementById('zip-output-name');
    let outputName = outputNameInput ? outputNameInput.value.trim() : '';

    if (!outputName) {
        showToast('Please enter an output folder name', 'error');
        outputNameInput?.focus();
        return;
    }

    // Sanitize output name
    outputName = outputName.replace(/[^a-zA-Z0-9_-]/g, '_').toLowerCase();
    if (outputName.length === 0) {
        showToast('Output folder name must contain at least one letter or number', 'error');
        outputNameInput?.focus();
        return;
    }

    try {
        showLoading('Analyzing artifacts...');

        // Create FormData for analysis
        const formData = new FormData();
        formData.append('artifacts_zip', selectedZip);

        // Call analyze-artifacts endpoint
        const response = await fetch('/analyze-artifacts', {
            method: 'POST',
            body: formData
        });

        if (!response.ok) {
            throw new Error('Failed to analyze artifacts');
        }

        const result = await response.json();
        hideLoading();

        if (result.success) {
            // Hide zip info, show review
            document.getElementById('zip-info').style.display = 'none';
            document.getElementById('zip-upload-area').style.display = 'none';

            // Update step title to Step 3
            const stepTitle = document.getElementById('zip-step-title');
            const stepSubtitle = document.getElementById('zip-step-subtitle');
            if (stepTitle) stepTitle.textContent = 'Step 3: Review Artifacts';
            if (stepSubtitle) stepSubtitle.textContent = 'Analysis artifacts have been detected and validated.';

            // Show artifact analysis
            showZipArtifactAnalysis(result.analysis);
            document.getElementById('zip-review').style.display = 'block';
        } else {
            showToast('Failed to analyze artifacts', 'error');
        }

    } catch (error) {
        console.error('Analysis error:', error);
        hideLoading();
        showToast(error.message || 'Failed to analyze artifacts', 'error');
    }
}

// Show artifact analysis for ZIP in Step 3
function showZipArtifactAnalysis(analysis) {
    const hasIRFiles = analysis.ir_files > 0;
    const hasSummaries = analysis.program_summaries > 0;
    const artifactType = analysis.artifact_type || 'unknown';
    
    let warningMessage = '';
    if (!hasIRFiles && !hasSummaries) {
        if (artifactType === 'raw_cobol') {
            warningMessage = `
                <div class="warning-message" style="background: #FEF3C7; border-left: 4px solid #F59E0B; padding: 1rem; margin-bottom: 1rem; border-radius: 6px;">
                    <div style="display: flex; align-items: start; gap: 0.75rem;">
                        <div style="font-size: 1.5rem;">⚠️</div>
                        <div>
                            <div style="font-weight: 600; color: #92400E; margin-bottom: 0.25rem;">Raw COBOL Files Detected</div>
                            <div style="color: #78350F; font-size: 0.875rem;">
                                This appears to be raw COBOL source code. The conversion engine expects pre-processed artifacts from the Analysis Engine.
                                Please run the Analysis Engine first to generate IR files and program summaries.
                            </div>
                        </div>
                    </div>
                </div>
            `;
        } else {
            warningMessage = `
                <div class="info-message" style="background: #DBEAFE; border-left: 4px solid #3B82F6; padding: 1rem; margin-bottom: 1rem; border-radius: 6px;">
                    <div style="display: flex; align-items: start; gap: 0.75rem;">
                        <div style="font-size: 1.5rem;">ℹ️</div>
                        <div>
                            <div style="font-weight: 600; color: #1E40AF; margin-bottom: 0.25rem;">Partial Artifacts Detected</div>
                            <div style="color: #1E3A8A; font-size: 0.875rem;">
                                IR files and program summaries were not found. The conversion will proceed with available artifacts.
                                For best results, ensure your artifacts include IR files from the Analysis Engine.
                            </div>
                        </div>
                    </div>
                </div>
            `;
        }
    }
    
    const reviewContent = `
        ${warningMessage}
        <div class="files-ready-section">
            <div class="files-ready-header">
                <div class="files-ready-icon">📦</div>
                <div class="files-ready-text">
                    <h4>Artifacts Ready</h4>
                    <p>Ready for conversion</p>
                </div>
                <div class="files-ready-count">${analysis.total_files}</div>
            </div>

            <div class="artifact-info-grid">
                <div class="artifact-info-card ${analysis.enriched_manifest ? 'available' : 'missing'}">
                    <div class="artifact-info-icon">${analysis.enriched_manifest ? '✅' : '❌'}</div>
                    <div class="artifact-info-label">Enriched Manifest</div>
                    <div class="artifact-info-status">${analysis.enriched_manifest ? 'Available' : 'Missing'}</div>
                </div>
                <div class="artifact-info-card ${analysis.unified_architecture ? 'available' : 'missing'}">
                    <div class="artifact-info-icon">${analysis.unified_architecture ? '✅' : '❌'}</div>
                    <div class="artifact-info-label">Unified Architecture</div>
                    <div class="artifact-info-status">${analysis.unified_architecture ? 'Available' : 'Missing'}</div>
                </div>
                <div class="artifact-info-card ${analysis.dependency_graph ? 'available' : 'missing'}">
                    <div class="artifact-info-icon">${analysis.dependency_graph ? '✅' : '❌'}</div>
                    <div class="artifact-info-label">Dependency Graph</div>
                    <div class="artifact-info-status">${analysis.dependency_graph ? 'Available' : 'Missing'}</div>
                </div>
            </div>

            <div class="file-type-grid">
                <div class="file-type-card">
                    <div class="file-type-icon" style="background: #3B82F6;">📄</div>
                    <div class="file-type-count">${analysis.ir_files}</div>
                    <div class="file-type-label">IR Files (Programs)</div>
                    ${!hasIRFiles ? '<div style="font-size: 0.75rem; color: #6B7280; margin-top: 0.25rem;">Not found in artifacts</div>' : ''}
                </div>
                <div class="file-type-card">
                    <div class="file-type-icon" style="background: #8B5CF6;">📊</div>
                    <div class="file-type-count">${analysis.program_summaries}</div>
                    <div class="file-type-label">Program Summaries</div>
                    ${!hasSummaries ? '<div style="font-size: 0.75rem; color: #6B7280; margin-top: 0.25rem;">Not found in artifacts</div>' : ''}
                </div>
                <div class="file-type-card">
                    <div class="file-type-icon" style="background: #10B981;">📁</div>
                    <div class="file-type-count">${analysis.total_files}</div>
                    <div class="file-type-label">Total Files</div>
                </div>
            </div>

            ${analysis.cobol_programs && analysis.cobol_programs.length > 0 ? `
                <div class="programs-list-section">
                    <h5>COBOL Programs Detected:</h5>
                    <div class="programs-list">
                        ${analysis.cobol_programs.map(prog => `<span class="program-badge">${prog}</span>`).join('')}
                    </div>
                </div>
            ` : ''}
        </div>
    `;

    document.getElementById('zip-review-content').innerHTML = reviewContent;
}

function goBackToZipUpload() {
    document.getElementById('zip-review').style.display = 'none';
    document.getElementById('zip-info').style.display = 'block';
    document.getElementById('zip-upload-area').style.display = 'block';

    // Reset step title
    const stepTitle = document.getElementById('zip-step-title');
    const stepSubtitle = document.getElementById('zip-step-subtitle');
    if (stepTitle) stepTitle.textContent = 'Step 2: Upload Artifacts';
    if (stepSubtitle) stepSubtitle.textContent = 'Upload a ZIP file containing your COBOL artifacts';
}

// Start Conversions
async function startFolderConversion() {
    if (!selectedFolder || selectedFolder.length === 0) {
        showToast('Please select a folder first', 'error');
        return;
    }

    const outputNameInput = document.getElementById('folder-output-name');
    let outputName = outputNameInput ? outputNameInput.value.trim() : '';

    if (!outputName) {
        showToast('Please enter an output folder name', 'error');
        return;
    }

    // Sanitize output name
    outputName = outputName.replace(/[^a-zA-Z0-9_-]/g, '_').toLowerCase();
    if (outputName.length === 0) {
        showToast('Output folder name must contain at least one letter or number', 'error');
        return;
    }

    try {
        showLoading('Uploading files...');

        // Create FormData
        const formData = new FormData();
        formData.append('output_dir', outputName);

        // Add all files with their relative paths
        for (const file of selectedFolder) {
            const relativePath = file.webkitRelativePath || file.name;
            formData.append('folder_files', file, relativePath);
        }

        // Start conversion
        const response = await fetch('/convert', {
            method: 'POST',
            body: formData
        });

        if (!response.ok) {
            const error = await response.json().catch(() => ({ detail: response.statusText }));
            throw new Error(error.detail || `HTTP ${response.status}`);
        }

        const result = await response.json();
        currentJobId = result.job_id;

        hideLoading();
        showToast('Conversion started!', 'success');

        // Navigate to progress page
        showFolderProgressPage();

        // Start polling for status
        pollJobStatus(currentJobId, 'folder');

    } catch (error) {
        console.error('Conversion error:', error);
        hideLoading();
        showToast(error.message || 'Conversion failed', 'error');
    }
}

// Show folder progress page
function showFolderProgressPage() {
    // Hide review section
    document.getElementById('folder-review').style.display = 'none';
    
    // Update step title
    const stepTitle = document.getElementById('folder-step-title');
    const stepSubtitle = document.getElementById('folder-step-subtitle');
    if (stepTitle) stepTitle.textContent = 'Step 4: Converting';
    if (stepSubtitle) stepSubtitle.textContent = 'Please wait while we convert your COBOL code to Java...';
    
    // Show progress section
    document.getElementById('folder-progress').style.display = 'block';
}

async function startZipConversion() {
    if (!selectedZip) {
        showToast('Please select a ZIP file first', 'error');
        return;
    }

    const outputNameInput = document.getElementById('zip-output-name');
    let outputName = outputNameInput ? outputNameInput.value.trim() : '';

    if (!outputName) {
        showToast('Please enter an output folder name', 'error');
        outputNameInput?.focus();
        return;
    }

    // Sanitize output name
    outputName = outputName.replace(/[^a-zA-Z0-9_-]/g, '_').toLowerCase();
    if (outputName.length === 0) {
        showToast('Output folder name must contain at least one letter or number', 'error');
        outputNameInput?.focus();
        return;
    }

    try {
        showLoading('Uploading ZIP file...');

        // Create FormData
        const formData = new FormData();
        formData.append('output_dir', outputName);
        formData.append('artifacts_zip', selectedZip);

        // Start conversion
        const response = await fetch('/convert', {
            method: 'POST',
            body: formData
        });

        if (!response.ok) {
            const error = await response.json().catch(() => ({ detail: response.statusText }));
            throw new Error(error.detail || `HTTP ${response.status}`);
        }

        const result = await response.json();
        currentJobId = result.job_id;

        hideLoading();
        showToast('Conversion started!', 'success');

        // Navigate to progress page
        showZipProgressPage();

        // Start polling for status
        pollJobStatus(currentJobId, 'zip');

    } catch (error) {
        console.error('Conversion error:', error);
        hideLoading();
        showToast(error.message || 'Conversion failed', 'error');
    }
}

// Show ZIP progress page
function showZipProgressPage() {
    // Hide review section
    document.getElementById('zip-review').style.display = 'none';
    
    // Update step title
    const stepTitle = document.getElementById('zip-step-title');
    const stepSubtitle = document.getElementById('zip-step-subtitle');
    if (stepTitle) stepTitle.textContent = 'Step 4: Converting';
    if (stepSubtitle) stepSubtitle.textContent = 'Please wait while we convert your COBOL code to Java...';
    
    // Show progress section
    document.getElementById('zip-progress').style.display = 'block';
}

// Poll Job Status
async function pollJobStatus(jobId, type) {
    const progressFill = document.getElementById(`${type}-progress-fill`);
    const progressText = document.getElementById(`${type}-progress-text`);
    const progressDetails = document.getElementById(`${type}-progress-details`);

    let progress = 10;
    progressFill.style.width = `${progress}%`;
    progressText.textContent = 'Starting conversion...';

    const interval = setInterval(async () => {
        try {
            const response = await fetch(`/convert/${jobId}`);
            if (!response.ok) {
                throw new Error('Failed to get job status');
            }

            const job = await response.json();

            if (job.status === 'completed') {
                clearInterval(interval);
                progressFill.style.width = '100%';
                progressText.textContent = '✅ Conversion complete!';
                
                // Show results immediately - pass jobId explicitly
                displayConversionResults(job, type, jobId);

            } else if (job.status === 'failed') {
                clearInterval(interval);
                progressFill.style.width = '100%';
                progressFill.style.background = '#EF4444';
                progressText.textContent = '❌ Conversion failed';
                
                if (progressDetails) {
                    progressDetails.innerHTML = `<div style="color: #EF4444; margin-top: 1rem;">Error: ${job.error || 'Unknown error'}</div>`;
                }

                showToast('Conversion failed: ' + (job.error || 'Unknown error'), 'error');

            } else if (job.status === 'running') {
                progress = Math.min(progress + 5, 90);
                progressFill.style.width = `${progress}%`;
                progressText.textContent = `Converting... ${progress}%`;
                
                if (progressDetails && job.started_at) {
                    progressDetails.innerHTML = `<div style="color: #6B7280;">Processing: ${job.started_at}</div>`;
                }
            }

        } catch (error) {
            console.error('Status check error:', error);
            clearInterval(interval);
            showToast('Failed to check conversion status', 'error');
        }
    }, 500); // Reduced to 500ms for fastest possible updates
}

// Display Conversion Results
function displayConversionResults(job, type, jobId) {
    const resultsSection = document.getElementById(`${type}-results`);
    const resultsContent = document.getElementById(`${type}-results-content`);
    const progressSection = document.getElementById(`${type}-progress`);

    if (!resultsSection || !resultsContent) {
        console.error('Results section not found');
        showToast('Conversion completed! Check the output directory.', 'success');
        return;
    }

    // Hide progress, show results
    if (progressSection) progressSection.style.display = 'none';

    const summary = job.summary ? JSON.parse(job.summary) : {};
    const outputDir = job.output_dir || 'N/A';
    const downloadUrl = job.download_url || `/download/${jobId}`;

    // Fetch the structure - pass jobId
    fetchConversionStructure(jobId, resultsContent, outputDir, downloadUrl, summary);
}

// Fetch and display conversion structure
async function fetchConversionStructure(jobId, resultsContent, outputDir, downloadUrl, summary) {
    console.log('Fetching structure for job:', jobId);
    
    try {
        const response = await fetch(`/convert/${jobId}/structure`);
        console.log('Structure response status:', response.status);
        
        if (!response.ok) {
            const errorText = await response.text();
            console.error('Structure fetch failed:', errorText);
            throw new Error('Failed to fetch structure');
        }
        
        const structure = await response.json();
        console.log('Structure data:', structure);
        
        resultsContent.innerHTML = `
            <div style="padding: 1.5rem; background: #F0F9FF; border-radius: 8px; margin-bottom: 1rem; border-left: 4px solid #3B82F6;">
                <h3 style="margin: 0 0 1rem 0; color: #1E40AF; font-size: 1.25rem;">✅ Conversion Completed Successfully!</h3>
                
                <div style="background: white; padding: 1rem; border-radius: 6px; margin-bottom: 1rem;">
                    <div style="font-size: 0.875rem; color: #6B7280; margin-bottom: 0.5rem;">Output Directory</div>
                    <div style="font-family: monospace; font-size: 0.875rem; color: #1F2937; word-break: break-all;">${outputDir}</div>
                </div>

                <!-- Project Statistics -->
                <div style="display: grid; grid-template-columns: repeat(4, 1fr); gap: 0.75rem; margin-bottom: 1rem;">
                    <div style="background: white; padding: 0.75rem; border-radius: 6px; text-align: center;">
                        <div style="font-size: 1.5rem; font-weight: 700; color: #3B82F6;">${structure.modules.length}</div>
                        <div style="font-size: 0.75rem; color: #6B7280;">Modules</div>
                    </div>
                    <div style="background: white; padding: 0.75rem; border-radius: 6px; text-align: center;">
                        <div style="font-size: 1.5rem; font-weight: 700; color: #8B5CF6;">${structure.total_classes}</div>
                        <div style="font-size: 0.75rem; color: #6B7280;">Classes</div>
                    </div>
                    <div style="background: white; padding: 0.75rem; border-radius: 6px; text-align: center;">
                        <div style="font-size: 1.5rem; font-weight: 700; color: #10B981;">${structure.total_services}</div>
                        <div style="font-size: 0.75rem; color: #6B7280;">Services</div>
                    </div>
                    <div style="background: white; padding: 0.75rem; border-radius: 6px; text-align: center;">
                        <div style="font-size: 1.5rem; font-weight: 700; color: #F59E0B;">${structure.total_entities}</div>
                        <div style="font-size: 0.75rem; color: #6B7280;">Entities/DTOs</div>
                    </div>
                </div>

                <!-- Module Structure Tree -->
                <div style="background: white; padding: 1rem; border-radius: 6px; margin-bottom: 1rem;">
                    <h4 style="margin: 0 0 0.75rem 0; font-size: 0.875rem; color: #1F2937; font-weight: 600;">📦 Project Structure</h4>
                    <div style="font-family: monospace; font-size: 0.75rem;">
                        ${generateStructureTree(structure)}
                    </div>
                </div>
                
                <div style="margin-top: 1.5rem; display: flex; gap: 1rem;">
                    <a href="${downloadUrl}" 
                       style="display: inline-block; padding: 0.75rem 1.5rem; background: #3B82F6; color: white; 
                              text-decoration: none; border-radius: 8px; font-weight: 500; text-align: center; flex: 1;">
                        📥 Download Converted Java Code
                    </a>
                    <button onclick="location.reload()" 
                            style="padding: 0.75rem 1.5rem; background: #6B7280; color: white; border: none;
                                   border-radius: 8px; font-weight: 500; cursor: pointer; flex: 1;">
                        🔄 Convert Another Project
                    </button>
                </div>
            </div>
        `;
        
        const resultsSection = resultsContent.closest('.results-section');
        if (resultsSection) resultsSection.style.display = 'block';
        
    } catch (error) {
        console.error('Failed to fetch structure:', error);
        // Fallback to simple display
        displaySimpleResults(resultsContent, outputDir, downloadUrl, summary);
    }
}

// Generate structure tree HTML
function generateStructureTree(structure) {
    let html = `<div style="color: #3B82F6; margin-bottom: 0.5rem;">📁 ${structure.project_name}/</div>`;
    
    structure.modules.forEach((module, idx) => {
        const isLast = idx === structure.modules.length - 1;
        const prefix = isLast ? '└── ' : '├── ';
        const childPrefix = isLast ? '    ' : '│   ';
        
        html += `<div style="color: #8B5CF6; margin-left: 1rem;">${prefix}📦 ${module.name}/ <span style="color: #6B7280;">(${module.file_count} files)</span></div>`;
        
        // Show packages
        const packages = Object.keys(module.packages).sort();
        packages.forEach((pkg, pkgIdx) => {
            const isPkgLast = pkgIdx === packages.length - 1;
            const pkgPrefix = isPkgLast ? '└── ' : '├── ';
            const pkgChildPrefix = isPkgLast ? '    ' : '│   ';
            
            html += `<div style="color: #10B981; margin-left: 2rem;">${childPrefix}${pkgPrefix}📂 ${pkg}/</div>`;
            
            // Show classes in package
            const classes = module.packages[pkg];
            classes.forEach((cls, clsIdx) => {
                const isClsLast = clsIdx === classes.length - 1;
                const clsPrefix = isClsLast ? '└── ' : '├── ';
                const icon = getClassIcon(cls.type);
                
                html += `<div style="color: #6B7280; margin-left: 3rem;">${childPrefix}${pkgChildPrefix}${clsPrefix}${icon} ${cls.name}.java</div>`;
            });
        });
    });
    
    return html;
}

// Get icon for class type
function getClassIcon(type) {
    const icons = {
        'service': '⚙️',
        'repository': '🗄️',
        'entity': '📊',
        'exception': '📄',
        'mapper': '🔄',
        'application': '🚀',
        'config': '⚙️',
        'class': '📄'
    };
    return icons[type] || '📄';
}

// Fallback simple display
function displaySimpleResults(resultsContent, outputDir, downloadUrl, summary) {
    resultsContent.innerHTML = `
        <div style="padding: 1.5rem; background: #F0F9FF; border-radius: 8px; margin-bottom: 1rem; border-left: 4px solid #3B82F6;">
            <h3 style="margin: 0 0 1rem 0; color: #1E40AF; font-size: 1.25rem;">✅ Conversion Completed Successfully!</h3>
            
            <div style="background: white; padding: 1rem; border-radius: 6px; margin-bottom: 1rem;">
                <div style="font-size: 0.875rem; color: #6B7280; margin-bottom: 0.5rem;">Output Directory</div>
                <div style="font-family: monospace; font-size: 0.875rem; color: #1F2937; word-break: break-all;">${outputDir}</div>
            </div>

            ${summary.modules_generated ? `
                <div style="background: white; padding: 1rem; border-radius: 6px; margin-bottom: 1rem;">
                    <div style="font-size: 0.875rem; color: #6B7280; margin-bottom: 0.5rem;">Modules Generated</div>
                    <div style="font-size: 1.5rem; font-weight: 600; color: #1F2937;">${summary.modules_generated}</div>
                </div>
            ` : ''}

            ${summary.files_processed ? `
                <div style="background: white; padding: 1rem; border-radius: 6px; margin-bottom: 1rem;">
                    <div style="font-size: 0.875rem; color: #6B7280; margin-bottom: 0.5rem;">Files Processed</div>
                    <div style="font-size: 1.5rem; font-weight: 600; color: #1F2937;">${summary.files_processed}</div>
                </div>
            ` : ''}
            
            <div style="margin-top: 1.5rem; display: flex; gap: 1rem;">
                <a href="${downloadUrl}" 
                   style="display: inline-block; padding: 0.75rem 1.5rem; background: #3B82F6; color: white; 
                          text-decoration: none; border-radius: 8px; font-weight: 500; text-align: center; flex: 1;">
                    📥 Download Converted Java Code
                </a>
                <button onclick="location.reload()" 
                        style="padding: 0.75rem 1.5rem; background: #6B7280; color: white; border: none;
                               border-radius: 8px; font-weight: 500; cursor: pointer; flex: 1;">
                    🔄 Convert Another Project
                </button>
            </div>
        </div>
    `;
    
    const resultsSection = resultsContent.closest('.results-section');
    if (resultsSection) resultsSection.style.display = 'block';
    showToast('✅ Conversion completed successfully!', 'success');
}

// Utility Functions
function formatFileSize(bytes) {
    if (bytes === 0) return '0 Bytes';
    const k = 1024;
    const sizes = ['Bytes', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return Math.round(bytes / Math.pow(k, i) * 100) / 100 + ' ' + sizes[i];
}

function getFileIcon(filename) {
    const ext = filename.split('.').pop().toLowerCase();
    const iconMap = {
        'cob': '📄',
        'cbl': '📄',
        'cobol': '📄',
        'jcl': '📋',
        'cpy': '📑',
        'ccp': '📑',
        'sqb': '🗄️',
        'pco': '📄',
        'txt': '📝',
        'xml': '📰',
        'json': '📊',
        'yaml': '📋',
        'yml': '📋'
    };
    return iconMap[ext] || '📄';
}

function showLoading(message = 'Processing...') {
    const overlay = document.getElementById('loading-overlay');
    const messageEl = document.getElementById('loading-message');
    if (overlay) {
        overlay.style.display = 'flex';
        if (messageEl) messageEl.textContent = message;
    }
}

function hideLoading() {
    const overlay = document.getElementById('loading-overlay');
    if (overlay) {
        overlay.style.display = 'none';
    }
}

function showToast(message, type = 'info') {
    const container = document.getElementById('toast-container');
    if (!container) return;

    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;

    container.appendChild(toast);

    // Auto-remove after 3 seconds (reduced from 5)
    setTimeout(() => {
        toast.style.animation = 'slideOut 0.3s ease';
        setTimeout(() => {
            container.removeChild(toast);
        }, 300);
    }, 3000);
}

// Add slideOut animation
const style = document.createElement('style');
style.textContent = `
    @keyframes slideOut {
        from {
            transform: translateX(0);
            opacity: 1;
        }
        to {
            transform: translateX(100%);
            opacity: 0;
        }
    }
`;
document.head.appendChild(style);
