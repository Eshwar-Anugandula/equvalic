/**
 * Artifact Viewer
 * 
 * Displays generated artifacts with appropriate formatting.
 * Supports JSON, Java code, HTML, and text files.
 */

class ArtifactViewer {
  constructor(containerElement, apiClient) {
    this.container = containerElement;
    this.apiClient = apiClient;
    this.currentArtifact = null;
  }

  /**
   * Load and display artifact
   */
  async loadArtifact(projectId, artifactPath) {
    try {
      console.log('📄 Loading artifact:', artifactPath);
      
      // Show loading state
      this._showLoading();
      
      // Fetch artifact content
      const content = await this._fetchArtifactContent(projectId, artifactPath);
      
      // Detect artifact type
      const type = this._detectArtifactType(artifactPath, content);
      
      // Store current artifact
      this.currentArtifact = {
        path: artifactPath,
        type: type,
        content: content,
        size: new Blob([content]).size,
        timestamp: new Date().toISOString()
      };
      
      // Render based on type
      this._renderArtifact();
      
    } catch (error) {
      console.error('❌ Failed to load artifact:', error);
      this._showError(error.message);
    }
  }

  /**
   * Load and display artifact by type (AST, IR, Summary, Blueprint)
   */
  async loadArtifactByType(projectId, artifactType) {
    try {
      console.log('📄 Loading artifact by type:', artifactType);
      
      // Show loading state
      this._showLoading();
      
      let content, type, displayName;
      
      switch (artifactType) {
        case 'ast':
          content = await this.apiClient.getAST(projectId);
          type = 'json';
          displayName = 'Abstract Syntax Tree (AST)';
          break;
        
        case 'ast_html':
          content = await this.apiClient.getASTHTML(projectId);
          type = 'html';
          displayName = 'AST Visualization';
          break;
        
        case 'ir':
          content = await this.apiClient.getIR(projectId);
          type = 'json';
          displayName = 'Intermediate Representation (IR)';
          break;
        
        case 'summary':
          content = await this.apiClient.getProgramSummary(projectId);
          type = 'json';
          displayName = 'Program Summary';
          break;
        
        case 'blueprint':
          content = await this.apiClient.getBlueprint(projectId);
          type = 'json';
          displayName = 'Java Blueprint';
          break;
        
        default:
          throw new Error(`Unknown artifact type: ${artifactType}`);
      }
      
      // Convert object to JSON string if needed
      if (typeof content === 'object') {
        content = JSON.stringify(content, null, 2);
      }
      
      // Store current artifact
      this.currentArtifact = {
        path: displayName,
        type: type,
        content: content,
        size: new Blob([content]).size,
        timestamp: new Date().toISOString(),
        artifactType: artifactType
      };
      
      // Render based on type
      this._renderArtifact();
      
    } catch (error) {
      console.error('❌ Failed to load artifact:', error);
      this._showError(error.message);
    }
  }

