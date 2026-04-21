// API Integration Layer for FastAPI Backend
console.log('🚀 [API] api.js script starting to load...');

// API base URL is now loaded from config.js (environment-based)
// Use relative path so nginx routes correctly to the appropriate backend
console.log('🔧 [API] window.APP_CONFIG:', window.APP_CONFIG);
const API_BASE_URL = window.APP_CONFIG?.API_BASE_URL || '/api/v1';
console.log('✅ [API] API_BASE_URL set to:', API_BASE_URL);

// Helper function to get auth service URL - DISABLED (no authentication)
function getAuthServiceUrl() {
    // No auth service needed - return empty string
    return '';
}

console.log('🔧 [API] Defining APIClient class...');

class APIClient {
    constructor() {
        this.baseURL = API_BASE_URL;
        // Don't call getAuthServiceUrl() here - call it dynamically when needed
        // This ensures window.location is fully set
        this.currentProjectId = null;
        this.conversionType = null; // Will be set based on user selection
    }
    
    // Get auth service URL dynamically (called when needed) - DISABLED
    getAuthServiceBaseUrl() {
        // No auth service needed - return empty string
        return '';
    }
    
    // Get API prefix based on conversion type
    getApiPrefix() {
        if (!this.conversionType) {
            // Get from config
            const currentType = window.APP_CONFIG?.getCurrentConversionType();
            this.conversionType = currentType;
        }
        return this.conversionType?.apiPrefix || '/cobol'; // Default to COBOL
    }
    
    // Set conversion type
    setConversionType(typeId) {
        if (window.APP_CONFIG?.setCurrentConversionType(typeId)) {
            const currentType = window.APP_CONFIG?.getCurrentConversionType();
            this.conversionType = currentType;
            return true;
        }
        return false;
    }
    
    // Get current conversion type
    getConversionType() {
        if (!this.conversionType) {
            this.conversionType = window.APP_CONFIG?.getCurrentConversionType();
        }
        return this.conversionType;
    }

    getAuthToken() {
        return typeof localStorage !== 'undefined' ? localStorage.getItem('shiftscripts_session_id') : null;
    }

    getAuthHeaders() {
        const headers = {
            'Content-Type': 'application/json',
        };
        const sessionId = this.getAuthToken();
        if (sessionId) {
            headers['X-Session-ID'] = sessionId;
        }
        return headers;
    }

    async request(endpoint, options = {}) {
        const url = `${this.baseURL}${endpoint}`;
        const defaultOptions = {
            headers: this.getAuthHeaders(),
        };

        const config = { ...defaultOptions, ...options };
        
        // Merge headers properly
        if (options.headers) {
            config.headers = { ...config.headers, ...options.headers };
        }
        
        console.log('📤 [API] Request:', {
            method: config.method || 'GET',
            url: url,
            endpoint: endpoint,
            baseURL: this.baseURL,
            hasToken: !!this.getAuthToken(),
            headers: Object.keys(config.headers)
        });
        
        try {
            const response = await fetch(url, config);
            
            console.log('📥 [API] Response:', {
                status: response.status,
                statusText: response.statusText,
                ok: response.ok,
                url: response.url,
                headers: Object.fromEntries(response.headers.entries())
            });
            
            // Handle 401 Unauthorized: clear session so UI can show login
            if (response.status === 401) {
                console.error('❌ [API] 401 Unauthorized');
                if (typeof localStorage !== 'undefined') {
                    localStorage.removeItem('shiftscripts_session_id');
                    if (typeof updateAuthButtons === 'function') updateAuthButtons();
                }
                throw new Error('Unauthorized');
            }
            
            if (!response.ok) {
                const error = await response.json().catch(() => ({ detail: response.statusText }));
                console.error('❌ [API] Response not OK:', error);
                throw new Error(error.detail || `HTTP ${response.status}`);
            }

            const contentType = response.headers.get('content-type');
            if (contentType && contentType.includes('application/json')) {
                const data = await response.json();
                console.log('✅ [API] Request success:', data);
                return data;
            }
            
            const text = await response.text();
            console.log('✅ [API] Request success (text):', text.substring(0, 100));
            return text;
        } catch (error) {
            console.error('❌ [API] Request error:', error);
            throw error;
        }
    }

