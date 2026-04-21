/**
 * LogStream Component
 * 
 * Displays real-time log entries from the pipeline execution with filtering,
 * auto-scroll, severity highlighting, and download capabilities.
 */

class LogStream {
  constructor(containerId, pipelineManager) {
    this.container = document.getElementById(containerId);
    this.pipelineManager = pipelineManager;
    this.logs = [];
    this.filteredLogs = [];
    this.filters = {
      stage: 'all',
      severity: 'all',
      keyword: ''
    };
    this.autoScroll = true;
    this.isPaused = false;
    
    this.severityColors = {
      error: '#dc3545',
      warning: '#ffc107',
      info: '#17a2b8',
      debug: '#6c757d',
      success: '#28a745'
    };
    
    this.init();
  }
  
  init() {
    if (!this.container) {
      console.error('LogStream container not found');
      return;
    }
    
    this.render();
    this.attachEventListeners();
    
    // Listen for pipeline updates to fetch new logs
    if (this.pipelineManager) {
      this.pipelineManager.on('stageStart', () => this.fetchLogs());
      this.pipelineManager.on('stageComplete', () => this.fetchLogs());
      this.pipelineManager.on('stageFail', () => this.fetchLogs());
    }
  }
  
  render() {
    this.container.innerHTML = `
      <div class="log-stream">
        <div class="log-stream-header">
          <h3>Pipeline Logs</h3>
          <div class="log-stream-controls">
            <select id="log-stage-filter" class="log-filter">
              <option value="all">All Stages</option>
            </select>
            
            <select id="log-severity-filter" class="log-filter">
              <option value="all">All Severities</option>
              <option value="error">Error</option>
              <option value="warning">Warning</option>
              <option value="info">Info</option>
              <option value="debug">Debug</option>
              <option value="success">Success</option>
            </select>
            
            <input 
              type="text" 
              id="log-keyword-search" 
              class="log-search" 
              placeholder="Search logs..."
            />
            
            <button id="log-pause-btn" class="log-control-btn">
              <span class="pause-icon">⏸</span>
              <span class="resume-icon" style="display: none;">▶</span>
            </button>
            
            <button id="log-download-btn" class="log-control-btn" title="Download logs">
              ⬇
            </button>
            
            <button id="log-clear-btn" class="log-control-btn" title="Clear logs">
              🗑
            </button>
          </div>
        </div>
        
        <div class="log-stream-body" id="log-entries-container">
          <div class="log-empty-state">
            <p>No logs available. Start a pipeline to see logs.</p>
          </div>
        </div>
      </div>
    `;
    
    this.updateStageFilter();
  }
  
  attachEventListeners() {
    const stageFilter = document.getElementById('log-stage-filter');
    const severityFilter = document.getElementById('log-severity-filter');
    const keywordSearch = document.getElementById('log-keyword-search');
    const pauseBtn = document.getElementById('log-pause-btn');
    const downloadBtn = document.getElementById('log-download-btn');
    const clearBtn = document.getElementById('log-clear-btn');
    const logContainer = document.getElementById('log-entries-container');
    
    if (stageFilter) {
      stageFilter.addEventListener('change', (e) => {
        this.filters.stage = e.target.value;
        this.applyFilters();
      });
    }
    
    if (severityFilter) {
      severityFilter.addEventListener('change', (e) => {
        this.filters.severity = e.target.value;
        this.applyFilters();
      });
    }
    
    if (keywordSearch) {
      keywordSearch.addEventListener('input', (e) => {
        this.filters.keyword = e.target.value.toLowerCase();
        this.applyFilters();
      });
    }
    
    if (pauseBtn) {
      pauseBtn.addEventListener('click', () => this.togglePause());
    }
    
    if (downloadBtn) {
      downloadBtn.addEventListener('click', () => this.downloadLogs());
    }
    
    if (clearBtn) {
      clearBtn.addEventListener('click', () => this.clearLogs());
    }
    
    // Detect manual scrolling
    if (logContainer) {
      logContainer.addEventListener('scroll', () => {
        const isAtBottom = logContainer.scrollHeight - logContainer.scrollTop <= logContainer.clientHeight + 50;
        if (!isAtBottom && this.autoScroll) {
          this.autoScroll = false;
          this.isPaused = true;
          this.updatePauseButton();
        }
      });
    }
  }
  
  async fetchLogs() {
    if (this.isPaused) return;
    
    try {
      const state = this.pipelineManager.getPipelineState();
      if (!state.projectId) return;
      
      // Fetch logs from API (with session)
      const headers = {};
      try {
        const sessionId = localStorage.getItem('shiftscripts_session_id');
        if (sessionId) headers['X-Session-ID'] = sessionId;
      } catch (e) {}
      const response = await fetch(`/api/v1/cobol/${state.projectId}/logs`, { headers });
      if (response.status === 401) {
        if (typeof updateAuthButtons === 'function') updateAuthButtons();
        return;
      }
      if (!response.ok) throw new Error('Failed to fetch logs');
      
      const data = await response.json();
      this.logs = data.logs || [];
      
      this.applyFilters();
      this.updateStageFilter();
    } catch (error) {
      console.error('Error fetching logs:', error);
    }
  }
  
