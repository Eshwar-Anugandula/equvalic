/**
 * Performance Dashboard
 * 
 * Visualizes execution metrics and timelines using Chart.js
 */

class PerformanceDashboard {
  constructor(containerElement) {
    this.container = containerElement;
    this.charts = {};
  }

  /**
   * Render timeline (Gantt chart style)
   */
  renderTimeline(stages) {
    const container = document.createElement('div');
    container.style.cssText = 'background: white; padding: 20px; border-radius: 8px; margin-bottom: 20px;';
    
    const title = document.createElement('h3');
    title.textContent = '⏱️ Execution Timeline';
    title.style.marginTop = '0';
    container.appendChild(title);
    
    // Simple timeline visualization
    const timeline = document.createElement('div');
    timeline.style.cssText = 'position: relative; height: 300px; overflow-y: auto;';
    
    stages.forEach((stage, index) => {
      if (!stage.startTime) return;
      
      const bar = document.createElement('div');
      bar.style.cssText = `
        position: relative;
        height: 30px;
        margin-bottom: 10px;
        background: ${this._getStatusColor(stage.status)};
        border-radius: 4px;
        padding: 5px 10px;
        color: white;
        font-size: 12px;
        display: flex;
        align-items: center;
        justify-content: space-between;
      `;
      
      const name = document.createElement('span');
      name.textContent = stage.displayName || stage.name;
      bar.appendChild(name);
      
      if (stage.duration) {
        const duration = document.createElement('span');
        duration.textContent = this._formatDuration(stage.duration);
        bar.appendChild(duration);
      }
      
      timeline.appendChild(bar);
    });
    
    container.appendChild(timeline);
    this.container.appendChild(container);
  }

  /**
   * Render metrics cards
   */
  renderMetrics(metrics) {
    const container = document.createElement('div');
    container.className = 'performance-dashboard';
    
    const title = document.createElement('h3');
    title.textContent = '📊 Performance Metrics';
    title.style.marginTop = '0';
    container.appendChild(title);
    
    const metricsGrid = document.createElement('div');
    metricsGrid.className = 'performance-metrics';
    
    // Total duration
    this._addMetricCard(metricsGrid, 'Total Duration', this._formatDuration(metrics.totalDuration), 's');
    
    // Token usage (if available)
    if (metrics.tokenUsage && Object.keys(metrics.tokenUsage).length > 0) {
      const totalTokens = Object.values(metrics.tokenUsage).reduce((sum, val) => sum + val, 0);
      this._addMetricCard(metricsGrid, 'Total Tokens', totalTokens.toLocaleString(), 'tokens');
    }
    
    // File sizes (if available)
    if (metrics.fileSizes && Object.keys(metrics.fileSizes).length > 0) {
      const totalSize = Object.values(metrics.fileSizes).reduce((sum, val) => sum + val, 0);
      this._addMetricCard(metricsGrid, 'Total Output', this._formatFileSize(totalSize), '');
    }
    
    container.appendChild(metricsGrid);
    this.container.appendChild(container);
  }

  /**
   * Add metric card
   */
  _addMetricCard(container, label, value, unit) {
    const card = document.createElement('div');
    card.className = 'metric-card';
    
    const labelEl = document.createElement('div');
    labelEl.className = 'metric-label';
    labelEl.textContent = label;
    card.appendChild(labelEl);
    
    const valueEl = document.createElement('div');
    valueEl.className = 'metric-value';
    valueEl.textContent = value;
    
    if (unit) {
      const unitEl = document.createElement('span');
      unitEl.className = 'metric-unit';
      unitEl.textContent = unit;
      valueEl.appendChild(unitEl);
    }
    
    card.appendChild(valueEl);
    container.appendChild(card);
  }

  /**
   * Render token usage (pie chart)
   */
  renderTokenUsage(tokenData) {
    // Simplified version - just show as list
    const container = document.createElement('div');
    container.style.cssText = 'background: white; padding: 20px; border-radius: 8px; margin-top: 20px;';
    
    const title = document.createElement('h3');
    title.textContent = '🎯 Token Usage by Stage';
    title.style.marginTop = '0';
    container.appendChild(title);
    
    const list = document.createElement('ul');
    list.style.cssText = 'list-style: none; padding: 0;';
    
    Object.entries(tokenData).forEach(([stage, tokens]) => {
      const item = document.createElement('li');
      item.style.cssText = 'padding: 8px 0; border-bottom: 1px solid #dee2e6; display: flex; justify-content: space-between;';
      
      const stageName = document.createElement('span');
      stageName.textContent = stage;
      item.appendChild(stageName);
      
      const tokenCount = document.createElement('span');
      tokenCount.style.fontWeight = '600';
      tokenCount.textContent = tokens.toLocaleString() + ' tokens';
      item.appendChild(tokenCount);
      
      list.appendChild(item);
    });
    
    container.appendChild(list);
    this.container.appendChild(container);
  }

  /**
   * Render comparison view
   */
  renderComparison(runs) {
    // Placeholder for future implementation
    console.log('Comparison view not yet implemented');
  }

  /**
   * Render bar chart
   */
  renderBarChart(data) {
    // Placeholder - would use Chart.js
    console.log('Bar chart rendering:', data);
  }

  /**
   * Render pie chart
   */
  renderPieChart(data) {
    // Placeholder - would use Chart.js
    console.log('Pie chart rendering:', data);
  }

  /**
   * Render Gantt chart
   */
  renderGanttChart(stages) {
    this.renderTimeline(stages);
  }

  /**
   * Get status color
   */
  _getStatusColor(status) {
    const colors = {
      'pending': '#6c757d',
      'in_progress': '#0d6efd',
      'completed': '#198754',
      'failed': '#dc3545',
      'cached': '#fd7e14',
      'skipped': '#adb5bd'
    };
    return colors[status] || '#6c757d';
  }

  /**
   * Format duration
   */
  _formatDuration(seconds) {
    if (!seconds) return '0s';
    if (seconds < 60) return `${seconds.toFixed(1)}s`;
    const minutes = Math.floor(seconds / 60);
    const secs = Math.round(seconds % 60);
    return `${minutes}m ${secs}s`;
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
   * Clear dashboard
   */
  clear() {
    this.container.innerHTML = '';
    this.charts = {};
  }
}

// Export for browser use
window.PerformanceDashboard = PerformanceDashboard;

// Export
if (typeof module !== 'undefined' && module.exports) {
  module.exports = { PerformanceDashboard };
}