    // Authentication methods (disabled - no login required)
    async getCurrentUser() {
        // Return a default user object (no authentication required)
        return {
            id: 'guest',
            name: 'Guest User',
            email: 'guest@example.com'
        };
    }

    async logout() {
        const sessionId = this.getAuthToken();
        if (sessionId) {
            try {
                await fetch(`${this.baseURL}/auth/logout`, {
                    method: 'POST',
                    headers: this.getAuthHeaders(),
                });
            } catch (e) {
                console.warn('Logout API call failed:', e);
            }
        }
        localStorage.removeItem('shiftscripts_session_id');
        localStorage.removeItem('auth_token');
        localStorage.removeItem('user');
        document.cookie = 'shiftscripts_session_id=; path=/; max-age=0';
        if (typeof updateAuthButtons === 'function') updateAuthButtons();
    }

    // Project Management (always uses /projects, not conversion type prefix)
    async createProject(name, description = '') {
        console.log('📝 [FRONTEND] Creating project:', {
            projectName: name,
            description: description,
            fullUrl: `${this.baseURL}/projects`
        });
        const response = await this.request(`/projects`, {
            method: 'POST',
            body: JSON.stringify({ name, description }),
        });
        console.log('✅ [FRONTEND] Project created:', {
            projectId: response.project_id,
            projectName: response.name,
            status: response.status
        });
        this.currentProjectId = response.project_id;
        return response;
    }

    async listProjects() {
        console.log('📋 [FRONTEND] Listing projects:', {
            fullUrl: `${this.baseURL}/projects`
        });
        try {
            const projects = await this.request(`/projects`);
            console.log('✅ [FRONTEND] Projects loaded:', projects);
            return projects;
        } catch (error) {
            console.error('❌ [FRONTEND] Failed to list projects:', error);
            throw error;
        }
    }

    async getProject(projectId) {
        return await this.request(`/projects/${projectId}`);
    }

    async getProjectStatus(projectId) {
        return await this.request(`/projects/${projectId}/status`);
    }

    // File Management (always uses /projects, not conversion type prefix)
    async uploadFile(projectId, file) {
        console.log('📤 [FRONTEND] Uploading file:', {
            projectId: projectId,
            fileName: file.name,
            fileSize: file.size,
            fileType: file.type,
            uploadUrl: `${this.baseURL}/projects/${projectId}/files/upload`
        });
        const formData = new FormData();
        formData.append('file', file);

        const headers = {};
        const sessionId = this.getAuthToken();
        if (sessionId) headers['X-Session-ID'] = sessionId;

        const response = await fetch(`${this.baseURL}/projects/${projectId}/files/upload`, {
            method: 'POST',
            headers: headers,
            body: formData,
        });

        if (response.status === 401) {
            if (typeof localStorage !== 'undefined') { localStorage.removeItem('shiftscripts_session_id'); if (typeof updateAuthButtons === 'function') updateAuthButtons(); }
            throw new Error('Unauthorized');
        }

        if (!response.ok) {
            const error = await response.json().catch(() => ({ detail: response.statusText }));
            console.error('❌ [FRONTEND] File upload failed:', {
                status: response.status,
                statusText: response.statusText,
                error: error
            });
            throw new Error(error.detail || `HTTP ${response.status}`);
        }

        const result = await response.json();
        console.log('✅ [FRONTEND] File uploaded successfully:', {
            fileId: result.file_id,
            fileName: result.filename,
            fileSize: result.file_size,
            projectId: result.project_id,
            uploadedAt: result.uploaded_at
        });
        return result;
    }

    async listFiles(projectId) {
        return await this.request(`/projects/${projectId}/files`);
    }

