/**
 * Pipeline Visualization Integration
 * 
 * Initializes and manages all pipeline visualization components
 */

class PipelineVisualization {
  constructor(apiClient) {
    this.apiClient = apiClient;
    this.pipelineManager = null;
    this.stageVisualizer = null;
    this.flowDiagram = null;
    this.artifactViewer = null;
    this.performanceDashboard = null;
    this.logStream = null;
    this.errorUI = null;
    this.initialized = false;
  }
  
  /**
   * Initialize all pipeline visualization components
   */
  init() {
    if (this.initialized) {
      console.warn('Pipeline visualization already initialized');
      return;
    }
    
    try {
      // Initialize PipelineManager
      this.pipelineManager = new PipelineManager(this.apiClient);
      
      // Initialize StageVisualizer
      this.stageVisualizer = new StageVisualizer('pipeline-stages-container', this.pipelineManager);
      
      // Initialize FlowDiagram
      this.flowDiagram = new FlowDiagram('pipeline-flow-diagram', this.pipelineManager);
      
      // Initialize ArtifactViewer
      this.artifactViewer = new ArtifactViewer('pipeline-artifact-viewer', this.pipelineManager);
      
      // Initialize PerformanceDashboard
      this.performanceDashboard = new PerformanceDashboard('pipeline-performance-dashboard', this.pipelineManager);
      
      // Initialize LogStream
      this.logStream = new LogStream('pipeline-log-stream', this.pipelineManager);
      
      // Initialize ErrorUI
      this.errorUI = new ErrorUI('pipeline-error-container', this.pipelineManager);
      
      // Set up event listeners
      this.setupEventListeners();
      
      this.initialized = true;
      console.log('✅ Pipeline visualization initialized successfully');
    } catch (error) {
      console.error('❌ Failed to initialize pipeline visualization:', error);
      throw error;
    }
  }
  
  /**
   * Set up event listeners for component interactions
   */
  setupEventListeners() {
    // Listen for stage clicks to show artifacts
    this.pipelineManager.on('stageClick', (data) => {
      const stage = this.pipelineManager.getStage(data.stageId);
      if (stage && stage.artifacts && stage.artifacts.length > 0) {
        // Load first artifact by default
        this.artifactViewer.loadArtifact(stage.artifacts[0]);
      }
    });
    
    // Listen for "openLogs" event from ErrorUI
    window.addEventListener('openLogs', (event) => {
      const { stageId } = event.detail;
      // Switch to log stream and filter by stage
      const logFilter = document.getElementById('log-stage-filter');
      if (logFilter) {
        logFilter.value = stageId;
        logFilter.dispatchEvent(new Event('change'));
      }
      // Scroll to log stream
      const logContainer = document.getElementById('pipeline-log-stream');
      if (logContainer) {
        logContainer.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    });
  }
  
  /**
   * Start pipeline visualization for a project
   */
  startPipeline(projectId) {
    if (!this.initialized) {
      console.error('Pipeline visualization not initialized');
      return;
    }
    
    this.pipelineManager.startPipeline(projectId);
  }
  
  /**
   * Stop pipeline visualization
   */
  stopPipeline() {
    if (!this.initialized) {
      return;
    }
    
    this.pipelineManager.stopPipeline();
  }
  
  /**
   * Show/hide pipeline visualization
   */
  show() {
    const container = document.getElementById('pipeline-visualization-container');
    if (container) {
      container.style.display = 'block';
    }
  }
  
  hide() {
    const container = document.getElementById('pipeline-visualization-container');
    if (container) {
      container.style.display = 'none';
    }
  }
  
  /**
   * Clean up and destroy all components
   */
  destroy() {
    if (this.pipelineManager) {
      this.pipelineManager.stopPipeline();
    }
    
    if (this.stageVisualizer) {
      this.stageVisualizer.destroy();
    }
    
    if (this.logStream) {
      this.logStream.destroy();
    }
    
    if (this.errorUI) {
      this.errorUI.destroy();
    }
    
    this.initialized = false;
  }
}

// Export for browser use
window.PipelineVisualization = PipelineVisualization;

// Export for use in other modules (Node.js)
if (typeof module !== 'undefined' && module.exports) {
  module.exports = PipelineVisualization;
}
