/**
 * Stage Visualizer
 * 
 * Renders interactive flow diagram of pipeline stages.
 * Displays stage status, progress, and allows user interaction.
 */

class StageVisualizer {
  constructor(containerElement, pipelineManager) {
    this.container = containerElement;
    this.pipelineManager = pipelineManager;
    this.layout = 'horizontal'; // 'horizontal' | 'vertical'
    this.expandedStages = new Set();
    
    // Bind event handlers
    this._onStageClick = this._onStageClick.bind(this);
    this._onStageHover = this._onStageHover.bind(this);
    this._onExpandToggle = this._onExpandToggle.bind(this);
    
    // Listen to pipeline manager events
    this._setupEventListeners();
  }

  /**
   * Setup event listeners for pipeline updates
   */
  _setupEventListeners() {
    this.pipelineManager.on('stageStart', () => this.render());
    this.pipelineManager.on('stageComplete', () => this.render());
    this.pipelineManager.on('stageFail', () => this.render());
    this.pipelineManager.on('progressUpdate', () => this.render());
  }

  /**
   * Render the stage visualization
   */
  render(stages = null) {
    const stagesToRender = stages || this.pipelineManager.getAllStages();
    
    // Clear container
    this.container.innerHTML = '';
    
    // Create pipeline container
    const pipelineContainer = document.createElement('div');
    pipelineContainer.className = 'pipeline-container';
    
    // Add progress bar
    const progressBar = this._createProgressBar();
    pipelineContainer.appendChild(progressBar);
    
    // Add stages
    stagesToRender.forEach(stage => {
      const stageElement = this._createStageElement(stage);
      pipelineContainer.appendChild(stageElement);
    });
    
    this.container.appendChild(pipelineContainer);
  }

  /**
   * Create progress bar element
   */
  _createProgressBar() {
    const state = this.pipelineManager.getPipelineState();
    
    const progressContainer = document.createElement('div');
    progressContainer.style.cssText = `
      background: #e9ecef;
      border-radius: 8px;
      height: 8px;
      margin-bottom: 20px;
      overflow: hidden;
    `;
    
    const progressFill = document.createElement('div');
    progressFill.style.cssText = `
      background: linear-gradient(90deg, #0d6efd 0%, #0dcaf0 100%);
      height: 100%;
      width: ${state.progress}%;
      transition: width 0.5s ease;
    `;
    
    progressContainer.appendChild(progressFill);
    
    // Add progress text
    const progressText = document.createElement('div');
    progressText.style.cssText = `
      text-align: center;
      margin-top: 8px;
      font-size: 14px;
      color: #6c757d;
      font-weight: 500;
    `;
    progressText.textContent = `Pipeline Progress: ${state.progress}%`;
    
    const wrapper = document.createElement('div');
    wrapper.appendChild(progressContainer);
    wrapper.appendChild(progressText);
    
    return wrapper;
  }

  /**
   * Create stage element
   */
  _createStageElement(stage) {
    const stageCard = document.createElement('div');
    stageCard.className = `pipeline-stage stage-${stage.status}`;
    stageCard.dataset.stage = stage.id;
    stageCard.dataset.status = stage.status;
    
    // Add click handler
    stageCard.addEventListener('click', (e) => {
      if (!e.target.closest('.expand-collapse-btn')) {
        this._onStageClick(stage);
      }
    });
    
    // Stage header
    const header = this._createStageHeader(stage);
    stageCard.appendChild(header);
    
    // Stage description
    if (stage.description) {
      const description = document.createElement('div');
      description.className = 'pipeline-stage-description';
      description.textContent = stage.description;
      stageCard.appendChild(description);
    }
    
    // Stage duration
    if (stage.duration !== null) {
      const duration = document.createElement('div');
      duration.className = 'pipeline-stage-duration';
      duration.textContent = `Duration: ${this._formatDuration(stage.duration)}`;
      stageCard.appendChild(duration);
    }
    
    // Sub-stages (if any and expanded)
    if (stage.subStages && stage.subStages.length > 0) {
      if (this.expandedStages.has(stage.id)) {
        const subStagesContainer = this._createSubStagesContainer(stage.subStages);
        stageCard.appendChild(subStagesContainer);
      }
    }
    
    return stageCard;
  }