  /**
   * Fetch artifact content from backend
   */
  async _fetchArtifactContent(projectId, artifactPath) {
    try {
      const headers = {};
      const sessionId = (this.apiClient && this.apiClient.getAuthToken && this.apiClient.getAuthToken()) || (typeof localStorage !== 'undefined' && localStorage.getItem('shiftscripts_session_id'));
      if (sessionId) headers['X-Session-ID'] = sessionId;
      const response = await fetch(`/api/v1/cobol/${projectId}/artifacts/${encodeURIComponent(artifactPath)}`, { headers });
      if (response.status === 401) {
        if (typeof updateAuthButtons === 'function') updateAuthButtons();
        throw new Error('Unauthorized');
      }
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}: ${response.statusText}`);
      }
      return await response.text();
    } catch (error) {
      // Fallback: try to read from file system if path is accessible
      console.warn('Could not fetch from API, trying direct file access');
      throw error;
    }
  }

  /**
   * Detect artifact type from path and content
   */
  _detectArtifactType(path, content) {
    const extension = path.split('.').pop().toLowerCase();
    
    if (extension === 'json') return 'json';
    if (extension === 'java') return 'java';
    if (extension === 'html' || extension === 'htm') return 'html';
    if (extension === 'txt' || extension === 'log') return 'text';
    
    // Try to detect from content
    try {
      JSON.parse(content);
      return 'json';
    } catch (e) {
      // Not JSON
    }
    
    if (content.includes('<!DOCTYPE') || content.includes('<html')) {
      return 'html';
    }
    
    if (content.includes('public class') || content.includes('package ')) {
      return 'java';
    }
    
    return 'text';
  }

  /**
   * Render artifact based on type
   */
  _renderArtifact() {
    this.container.innerHTML = '';
    
    const viewer = document.createElement('div');
    viewer.className = 'artifact-viewer';
    
    // Header
    const header = this._createHeader();
    viewer.appendChild(header);
    
    // Content
    const content = document.createElement('div');
    content.className = 'artifact-content';
    
    switch (this.currentArtifact.type) {
      case 'json':
        this.renderJSON(this.currentArtifact.content, content);
        break;
      case 'java':
        this.renderJavaCode(this.currentArtifact.content, content);
        break;
      case 'html':
        this.renderHTML(this.currentArtifact.content, content);
        break;
      default:
        this.renderText(this.currentArtifact.content, content);
    }
    
    viewer.appendChild(content);
    this.container.appendChild(viewer);
  }

  /**
   * Create artifact header with metadata and actions
   */
  _createHeader() {
    const header = document.createElement('div');
    header.className = 'artifact-header';
    
    // Title and metadata
    const titleContainer = document.createElement('div');
    
    const title = document.createElement('div');
    title.className = 'artifact-title';
    title.textContent = this._getFileName(this.currentArtifact.path);
    titleContainer.appendChild(title);
    
    const metadata = document.createElement('div');
    metadata.style.cssText = 'font-size: 13px; color: #6c757d; margin-top: 4px;';
    metadata.textContent = `${this._formatFileSize(this.currentArtifact.size)} • ${this.currentArtifact.type.toUpperCase()}`;
    titleContainer.appendChild(metadata);
    
    header.appendChild(titleContainer);
    
    // Actions
    const actions = document.createElement('div');
    actions.className = 'artifact-actions';
    
    // Download button
    const downloadBtn = document.createElement('button');
    downloadBtn.className = 'artifact-btn';
    downloadBtn.textContent = '⬇ Download';
    downloadBtn.onclick = () => this.downloadArtifact();
    actions.appendChild(downloadBtn);
    
    // Copy button
    const copyBtn = document.createElement('button');
    copyBtn.className = 'artifact-btn';
    copyBtn.textContent = '📋 Copy';
    copyBtn.onclick = () => this.copyToClipboard();
    actions.appendChild(copyBtn);
    
    header.appendChild(actions);
    
    return header;
  }

  /**
   * Render JSON with interactive tree view
   */
  renderJSON(data, container) {
    try {
      const parsed = typeof data === 'string' ? JSON.parse(data) : data;
      
      // Determine data type for tree viewer
      let dataType = 'json';
      if (this.currentArtifact.artifactType) {
        dataType = this.currentArtifact.artifactType;
      } else if (this.currentArtifact.path.toLowerCase().includes('ast')) {
        dataType = 'ast';
      } else if (this.currentArtifact.path.toLowerCase().includes('ir')) {
        dataType = 'ir';
      } else if (this.currentArtifact.path.toLowerCase().includes('dependency')) {
        dataType = 'dependency_graph';
      } else if (this.currentArtifact.path.toLowerCase().includes('summary')) {
        dataType = 'summary';
      } else if (this.currentArtifact.path.toLowerCase().includes('blueprint')) {
        dataType = 'blueprint';
      }
      
      // Use TreeViewer for structured data (AST, IR, dependency graphs)
      if (['ast', 'ir', 'dependency_graph', 'summary', 'blueprint'].includes(dataType)) {
        // Check if TreeViewer is available
        if (typeof TreeViewer !== 'undefined') {
          const treeViewer = new TreeViewer(container);
          treeViewer.loadTree(parsed, dataType);
          return;
        }
      }
      
      // Fallback to basic collapsible JSON tree
      const tree = this._createJSONTree(parsed);
      container.appendChild(tree);
      
    } catch (error) {
      console.error('Failed to parse JSON:', error);
      this.renderText(data, container);
    }
  }

  /**
   * Create collapsible JSON tree
   */
  _createJSONTree(obj, level = 0) {
    const container = document.createElement('div');
    container.style.paddingLeft = `${level * 20}px`;
    container.style.fontFamily = 'monospace';
    container.style.fontSize = '13px';
    container.style.lineHeight = '1.6';
    
    if (typeof obj !== 'object' || obj === null) {
      // Primitive value
      const value = document.createElement('span');
      value.style.color = this._getJSONColor(obj);
      value.textContent = JSON.stringify(obj);
      container.appendChild(value);
      return container;
    }
    
    const isArray = Array.isArray(obj);
    const entries = isArray ? obj.map((v, i) => [i, v]) : Object.entries(obj);
    
    // Opening bracket
    const openBracket = document.createElement('span');
    openBracket.textContent = isArray ? '[' : '{';
    openBracket.style.color = '#666';
    container.appendChild(openBracket);
    
    if (entries.length > 0) {
      // Collapse/expand button
      const toggleBtn = document.createElement('button');
      toggleBtn.textContent = '▼';
      toggleBtn.style.cssText = 'border: none; background: none; cursor: pointer; padding: 0 4px; color: #0d6efd;';
      container.appendChild(toggleBtn);
      
      const childrenContainer = document.createElement('div');
      
      entries.forEach(([key, value], index) => {
        const line = document.createElement('div');
        line.style.paddingLeft = '20px';
        
        // Key
        if (!isArray) {
          const keySpan = document.createElement('span');
          keySpan.style.color = '#0066cc';
          keySpan.textContent = `"${key}": `;
          line.appendChild(keySpan);
        }
        
        // Value
        if (typeof value === 'object' && value !== null) {
          line.appendChild(this._createJSONTree(value, level + 1));
        } else {
          const valueSpan = document.createElement('span');
          valueSpan.style.color = this._getJSONColor(value);
          valueSpan.textContent = JSON.stringify(value);
          line.appendChild(valueSpan);
        }
        
        // Comma
        if (index < entries.length - 1) {
          const comma = document.createElement('span');
          comma.textContent = ',';
          comma.style.color = '#666';
          line.appendChild(comma);
        }
        
        childrenContainer.appendChild(line);
      });
      
      container.appendChild(childrenContainer);
      
      // Toggle functionality
      toggleBtn.onclick = () => {
        const isCollapsed = childrenContainer.style.display === 'none';
        childrenContainer.style.display = isCollapsed ? 'block' : 'none';
        toggleBtn.textContent = isCollapsed ? '▼' : '▶';
      };
    }
    
    // Closing bracket
    const closeBracket = document.createElement('span');
    closeBracket.textContent = isArray ? ']' : '}';
    closeBracket.style.color = '#666';
    container.appendChild(closeBracket);
    
    return container;
  }

  /**
   * Get color for JSON value type
   */
  _getJSONColor(value) {
    if (value === null) return '#808080';
    if (typeof value === 'string') return '#008000';
    if (typeof value === 'number') return '#0000ff';
    if (typeof value === 'boolean') return '#ff00ff';
    return '#000000';
  }

  /**
   * Render Java code with syntax highlighting
   */
  renderJavaCode(code, container) {
    const pre = document.createElement('pre');
    pre.style.cssText = 'margin: 0; padding: 16px; background: #f8f9fa; border-radius: 4px; overflow-x: auto;';
    
    const codeElement = document.createElement('code');
    codeElement.className = 'language-java';
    codeElement.textContent = code;
    
    pre.appendChild(codeElement);
    container.appendChild(pre);
    
    // Apply Prism.js syntax highlighting if available
    if (typeof Prism !== 'undefined') {
      Prism.highlightElement(codeElement);
    }
  }

  /**
   * Render HTML in sandboxed iframe
   */
  renderHTML(html, container) {
    const iframe = document.createElement('iframe');
    iframe.style.cssText = 'width: 100%; height: 600px; border: 1px solid #dee2e6; border-radius: 4px;';
    iframe.sandbox = 'allow-same-origin'; // Restrict iframe capabilities
    
    container.appendChild(iframe);
    
    // Write HTML to iframe
    const iframeDoc = iframe.contentDocument || iframe.contentWindow.document;
    iframeDoc.open();
    iframeDoc.write(html);
    iframeDoc.close();
    
    // Add "Open in new tab" button
    const openBtn = document.createElement('button');
    openBtn.className = 'artifact-btn';
    openBtn.textContent = '🔗 Open in New Tab';
    openBtn.style.marginTop = '12px';
    openBtn.onclick = () => {
      const blob = new Blob([html], { type: 'text/html' });
      const url = URL.createObjectURL(blob);
      window.open(url, '_blank');
    };
    container.appendChild(openBtn);
  }

  /**
   * Render plain text
   */
  renderText(text, container) {
    const pre = document.createElement('pre');
    pre.style.cssText = 'margin: 0; padding: 16px; background: #f8f9fa; border-radius: 4px; overflow-x: auto; white-space: pre-wrap; word-wrap: break-word;';
    pre.textContent = text;
    container.appendChild(pre);
  }

  /**
   * Download artifact
   */
  downloadArtifact() {
    if (!this.currentArtifact) return;
    
    const blob = new Blob([this.currentArtifact.content], { type: 'text/plain' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = this._getFileName(this.currentArtifact.path);
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    
    console.log('✅ Artifact downloaded');
  }

  /**
   * Copy artifact content to clipboard
   */
  async copyToClipboard() {
    if (!this.currentArtifact) return;
    
    try {
      await navigator.clipboard.writeText(this.currentArtifact.content);
      console.log('✅ Copied to clipboard');
      
      // Show feedback
      const btn = this.container.querySelector('.artifact-btn:last-child');
      if (btn) {
        const originalText = btn.textContent;
        btn.textContent = '✓ Copied!';
        btn.style.background = '#198754';
        btn.style.color = 'white';
        setTimeout(() => {
          btn.textContent = originalText;
          btn.style.background = '';
          btn.style.color = '';
        }, 2000);
      }
    } catch (error) {
      console.error('Failed to copy:', error);
      alert('Failed to copy to clipboard');
    }
  }

  /**
   * Toggle collapse/expand for JSON
   */
  toggleCollapse() {
    // Collapse/expand all JSON nodes
    const buttons = this.container.querySelectorAll('button');
    const allCollapsed = Array.from(buttons).every(btn => btn.textContent === '▶');
    
    buttons.forEach(btn => {
      const container = btn.nextElementSibling;
      if (container) {
        container.style.display = allCollapsed ? 'block' : 'none';
        btn.textContent = allCollapsed ? '▼' : '▶';
      }
    });
  }

  /**
   * Show loading state
   */
  _showLoading() {
    this.container.innerHTML = `
      <div style="text-align: center; padding: 40px; color: #6c757d;">
        <div style="font-size: 24px; margin-bottom: 12px;">⏳</div>
        <div>Loading artifact...</div>
      </div>
    `;
  }

  /**
   * Show error state
   */
  _showError(message) {
    const safe = this._sanitizeUiMessage(message);
    this.container.innerHTML = `
      <div style="text-align: center; padding: 40px; color: #dc3545;">
        <div style="font-size: 24px; margin-bottom: 12px;">❌</div>
        <div>Failed to load artifact</div>
        <div style="font-size: 14px; margin-top: 8px; color: #6c757d;">${safe}</div>
      </div>
    `;
  }

  _sanitizeUiMessage(message) {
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

  /**
   * Get file name from path
   */
  _getFileName(path) {
    return path.split('/').pop() || path;
  }

  /**
   * Format file size
   */
  _formatFileSize(bytes) {
    if (bytes === 0) return '0 Bytes';
    const k = 1024;
    const sizes = ['Bytes', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return Math.round(bytes / Math.pow(k, i) * 100) / 100 + ' ' + sizes[i];
  }

  /**
   * Clear viewer
   */
  clear() {
    this.container.innerHTML = '';
    this.currentArtifact = null;
  }
}

// Export for browser use
window.ArtifactViewer = ArtifactViewer;

// Export for use in other modules
if (typeof module !== 'undefined' && module.exports) {
  module.exports = { ArtifactViewer };
}
