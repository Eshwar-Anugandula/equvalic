/**
 * ErrorUI Component
 * 
 * Displays pipeline errors with detailed information, stack traces,
 * failed sub-stage highlighting, and action buttons for recovery.
 */

class ErrorUI {
  constructor(containerId, pipelineManager) {
    this.container = document.getElementById(containerId);
    this.pipelineManager = pipelineManager;
    this.currentError = null;
    
    // Common error patterns and suggestions
    this.errorSuggestions = {
      'COBOL syntax error': 'Check your COBOL file for syntax errors. Ensure all divisions and sections are properly formatted.',
      'File not found': 'Verify that the uploaded file exists and is accessible.',
      'API timeout': 'The operation took too long. Try again or check your network connection.',
      'LLM API error': 'There was an issue with the AI service. Check your API key and quota.',
      'insufficient_quota': 'AI credits appear to be exhausted. Please top up your quota and try again.',
      'exceeded your current quota': 'AI credits appear to be exhausted. Please top up your quota and try again.',
      'You exceeded your current quota': 'AI credits appear to be exhausted. Please top up your quota and try again.',
      'Java compilation failed': 'The generated Java code has compilation errors. Review the error details and retry.',
      'Maven build failed': 'Maven build encountered errors. Check dependencies and configuration.',
      'Invalid IR structure': 'The intermediate representation is malformed. This may indicate a parsing issue.',
      'Memory limit exceeded': 'The operation ran out of memory. Try processing a smaller file or increase memory limits.',
      'Network error': 'Unable to connect to the server. Check your internet connection.',
      'Authentication failed': 'Invalid credentials. Please log in again.'
    };
    
    this.init();
  }
  
  init() {
    if (!this.container) {
      console.error('ErrorUI container not found');
      return;
    }
    
    // Listen for pipeline errors
    if (this.pipelineManager) {
      this.pipelineManager.on('stageFail', (data) => this.showError(data));
    }
  }
  
  showError(errorData) {
    this.currentError = errorData;
    this.render();
    this.container.style.display = 'block';
  }
  
  hideError() {
    this.currentError = null;
    this.container.style.display = 'none';
    this.container.innerHTML = '';
  }
  
  render() {
    if (!this.currentError) {
      this.hideError();
      return;
    }
    
    const error = this.currentError;
    const stageName = error.stageName || 'Unknown Stage';
    const subStageName = error.subStageName || null;
    const rawMessage = error.message || 'An unknown error occurred';
    const message = this.sanitizeErrorMessage(rawMessage);
    const stackTrace = this.sanitizeErrorDetails(error.stackTrace || error.details || '');
    const timestamp = error.timestamp ? new Date(error.timestamp).toLocaleString() : '';
    const suggestion = this.getSuggestion(rawMessage);
    
    this.container.innerHTML = `
      <div class="error-ui">
        <div class="error-header">
          <div class="error-icon">⚠️</div>
          <div class="error-title">
            <h3>Pipeline Error</h3>
            <p class="error-timestamp">${timestamp}</p>
          </div>
          <button class="error-close-btn" id="error-close-btn">✕</button>
        </div>
        
        <div class="error-body">
          <div class="error-stage-info">
            <span class="error-stage-label">Failed at:</span>
            <span class="error-stage-name">${this.escapeHtml(stageName)}</span>
            ${subStageName ? `
              <span class="error-substage-separator">→</span>
              <span class="error-substage-name">${this.escapeHtml(subStageName)}</span>
            ` : ''}
          </div>
          
          <div class="error-message">
            <h4>Error Message</h4>
            <p>${this.escapeHtml(message)}</p>
          </div>
          
          ${suggestion ? `
            <div class="error-suggestion">
              <h4>💡 Suggestion</h4>
              <p>${this.escapeHtml(suggestion)}</p>
            </div>
          ` : ''}
          
          ${stackTrace ? `
            <div class="error-details">
              <div class="error-details-header" id="error-details-toggle">
                <h4>Stack Trace</h4>
                <span class="error-details-icon">▼</span>
              </div>
              <div class="error-details-content" id="error-details-content" style="display: none;">
                <pre>${this.escapeHtml(stackTrace)}</pre>
              </div>
            </div>
          ` : ''}
        </div>
        
        <div class="error-actions">
          <button class="error-action-btn error-retry-btn" id="error-retry-btn">
            🔄 Retry Stage
          </button>
          <button class="error-action-btn error-logs-btn" id="error-logs-btn">
            📋 View Logs
          </button>
          <button class="error-action-btn error-skip-btn" id="error-skip-btn">
            ⏭ Skip Stage
          </button>
        </div>
      </div>
    `;
    
    this.attachEventListeners();
    this.highlightFailedStage();
  }
  
  attachEventListeners() {
    const closeBtn = document.getElementById('error-close-btn');
    const retryBtn = document.getElementById('error-retry-btn');
    const logsBtn = document.getElementById('error-logs-btn');
    const skipBtn = document.getElementById('error-skip-btn');
    const detailsToggle = document.getElementById('error-details-toggle');
    
    if (closeBtn) {
      closeBtn.addEventListener('click', () => this.hideError());
    }
    
    if (retryBtn) {
      retryBtn.addEventListener('click', () => this.retryStage());
    }
    
    if (logsBtn) {
      logsBtn.addEventListener('click', () => this.viewLogs());
    }
    
    if (skipBtn) {
      skipBtn.addEventListener('click', () => this.skipStage());
    }
    
    if (detailsToggle) {
      detailsToggle.addEventListener('click', () => this.toggleDetails());
    }
  }
  