  /**
   * Create stage header with status badge
   */
  _createStageHeader(stage) {
    const header = document.createElement('div');
    header.className = 'pipeline-stage-header';
    
    // Stage name and expand button
    const nameContainer = document.createElement('div');
    nameContainer.style.display = 'flex';
    nameContainer.style.alignItems = 'center';
    nameContainer.style.gap = '8px';
    
    // Expand/collapse button (if has sub-stages)
    if (stage.subStages && stage.subStages.length > 0) {
      const expandBtn = document.createElement('button');
      expandBtn.className = 'expand-collapse-btn';
      if (this.expandedStages.has(stage.id)) {
        expandBtn.classList.add('expanded');
      }
      expandBtn.textContent = '▶';
      expandBtn.title = 'Expand/Collapse sub-stages';
      expandBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        this._onExpandToggle(stage.id);
      });
      nameContainer.appendChild(expandBtn);
    }
    
    const stageName = document.createElement('div');
    stageName.className = 'pipeline-stage-name';
    stageName.textContent = stage.displayName || stage.name;
    nameContainer.appendChild(stageName);
    
    header.appendChild(nameContainer);
    
    // Status badge
    const statusBadge = document.createElement('div');
    statusBadge.className = `pipeline-stage-status stage-${stage.status}`;
    statusBadge.textContent = this._formatStatus(stage.status);
    header.appendChild(statusBadge);
    
    return header;
  }

  /**
   * Create sub-stages container
   */
  _createSubStagesContainer(subStages) {
    const container = document.createElement('div');
    container.className = 'pipeline-substages';
    
    subStages.forEach(subStage => {
      const subStageElement = document.createElement('div');
      subStageElement.className = 'pipeline-substage';
      
      const name = document.createElement('div');
      name.className = 'pipeline-substage-name';
      name.textContent = subStage.displayName || subStage.name;
      
      const status = document.createElement('div');
      status.className = `pipeline-substage-status stage-${subStage.status}`;
      status.textContent = this._formatStatus(subStage.status);
      
      subStageElement.appendChild(name);
      subStageElement.appendChild(status);
      
      // Add duration if available
      if (subStage.duration !== null) {
        const duration = document.createElement('div');
        duration.style.cssText = 'font-size: 12px; color: #6c757d; margin-left: 8px;';
        duration.textContent = this._formatDuration(subStage.duration);
        subStageElement.appendChild(duration);
      }
      
      container.appendChild(subStageElement);
    });
    
    return container;
  }

  /**
   * Update status of a specific stage
   */
  updateStageStatus(stageName, status) {
    const stageElement = this.container.querySelector(`[data-stage="${stageName}"]`);
    if (stageElement) {
      // Remove old status classes
      stageElement.classList.remove(
        'stage-pending', 'stage-in_progress', 'stage-completed', 
        'stage-failed', 'stage-cached', 'stage-skipped'
      );
      
      // Add new status class
      stageElement.classList.add(`stage-${status}`);
      stageElement.dataset.status = status;
      
      // Update status badge
      const statusBadge = stageElement.querySelector('.pipeline-stage-status');
      if (statusBadge) {
        statusBadge.textContent = this._formatStatus(status);
        statusBadge.className = `pipeline-stage-status stage-${status}`;
      }
    }
  }

  /**
   * Highlight a specific stage
   */
  highlightStage(stageName) {
    // Remove highlight from all stages
    this.container.querySelectorAll('.pipeline-stage').forEach(el => {
      el.style.boxShadow = '';
    });
    
    // Add highlight to specified stage
    const stageElement = this.container.querySelector(`[data-stage="${stageName}"]`);
    if (stageElement) {
      stageElement.style.boxShadow = '0 0 0 3px #0d6efd';
      stageElement.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }

  /**
   * Set layout (horizontal or vertical)
   */
  setLayout(layout) {
    this.layout = layout;
    this.render();
  }

  /**
   * Register stage click callback
   */
  onStageClick(callback) {
    this._stageClickCallback = callback;
  }

  /**
   * Register stage hover callback
   */
  onStageHover(callback) {
    this._stageHoverCallback = callback;
  }

  /**
   * Handle stage click
   */
  _onStageClick(stage) {
    console.log('Stage clicked:', stage.id);
    if (this._stageClickCallback) {
      this._stageClickCallback(stage);
    }
  }

  /**
   * Handle stage hover
   */
  _onStageHover(stage) {
    if (this._stageHoverCallback) {
      this._stageHoverCallback(stage);
    }
  }

  /**
   * Handle expand/collapse toggle
   */
  _onExpandToggle(stageId) {
    if (this.expandedStages.has(stageId)) {
      this.expandedStages.delete(stageId);
    } else {
      this.expandedStages.add(stageId);
    }
    this.render();
  }

  /**
   * Format status for display
   */
  _formatStatus(status) {
    const statusMap = {
      'pending': 'Pending',
      'in_progress': 'In Progress',
      'completed': 'Completed',
      'failed': 'Failed',
      'cached': 'Cached',
      'skipped': 'Skipped'
    };
    return statusMap[status] || status;
  }

  /**
   * Format duration in human-readable format
   */
  _formatDuration(seconds) {
    if (seconds === null || seconds === undefined) return 'N/A';
    
    if (seconds < 1) {
      return `${Math.round(seconds * 1000)}ms`;
    } else if (seconds < 60) {
      return `${seconds.toFixed(1)}s`;
    } else {
      const minutes = Math.floor(seconds / 60);
      const remainingSeconds = Math.round(seconds % 60);
      return `${minutes}m ${remainingSeconds}s`;
    }
  }

  /**
   * Destroy visualizer and cleanup
   */
  destroy() {
    this.container.innerHTML = '';
    // Remove event listeners from pipeline manager if needed
  }
}

// Export for browser use
window.StageVisualizer = StageVisualizer;

// Export for use in other modules
if (typeof module !== 'undefined' && module.exports) {
  module.exports = { StageVisualizer };
}
