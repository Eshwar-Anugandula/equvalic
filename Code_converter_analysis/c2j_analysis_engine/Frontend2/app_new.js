// shiftScripts - Main Application Logic
// Modern, Clean Navigation and State Management

// State Management
let currentPage = 'homepage';
let selectedFile = null;
let selectedFolder = null;
let currentProjectId = null;

// Initialize on DOM load
document.addEventListener('DOMContentLoaded', () => {
    initializeApp();
    setupDragAndDrop();
});

// Initialize Application
function initializeApp() {
    // Set homepage as active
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
}

// Page Navigation
function showPage(pageId) {
    // Hide all pages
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

function showCodeConversion() {
    showPage('conversion-page');
}

function showCodeOptimization() {
    showToast('Code Optimization coming soon!', 'info');
    // TODO: Implement optimization page
}

function showSingleFileUpload() {
    showPage('single-file-page');
}

function showFolderUpload() {
    showPage('folder-page');
}

// Reset Application State
function resetState() {
    selectedFile = null;
    selectedFolder = null;
    currentProjectId = null;
    
    // Reset file info displays
    document.getElementById('single-file-info').style.display = 'none';
    document.getElementById('folder-info').style.display = 'none';
    document.getElementById('single-file-progress').style.display = 'none';
    document.getElementById('folder-progress').style.display = 'none';
    document.getElementById('single-file-results').style.display = 'none';
    document.getElementById('folder-results').style.display = 'none';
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
    const validExtensions = ['.cob', '.cbl', '.cobol'];
    const fileExtension = '.' + file.name.split('.').pop().toLowerCase();
    
    if (!validExtensions.includes(fileExtension)) {
        showToast('Please upload a valid COBOL file (.cob, .cbl, .cobol)', 'error');
        return;
    }
    
    selectedFile = file;
    
    // Display file info
    document.getElementById('single-file-name').textContent = file.name;
    document.getElementById('single-file-size').textContent = formatFileSize(file.size);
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
    // Filter COBOL files
    const validExtensions = ['.cob', '.cbl', '.cobol'];
    const cobolFiles = files.filter(file => {
        const ext = '.' + file.name.split('.').pop().toLowerCase();
        return validExtensions.includes(ext);
    });
    
    if (cobolFiles.length === 0) {
        showToast('No COBOL files found in the folder', 'error');
        return;
    }
    
    selectedFolder = cobolFiles;
    
    // Display folder info
    const folderName = files[0].webkitRelativePath ? files[0].webkitRelativePath.split('/')[0] : 'Selected Folder';
    document.getElementById('folder-name').textContent = folderName;
    document.getElementById('folder-file-count').textContent = `${cobolFiles.length} COBOL file${cobolFiles.length > 1 ? 's' : ''} found`;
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
        
        // Create project
        const projectName = `single_file_${Date.now()}`;
        const projectResult = await apiClient.createProject(projectName);
        
        if (!projectResult.success) {
            throw new Error(projectResult.error || 'Failed to create project');
        }
        
        currentProjectId = projectResult.project_id;
        
        // Upload file
        showLoading('Uploading file...');
        const uploadResult = await apiClient.uploadFile(currentProjectId, selectedFile);
        
        if (!uploadResult.success) {
            throw new Error(uploadResult.error || 'Failed to upload file');
        }
        
        // Start conversion
        showLoading('Starting conversion...');
        document.getElementById('single-file-info').style.display = 'none';
        document.getElementById('single-file-progress').style.display = 'block';
        
        const conversionResult = await apiClient.startConversion(currentProjectId, selectedFile.name);
        
        if (!conversionResult.success) {
            throw new Error(conversionResult.error || 'Conversion failed');
        }
        
        // Monitor progress
        monitorConversionProgress(currentProjectId, 'single-file');
        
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
        
        // Get API client
        const apiClient = getApiClient();
        
        // Create project
        const projectName = `folder_${Date.now()}`;
        const projectResult = await apiClient.createProject(projectName);
        
        if (!projectResult.success) {
            throw new Error(projectResult.error || 'Failed to create project');
        }
        
        currentProjectId = projectResult.project_id;
        
        // Upload folder (all files)
        showLoading(`Uploading ${selectedFolder.length} files...`);
        const uploadPromises = selectedFolder.map(file => 
            apiClient.uploadFile(currentProjectId, file)
        );
        
        await Promise.all(uploadPromises);
        
        // Start batch conversion
        showLoading('Starting batch conversion...');
        document.getElementById('folder-info').style.display = 'none';
        document.getElementById('folder-progress').style.display = 'block';
        
        // Use uploadDirectory for folder upload
        showLoading('Uploading folder...');
        const uploadResult = await apiClient.uploadDirectory(currentProjectId, selectedFolder);
        
        if (!uploadResult.success) {
            throw new Error(uploadResult.error || 'Failed to upload folder');
        }
        
        // Start batch conversion
        const batchResult = await apiClient.startBatchConversion(currentProjectId, {
            auto_convert: true
        });
        
        if (!batchResult.success) {
            throw new Error(batchResult.error || 'Batch conversion failed');
        }
        
        // Monitor batch progress
        monitorBatchProgress(currentProjectId);
        
    } catch (error) {
        console.error('Batch conversion error:', error);
        showToast(error.message || 'Batch conversion failed', 'error');
        hideLoading();
        document.getElementById('folder-progress').style.display = 'none';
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
                    <a href="/api/v1/cobol/${projectId}/download" target="_blank" 
                       style="display: inline-block; padding: 0.75rem 1.5rem; background: #3B82F6; color: white; 
                              text-decoration: none; border-radius: 8px; font-weight: 500;">
                        Download Converted Code
                    </a>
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
                    <a href="/api/v1/cobol/${projectId}/download" target="_blank" 
                       style="display: inline-block; padding: 0.75rem 1.5rem; background: #3B82F6; color: white; 
                              text-decoration: none; border-radius: 8px; font-weight: 500;">
                        Download Converted Code
                    </a>
                </div>
            `;
        } else {
            resultsContent.innerHTML = `
                <div style="padding: 1rem; background: #FEF2F2; border-radius: 8px; color: #EF4444;">
                    <p><strong>Error:</strong> ${status.error || 'Unknown error'}</p>
                </div>
            `;
        }
        
        resultsSection.style.display = 'block';
    } catch (error) {
        console.error('Error fetching batch results:', error);
        showToast('Failed to fetch batch conversion results', 'error');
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

function showToast(message, type = 'success') {
    const container = document.getElementById('toast-container');
    if (!container) return;
    
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;
    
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
    if (typeof window !== 'undefined' && window.apiClient) {
        return window.apiClient;
    }
    try {
        if (typeof apiClient !== 'undefined' && apiClient !== null) {
            return apiClient;
        }
    } catch (e) {
        // apiClient not in scope
    }
    const APIClientClass = (typeof window !== 'undefined' && window.APIClient) ? window.APIClient :
                          (typeof APIClient !== 'undefined' ? APIClient : undefined);
    
    if (APIClientClass) {
        const client = new APIClientClass();
        if (typeof window !== 'undefined') {
            window.apiClient = client;
        }
        return client;
    }
    throw new Error('API Client not available. Please ensure api.js is loaded.');
}

// Make functions globally accessible
window.showHomepage = showHomepage;
window.showProducts = showProducts;
window.showCodeConversion = showCodeConversion;
window.showCodeOptimization = showCodeOptimization;
window.showSingleFileUpload = showSingleFileUpload;
window.showFolderUpload = showFolderUpload;
window.handleSingleFileSelect = handleSingleFileSelect;
window.handleFolderSelect = handleFolderSelect;
window.startSingleFileConversion = startSingleFileConversion;
window.startFolderConversion = startFolderConversion;