    async getFile(projectId, fileId) {
        return await this.request(`/projects/${projectId}/files/${fileId}`);
    }

    async downloadFile(projectId, fileId) {
        const headers = {};
        const sessionId = this.getAuthToken();
        if (sessionId) headers['X-Session-ID'] = sessionId;

        const response = await fetch(`${this.baseURL}/projects/${projectId}/files/${fileId}/download`, {
            headers: headers
        });

        if (response.status === 401) {
            if (typeof localStorage !== 'undefined') { localStorage.removeItem('shiftscripts_session_id'); if (typeof updateAuthButtons === 'function') updateAuthButtons(); }
            throw new Error('Unauthorized');
        }

        if (!response.ok) throw new Error('Download failed');
        return await response.blob();
    }

    async uploadDirectory(projectId, files) {
        console.log('📤 [FRONTEND] Uploading directory:', {
            projectId: projectId,
            fileCount: files.length,
            uploadUrl: `${this.baseURL}/projects/${projectId}/files/upload-directory`
        });

        const formData = new FormData();

        // Add all files and their relative paths
        for (const file of files) {
            formData.append('files', file);
            // Use webkitRelativePath if available, otherwise use just the filename
            const relativePath = file.webkitRelativePath || file.name;
            formData.append('paths', relativePath);
        }

        const headers = {};
        const sessionId = this.getAuthToken();
        if (sessionId) headers['X-Session-ID'] = sessionId;

        const response = await fetch(`${this.baseURL}/projects/${projectId}/files/upload-directory`, {
            method: 'POST',
            headers: headers,
            body: formData,
        });

        if (response.status === 401) {
            if (typeof localStorage !== 'undefined') { localStorage.removeItem('shiftscripts_session_id'); if (typeof updateAuthButtons === 'function') updateAuthButtons(); }
            throw new Error('Unauthorized');
        }

        if (!response.ok) {
            const error = await response.json().catch(() => ({ detail: response.statusText }));
            console.error('❌ [FRONTEND] Directory upload failed:', {
                status: response.status,
                statusText: response.statusText,
                error: error
            });
            throw new Error(error.detail || `HTTP ${response.status}`);
        }

        const result = await response.json();
        console.log('✅ [FRONTEND] Directory uploaded successfully:', {
            totalFiles: result.total_files,
            projectId: result.project_id,
            uploadType: result.upload_type
        });
        return result;
    }

    async getProjectFilesSummary(projectId) {
        const headers = {};
        const sessionId = this.getAuthToken();
        if (sessionId) headers['X-Session-ID'] = sessionId;
        const response = await fetch(`${this.baseURL}/projects/${projectId}/files/summary`, { headers });
        if (response.status === 401) {
            if (typeof localStorage !== 'undefined') { localStorage.removeItem('shiftscripts_session_id'); if (typeof updateAuthButtons === 'function') updateAuthButtons(); }
            throw new Error('Unauthorized');
        }
        if (response.status === 404) throw new Error('Project not found');
        if (!response.ok) throw new Error(await response.text().catch(() => 'Failed to get file summary'));
        return response.json();
    }

    async convertGithubRepo(payload) {
        console.log('🌐 [FRONTEND] Converting GitHub repo:', payload);
        const headers = { 'Content-Type': 'application/json' };
        const sessionId = this.getAuthToken();
        if (sessionId) headers['X-Session-ID'] = sessionId;
        const response = await fetch(`${this.baseURL}/cobol/github/convert`, {
            method: 'POST',
            headers,
            body: JSON.stringify(payload)
        });
        if (response.status === 401) {
            if (typeof localStorage !== 'undefined') { localStorage.removeItem('shiftscripts_session_id'); if (typeof updateAuthButtons === 'function') updateAuthButtons(); }
            throw new Error('Unauthorized');
        }
        if (!response.ok) {
            const errorText = await response.text();
            console.error('❌ [FRONTEND] GitHub conversion failed:', errorText);
            throw new Error(errorText || 'GitHub conversion failed');
        }
        const result = await response.json();
        console.log('✅ [FRONTEND] GitHub conversion started:', result);
        return result;
    }

