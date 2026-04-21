/**
 * Flow Diagram
 * 
 * Renders SVG-based flow diagram showing pipeline stages and data flow.
 * Provides visual representation of the conversion pipeline.
 */

class FlowDiagram {
  constructor(containerElement, pipelineManager) {
    this.container = containerElement;
    this.pipelineManager = pipelineManager;
    this.layout = 'horizontal'; // 'horizontal' | 'vertical'
    
    // Bind event handlers
    this._onNodeClick = this._onNodeClick.bind(this);
    this._onNodeHover = this._onNodeHover.bind(this);
    
    // Setup event listeners
    this._setupEventListeners();
  }

  /**
   * Setup event listeners for pipeline updates
   */
  _setupEventListeners() {
    this.pipelineManager.on('stageStart', () => this.render());
    this.pipelineManager.on('stageComplete', () => this.render());
    this.pipelineManager.on('stageFail', () => this.render());
  }

  /**
   * Render the flow diagram
   */
  render() {
    const stages = this.pipelineManager.getAllStages();
    
    // Clear container
    this.container.innerHTML = '';
    
    // Create flow diagram container
    const flowContainer = document.createElement('div');
    flowContainer.className = 'pipeline-flow-diagram';
    
    if (this.layout === 'horizontal') {
      this._renderHorizontalFlow(flowContainer, stages);
    } else {
      this._renderVerticalFlow(flowContainer, stages);
    }
    
    this.container.appendChild(flowContainer);
  }

  /**
   * Render horizontal flow diagram
   */
  _renderHorizontalFlow(container, stages) {
    container.style.cssText = `
      display: flex;
      align-items: center;
      justify-content: center;
      flex-wrap: wrap;
      padding: 20px;
      gap: 10px;
    `;
    
    stages.forEach((stage, index) => {
      // Create stage node
      const node = this._createStageNode(stage);
      container.appendChild(node);
      
      // Add arrow between stages (except after last stage)
      if (index < stages.length - 1) {
        const arrow = this._createArrow('horizontal');
        container.appendChild(arrow);
      }
    });
  }

  /**
   * Render vertical flow diagram
   */
  _renderVerticalFlow(container, stages) {
    container.style.cssText = `
      display: flex;
      flex-direction: column;
      align-items: center;
      padding: 20px;
      gap: 10px;
    `;
    
    stages.forEach((stage, index) => {
      // Create stage node
      const node = this._createStageNode(stage);
      container.appendChild(node);
      
      // Add arrow between stages (except after last stage)
      if (index < stages.length - 1) {
        const arrow = this._createArrow('vertical');
        container.appendChild(arrow);
      }
    });
  }

  /**
   * Create stage node element
   */
  _createStageNode(stage) {
    const node = document.createElement('div');
    node.className = `flow-stage-node stage-${stage.status}`;
    node.dataset.stage = stage.id;
    node.dataset.status = stage.status;
    
    // Node content
    const content = document.createElement('div');
    content.style.cssText = 'text-align: center;';
    
    // Stage number and name
    const stageNumber = this._getStageNumber(stage.id);
    const title = document.createElement('div');
    title.style.cssText = 'font-weight: 600; margin-bottom: 4px;';
    title.textContent = `Stage ${stageNumber}`;
    content.appendChild(title);
    
    const name = document.createElement('div');
    name.style.cssText = 'font-size: 13px;';
    name.textContent = stage.displayName || stage.name;
    content.appendChild(name);
    
    // Duration (if available)
    if (stage.duration !== null) {
      const duration = document.createElement('div');
      duration.style.cssText = 'font-size: 11px; margin-top: 4px; opacity: 0.9;';
      duration.textContent = this._formatDuration(stage.duration);
      content.appendChild(duration);
    }
    
    node.appendChild(content);
    
    // Add event listeners
    node.addEventListener('click', () => this._onNodeClick(stage));
    node.addEventListener('mouseenter', () => this._onNodeHover(stage));
    
    // Add tooltip
    node.title = stage.description || stage.name;
    
    return node;
  }

  /**
   * Create arrow element
   */
  _createArrow(direction) {
    const arrow = document.createElement('div');
    arrow.className = 'flow-arrow';
    
    if (direction === 'horizontal') {
      arrow.textContent = '→';
      arrow.style.cssText = 'font-size: 24px; color: #6c757d;';
    } else {
      arrow.textContent = '↓';
      arrow.style.cssText = 'font-size: 24px; color: #6c757d;';
    }
    
    return arrow;
  }

  /**
   * Get stage number from stage ID
   */
  _getStageNumber(stageId) {
    const stageMap = {
      'parse_cobol': '1',
      'build_ir': '2',
      'design_blueprint': '3',
      'generate_java': '4',
      'compare_irs': '5',
      'extract_blocks': '6',
      'review_code': '7'
    };
    return stageMap[stageId] || '?';
  }

  /**
   * Format duration
   */
  _formatDuration(seconds) {
    if (seconds === null || seconds === undefined) return '';
    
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
   * Set layout
   */
  setLayout(layout) {
    this.layout = layout;
    this.render();
  }

  /**
   * Register node click callback
   */
  onNodeClick(callback) {
    this._nodeClickCallback = callback;
  }

  /**
   * Register node hover callback
   */
  onNodeHover(callback) {
    this._nodeHoverCallback = callback;
  }

  /**
   * Handle node click
   */
  _onNodeClick(stage) {
    console.log('Flow node clicked:', stage.id);
    if (this._nodeClickCallback) {
      this._nodeClickCallback(stage);
    }
  }

  /**
   * Handle node hover
   */
  _onNodeHover(stage) {
    if (this._nodeHoverCallback) {
      this._nodeHoverCallback(stage);
    }
  }

  /**
   * Destroy diagram and cleanup
   */
  destroy() {
    this.container.innerHTML = '';
  }
}

// Export for browser use
window.FlowDiagram = FlowDiagram;

// Export for use in other modules
if (typeof module !== 'undefined' && module.exports) {
  module.exports = { FlowDiagram };
}