  applyFilters() {
    this.filteredLogs = this.logs.filter(log => {
      // Filter by stage
      if (this.filters.stage !== 'all' && log.stage !== this.filters.stage) {
        return false;
      }
      
      // Filter by severity
      if (this.filters.severity !== 'all' && log.severity !== this.filters.severity) {
        return false;
      }
      
      // Filter by keyword
      if (this.filters.keyword && !log.message.toLowerCase().includes(this.filters.keyword)) {
        return false;
      }
      
      return true;
    });
    
    this.renderLogs();
  }
  
  renderLogs() {
    const container = document.getElementById('log-entries-container');
    if (!container) return;
    
    if (this.filteredLogs.length === 0) {
      container.innerHTML = `
        <div class="log-empty-state">
          <p>No logs match the current filters.</p>
        </div>
      `;
      return;
    }
    
    const logsHtml = this.filteredLogs.map(log => this.renderLogEntry(log)).join('');
    container.innerHTML = `<div class="log-entries">${logsHtml}</div>`;
    
    // Auto-scroll to bottom if enabled
    if (this.autoScroll && !this.isPaused) {
      container.scrollTop = container.scrollHeight;
    }
  }
  
  renderLogEntry(log) {
    const severity = log.severity || 'info';
    const color = this.severityColors[severity] || this.severityColors.info;
    const timestamp = log.timestamp ? new Date(log.timestamp).toLocaleTimeString() : '';
    const stage = log.stage || 'unknown';
    const message = this.escapeHtml(log.message || '');
    
    return `
      <div class="log-entry log-${severity}" data-severity="${severity}">
        <span class="log-timestamp">${timestamp}</span>
        <span class="log-severity" style="color: ${color}; font-weight: bold;">
          [${severity.toUpperCase()}]
        </span>
        <span class="log-stage">[${stage}]</span>
        <span class="log-message">${message}</span>
      </div>
    `;
  }
  
  updateStageFilter() {
    const stageFilter = document.getElementById('log-stage-filter');
    if (!stageFilter || !this.pipelineManager) return;
    
    const stages = this.pipelineManager.getAllStages();
    const currentValue = stageFilter.value;
    
    stageFilter.innerHTML = '<option value="all">All Stages</option>';
    stages.forEach(stage => {
      const option = document.createElement('option');
      option.value = stage.id;
      option.textContent = stage.name;
      stageFilter.appendChild(option);
    });
    
    // Restore previous selection if still valid
    if (currentValue && Array.from(stageFilter.options).some(opt => opt.value === currentValue)) {
      stageFilter.value = currentValue;
    }
  }
  
  togglePause() {
    this.isPaused = !this.isPaused;
    this.autoScroll = !this.isPaused;
    this.updatePauseButton();
    
    if (!this.isPaused) {
      this.fetchLogs();
    }
  }
  
  updatePauseButton() {
    const pauseBtn = document.getElementById('log-pause-btn');
    if (!pauseBtn) return;
    
    const pauseIcon = pauseBtn.querySelector('.pause-icon');
    const resumeIcon = pauseBtn.querySelector('.resume-icon');
    
    if (this.isPaused) {
      pauseIcon.style.display = 'none';
      resumeIcon.style.display = 'inline';
      pauseBtn.title = 'Resume auto-scroll';
    } else {
      pauseIcon.style.display = 'inline';
      resumeIcon.style.display = 'none';
      pauseBtn.title = 'Pause auto-scroll';
    }
  }
  
  downloadLogs() {
    const logsText = this.filteredLogs.map(log => {
      const timestamp = log.timestamp ? new Date(log.timestamp).toISOString() : '';
      const severity = (log.severity || 'info').toUpperCase();
      const stage = log.stage || 'unknown';
      const message = log.message || '';
      return `${timestamp} [${severity}] [${stage}] ${message}`;
    }).join('\n');
    
    const blob = new Blob([logsText], { type: 'text/plain' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `pipeline-logs-${Date.now()}.txt`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }
  
  clearLogs() {
    this.logs = [];
    this.filteredLogs = [];
    this.renderLogs();
  }
  
  addLog(log) {
    this.logs.push(log);
    this.applyFilters();
  }
  
  escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }
  
  destroy() {
    if (this.pipelineManager) {
      this.pipelineManager.off('stageStart', this.fetchLogs);
      this.pipelineManager.off('stageComplete', this.fetchLogs);
      this.pipelineManager.off('stageFail', this.fetchLogs);
    }
  }
}

// Export for browser use
window.LogStream = LogStream;

// Export for use in other modules
if (typeof module !== 'undefined' && module.exports) {
  module.exports = LogStream;
}