    async startBatchConversion(projectId, options = {}) {
        console.log('🔄 [FRONTEND] Starting batch conversion:', {
            projectId: projectId,
            options: options
        });

        const payload = {
            parallel_processing: options.parallel_processing !== false,
            max_workers: options.max_workers || 4
        };

        // Create AbortController with a very long timeout (24 hours)
        // This is a long-running operation that can take several minutes to hours for large codebases
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 24 * 60 * 60 * 1000); // 24 hours

        try {
            const headers = { 'Content-Type': 'application/json' };
            const sessionId = this.getAuthToken();
            if (sessionId) headers['X-Session-ID'] = sessionId;
            const response = await fetch(`${this.baseURL}/cobol/${projectId}/convert-batch`, {
                method: 'POST',
                headers,
                body: JSON.stringify(payload),
                signal: controller.signal
            });

            clearTimeout(timeoutId);

            if (response.status === 401) {
                if (typeof localStorage !== 'undefined') { localStorage.removeItem('shiftscripts_session_id'); if (typeof updateAuthButtons === 'function') updateAuthButtons(); }
                throw new Error('Unauthorized');
            }

            if (!response.ok) {
                const error = await response.json().catch(() => ({ detail: response.statusText }));
                console.error('❌ [FRONTEND] Batch conversion failed:', {
                    status: response.status,
                    statusText: response.statusText,
                    error: error
                });
                throw new Error(error.detail || `HTTP ${response.status}: Batch conversion failed`);
            }

            const result = await response.json();
            console.log('✅ [FRONTEND] Batch conversion completed:', {
                filesProcessed: result.files_processed,
                modulesGenerated: result.modules_generated,
                outputPath: result.output_path
            });
            return result;
        } catch (error) {
            clearTimeout(timeoutId);
            if (error.name === 'AbortError') {
                throw new Error('Analysis timed out after 24 hours. The operation may still be running on the server.');
            }
            throw error;
        }
    }

    async listProjectFiles(projectId) {
        console.log('📋 [FRONTEND] Listing project files:', { projectId });
        const response = await this.request(`/projects/${projectId}/files/list`);
        console.log('✅ [FRONTEND] Files listed:', { totalFiles: response.total_files });
        return response;
    }

    async selectProjectFile(projectId, fileId) {
        console.log('📌 [FRONTEND] Selecting project file:', { projectId, fileId });

        const headers = {};
        const sessionId = this.getAuthToken();
        if (sessionId) headers['X-Session-ID'] = sessionId;

        const response = await fetch(`${this.baseURL}/projects/${projectId}/files/${fileId}/select`, {
            method: 'POST',
            headers,
        });

        if (response.status === 401) {
            if (typeof localStorage !== 'undefined') { localStorage.removeItem('shiftscripts_session_id'); if (typeof updateAuthButtons === 'function') updateAuthButtons(); }
            throw new Error('Unauthorized');
        }

        if (!response.ok) {
            const error = await response.json().catch(() => ({ detail: response.statusText }));
            console.error('❌ [FRONTEND] File selection failed:', {
                status: response.status,
                error: error
            });
            throw new Error(error.detail || `HTTP ${response.status}`);
        }

        const result = await response.json();
        console.log('✅ [FRONTEND] File selected:', {
            fileId: result.file_id,
            filename: result.filename,
            relativePath: result.relative_path,
            fileSize: result.file_size
        });
        return result;
    }

    // Parsing for COBOL
    async parseCOBOL(projectId, visualizeAST = false) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/parse`, {
            method: 'POST',
            body: JSON.stringify({ visualize_ast: visualizeAST, debug_structure: false }),
        });
    }

    // Backward compatibility alias (for cached JavaScript)
    async parseSAS(projectId, visualizeAST = false) {
        return await this.parseCOBOL(projectId, visualizeAST);
    }

    async getAST(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/ast`);
    }

    async getASTHTML(projectId) {
        const headers = {};
        const sessionId = this.getAuthToken();
        if (sessionId) headers['X-Session-ID'] = sessionId;

        const prefix = this.getApiPrefix();
        const response = await fetch(`${this.baseURL}${prefix}/${projectId}/ast/html`, {
            headers: headers
        });

        if (response.status === 401) {
            if (typeof localStorage !== 'undefined') { localStorage.removeItem('shiftscripts_session_id'); localStorage.removeItem('auth_token'); localStorage.removeItem('user'); if (typeof updateAuthButtons === 'function') updateAuthButtons(); }
            throw new Error('Unauthorized');
        }

        if (!response.ok) {
            const error = await response.json().catch(() => ({ detail: response.statusText }));
            throw new Error(error.detail || `HTTP ${response.status}`);
        }
        // Get text content from HTMLResponse
        return await response.text();
    }

    // Analysis
    async analyzeScript(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/analyze/script`, {
            method: 'POST',
            body: JSON.stringify({ analysis_type: 'script' }),
        });
    }

    async getScriptAnalysis(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/analysis/script`);
    }

    async getAnalysisStatistics(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/analysis/statistics`);
    }

    async analyzeBlocks(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/analyze/blocks`, {
            method: 'POST',
            body: JSON.stringify({ analysis_type: 'blocks' }),
        });
    }

    // Conversion
    async startConversion(projectId, options = {}) {
        const {
            token_threshold = null,
            visualize_ast = false,
            debug_structure = false,
        } = options;

        const prefix = this.getApiPrefix();
        // COBOL uses /convert
        const endpoint = `${prefix}/${projectId}/convert`;
        
        return await this.request(endpoint, {
            method: 'POST',
            body: JSON.stringify({
                token_threshold,
                visualize_ast,
                debug_structure,
            }),
        });
    }

    async getConversionStatus(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/convert/status`);
    }

    async getConvertedCode(projectId) {
        const prefix = this.getApiPrefix();
        // COBOL uses /converted
        const endpoint = `${prefix}/${projectId}/converted`;
        
        console.log('📤 [API] Getting converted code:', {
            projectId: projectId,
            prefix: prefix,
            endpoint: endpoint,
            fullUrl: `${this.baseURL}${endpoint}`
        });
        
        try {
            const response = await this.request(endpoint);
            console.log('📥 [API] Converted code response:', {
                hasCode: !!response.code,
                hasJavaCode: !!response.java_code,
                success: response.success,
                filePath: response.file_path
            });
            
            // Handle different response formats
            if (response.code) {
                return response;
            } else if (response.java_code) {
                return { code: response.java_code, file: response.file_path };
            } else if (response.success && response.data) {
                return { code: response.data, file: response.file_path };
            }
            
            return response;
        } catch (error) {
            console.error('❌ [API] Error getting converted code:', error);
            throw error;
        }
    }

    async getProgramSummary(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/summary`);
    }

    async getIR(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/ir`);
    }

    async getBlueprint(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/blueprint`);
    }

    async getTargetPreview(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/target-preview`);
    }

    async getAllConvertedCode(projectId) {
        const prefix = this.getApiPrefix();
        const endpoint = `${prefix}/${projectId}/converted/all`;
        return await this.request(endpoint);
    }

    // Pipeline
    async runPipeline(projectId, options = {}) {
        const {
            analyze_issues = false,
            refine_code = false,
            lint_code = true,
            generate_tests = false,
            max_refinement_iterations = 3,
            token_threshold = 40000,
        } = options;

        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/pipeline/run/sync`, {
            method: 'POST',
            body: JSON.stringify({
                analyze_issues,
                refine_code,
                lint_code,
                fix_code: lint_code,
                generate_tests,
                max_refinement_iterations,
                token_threshold,
            }),
        });
    }

    async getPipelineStatus(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/pipeline/status`);
    }

    // Refinement
    async runRefinement(projectId, maxIterations = 3) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/refine/sync`, {
            method: 'POST',
            body: JSON.stringify({
                max_iterations: maxIterations,
                analyze_issues_first: true,
            }),
        });
    }

    async getRefinementStatus(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/refine/status`);
    }

    async getRefinedCode(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/refine/code`);
    }

    async getAllRefinedCode(projectId) {
        const prefix = this.getApiPrefix();
        const endpoint = `${prefix}/${projectId}/refine/all`;
        return await this.request(endpoint);
    }

    // Issues Analysis
    async analyzeIssues(projectId, analyzeConverted = true, analyzeRefined = false) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/issues/analyze`, {
            method: 'POST',
            body: JSON.stringify({
                analyze_converted: analyzeConverted,
                analyze_refined: analyzeRefined,
            }),
        });
    }

    async getIssuesAnalysis(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/issues/analysis`);
    }

    // Unit Tests
    async generateUnitTests(projectId, chunkCode = true) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/tests/generate`, {
            method: 'POST',
            body: JSON.stringify({
                chunk_code: chunkCode,
            }),
        });
    }

    async getTestGenerationStatus(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/tests/status`);
    }

    async getTestFiles(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/tests/files`);
    }

    // Synthetic Data Generation
    async generateSyntheticData(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/synthetic-data/generate`, {
            method: 'POST',
            body: JSON.stringify({}),
        });
    }

    async getSyntheticData(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/synthetic-data`);
    }

    // Test Execution & Comparison
    async runTestExecution(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/test-execution/run`, {
            method: 'POST',
            body: JSON.stringify({}),
        });
    }

    async getTestExecutionStatus(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/test-execution/status`);
    }

    // Code Summary Generation
    async generateCodeSummary(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/summary/generate`, {
            method: 'POST',
            body: JSON.stringify({}),
        });
    }

    async getCodeSummary(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/summary`);
    }

    // Code Optimization
    async optimizeCode(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/optimize`, {
            method: 'POST',
            body: JSON.stringify({}),
        });
    }

    async getOptimizedCode(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/optimize/code`);
    }

    async getOptimizationStatus(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/optimize/status`);
    }

    // Chat-based Code Assistant
    async chatWithCodeAssistant(projectId, message, codeContext = null) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/chat`, {
            method: 'POST',
            body: JSON.stringify({
                message: message,
                code_context: codeContext,
            }),
        });
    }

    // Pipeline Observability
    async getPipelineObservability(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/pipeline/observability`);
    }

    async getArtifact(projectId, artifactPath) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/artifacts/${encodeURIComponent(artifactPath)}`);
    }

    async getLogs(projectId, stageId = null) {
        const prefix = this.getApiPrefix();
        const endpoint = stageId 
            ? `${prefix}/${projectId}/logs?stage=${stageId}`
            : `${prefix}/${projectId}/logs`;
        return await this.request(endpoint);
    }

    async retryStage(projectId, stageId, subStageId = null) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/retry`, {
            method: 'POST',
            body: JSON.stringify({ stageId, subStageId }),
        });
    }

    // Code Wiki (Analysis Dashboard) Methods
    async getWikiDashboard(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/wiki/dashboard`);
    }

    async getWikiArchitecture(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/wiki/architecture`);
    }

    async getWikiFileDetail(projectId, fileName) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/wiki/file/${encodeURIComponent(fileName)}`);
    }

    async downloadWikiArtifacts(projectId) {
        const prefix = this.getApiPrefix();
        const url = `${this.baseURL}${prefix}/${projectId}/wiki/download`;
        
        try {
            const response = await fetch(url, {
                method: 'GET',
                headers: this.getAuthHeaders(),
            });

            if (!response.ok) {
                throw new Error(`Download failed: ${response.statusText}`);
            }

            const blob = await response.blob();
            const downloadUrl = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = downloadUrl;
            a.download = `code_wiki_artifacts_${projectId}.zip`;
            document.body.appendChild(a);
            a.click();
            window.URL.revokeObjectURL(downloadUrl);
            document.body.removeChild(a);
            
            return { success: true };
        } catch (error) {
            console.error('Download error:', error);
            throw error;
        }
    }

    async startAnalysis(projectId, options = {}) {
        // Start batch analysis with analysis_only flag
        const payload = {
            parallel_processing: options.parallel_processing !== false,
            max_workers: options.max_workers || 4,
            analysis_only: true  // Only perform analysis, no Java generation
        };

        const headers = { 'Content-Type': 'application/json' };
        const sessionId = this.getAuthToken();
        if (sessionId) headers['X-Session-ID'] = sessionId;
        const response = await fetch(`${this.baseURL}/cobol/${projectId}/convert-batch`, {
            method: 'POST',
            headers,
            body: JSON.stringify(payload)
        });

        if (response.status === 401) {
            if (typeof localStorage !== 'undefined') { localStorage.removeItem('shiftscripts_session_id'); if (typeof updateAuthButtons === 'function') updateAuthButtons(); }
            throw new Error('Unauthorized');
        }

        if (!response.ok) {
            const errorText = await response.text();
            throw new Error(`Analysis failed: ${response.status} - ${errorText}`);
        }

        return await response.json();
    }

    /**
     * Get comprehensive project overview
     * Returns classification, SQL analysis, table usage, and recommendations
     */
    async getProjectOverview(projectId) {
        const prefix = this.getApiPrefix();
        return await this.request(`${prefix}/${projectId}/overview`);
    }

    // ============================================================================
    // ASYNC ANALYSIS JOBS (Production-ready async architecture)
    // ============================================================================

    /**
     * Start an async analysis job
     * Returns immediately with job_id
     */
    async startAnalysisJob(projectId) {
        console.log('🚀 [API] Starting async analysis job for project:', projectId);
        return await this.request(`/analysis?project_id=${projectId}`, {
            method: 'POST'
        });
    }

    /**
     * Get status of an analysis job
     */
    async getJobStatus(jobId) {
        return await this.request(`/analysis/status/${jobId}`);
    }

    /**
     * Get result of a completed analysis job
     */
    async getJobResult(jobId) {
        return await this.request(`/analysis/result/${jobId}`);
    }
}

// Global API client initialization with error handling
console.log('🔧 [API] About to initialize APIClient...');
console.log('🔧 [API] APIClient class type:', typeof APIClient);

try {
    console.log('🔧 [API] Starting APIClient initialization...');
    
    // Always expose the class first (even if instance creation fails)
    window.APIClient = APIClient;
    console.log('✅ [API] APIClient class exposed to window');
    console.log('🔧 [API] window.APIClient type:', typeof window.APIClient);
    
    // Create the instance
    console.log('🔧 [API] Creating APIClient instance...');
    const apiClient = new APIClient();
    console.log('✅ [API] APIClient instance created successfully');
    console.log('🔧 [API] apiClient instance type:', typeof apiClient);
    
    // Make the instance globally accessible
    window.apiClient = apiClient;
    console.log('✅ [API] apiClient instance exposed to window');
    console.log('🔧 [API] window.apiClient type:', typeof window.apiClient);
    
    console.log('🎉 [API] APIClient initialization complete!');
    console.log('🎉 [API] Final check - window.APIClient:', !!window.APIClient, ', window.apiClient:', !!window.apiClient);
} catch (error) {
    console.error('❌ [API] Failed to initialize APIClient:', error);
    console.error('   Error details:', {
        message: error.message,
        stack: error.stack,
        name: error.name
    });
    
    // Even if instance creation failed, ensure the class is available
    if (typeof APIClient !== 'undefined') {
        window.APIClient = APIClient;
        console.warn('⚠️ [API] APIClient class is available, but instance creation failed. App can create instances on demand.');
    } else {
        console.error('❌ [API] CRITICAL: APIClient class is not defined. Check for syntax errors in api.js');
    }
}