  toggleDetails() {
    const content = document.getElementById('error-details-content');
    const icon = document.querySelector('.error-details-icon');
    
    if (content && icon) {
      const isVisible = content.style.display !== 'none';
      content.style.display = isVisible ? 'none' : 'block';
      icon.textContent = isVisible ? '▼' : '▲';
    }
  }
  
  async retryStage() {
    if (!this.currentError || !this.pipelineManager) return;
    
    const stageId = this.currentError.stageId;
    const subStageId = this.currentError.subStageId;
    
    try {
      const retryBtn = document.getElementById('error-retry-btn');
      if (retryBtn) {
        retryBtn.disabled = true;
        retryBtn.textContent = '⏳ Retrying...';
      }
      
      // Call API to retry the stage (with session)
      const state = this.pipelineManager.getPipelineState();
      const headers = { 'Content-Type': 'application/json' };
      try {
        const sessionId = localStorage.getItem('shiftscripts_session_id');
        if (sessionId) headers['X-Session-ID'] = sessionId;
      } catch (e) {}
      const response = await fetch(`/api/v1/cobol/${state.projectId}/retry`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ stageId, subStageId })
      });
      
      if (response.status === 401) {
        if (typeof updateAuthButtons === 'function') updateAuthButtons();
      }
      if (!response.ok) throw new Error('Retry request failed');
      
      // Hide error UI and restart polling
      this.hideError();
      this.pipelineManager.startPipeline(state.projectId);
      
    } catch (error) {
      console.error('Error retrying stage:', error);
      alert('Failed to retry stage. Please try again.');
      
      const retryBtn = document.getElementById('error-retry-btn');
      if (retryBtn) {
        retryBtn.disabled = false;
        retryBtn.textContent = '🔄 Retry Stage';
      }
    }
  }
  
  viewLogs() {
    // Emit event to open log viewer
    if (this.currentError) {
      const event = new CustomEvent('openLogs', {
        detail: {
          stageId: this.currentError.stageId,
          subStageId: this.currentError.subStageId
        }
      });
      window.dispatchEvent(event);
    }
  }
  
  skipStage() {
    if (!confirm('Are you sure you want to skip this stage? This may cause issues in subsequent stages.')) {
      return;
    }
    
    // Mark stage as skipped and continue
    if (this.currentError && this.pipelineManager) {
      const stageId = this.currentError.stageId;
      // Update stage status to skipped
      this.pipelineManager.updateStageStatus(stageId, 'skipped');
      this.hideError();
    }
  }
  
  highlightFailedStage() {
    if (!this.currentError) return;
    
    const stageId = this.currentError.stageId;
    const subStageId = this.currentError.subStageId;
    
    // Find and highlight the failed stage in the visualizer
    const stageElement = document.querySelector(`[data-stage-id="${stageId}"]`);
    if (stageElement) {
      stageElement.classList.add('stage-failed-highlight');
      stageElement.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
    
    // Highlight sub-stage if applicable
    if (subStageId) {
      const subStageElement = document.querySelector(`[data-substage-id="${subStageId}"]`);
      if (subStageElement) {
        subStageElement.classList.add('substage-failed-highlight');
      }
    }
  }
  
  getSuggestion(errorMessage) {
    const message = errorMessage.toLowerCase();
    
    for (const [pattern, suggestion] of Object.entries(this.errorSuggestions)) {
      if (message.includes(pattern.toLowerCase())) {
        return suggestion;
      }
    }
    
    return null;
  }

  /**
   * Sanitize error strings for user display.
   * - For quota/credits exhaustion, show a generic message (no provider/model names).
   * - For other LLM errors, strip likely model identifiers as best-effort.
   */
  sanitizeErrorMessage(errorMessage) {
    if (errorMessage === null || errorMessage === undefined) return 'An unknown error occurred';
    const raw = String(errorMessage);
    const lower = raw.toLowerCase();

    // Credits/quota exhaustion: never show raw details to avoid leaking provider/model info.
    if (
      lower.includes('insufficient_quota') ||
      lower.includes('exceeded your current quota') ||
      (lower.includes('429') && lower.includes('quota'))
    ) {
      return 'AI service is temporarily unavailable (credits exhausted). Please top up your quota and try again.';
    }

    // Best-effort removal of model identifiers (gpt-*, claude-*, gemini-*, etc.)
    let sanitized = raw
      .replace(/\b(gpt-[a-z0-9-]+|claude-[a-z0-9-]+|gemini-[a-z0-9-]+)\b/gi, 'AI model')
      .replace(/\bmodel\s*=\s*[^,\s)]+/gi, 'model=AI model');

    return sanitized;
  }

  sanitizeErrorDetails(details) {
    if (!details) return '';
    const raw = String(details);
    const lower = raw.toLowerCase();

    if (
      lower.includes('insufficient_quota') ||
      lower.includes('exceeded your current quota') ||
      (lower.includes('429') && lower.includes('quota'))
    ) {
      // If user expands "Stack Trace", still keep it safe.
      return 'AI service is temporarily unavailable (credits exhausted). Please top up your quota and try again.';
    }

    return raw
      .replace(/\b(gpt-[a-z0-9-]+|claude-[a-z0-9-]+|gemini-[a-z0-9-]+)\b/gi, 'AI model')
      .replace(/\bmodel\s*=\s*[^,\s)]+/gi, 'model=AI model');
  }
  
  escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }
  
  destroy() {
    if (this.pipelineManager) {
      this.pipelineManager.off('stageFail', this.showError);
    }
  }
}

// Export for browser use
window.ErrorUI = ErrorUI;

// Export for use in other modules
if (typeof module !== 'undefined' && module.exports) {
  module.exports = ErrorUI;
}
