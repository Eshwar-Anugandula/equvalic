/**
 * Pipeline Manager
 * 
 * Central state management for pipeline execution status.
 * Handles polling, state updates, and event emission.
 */

class PipelineManager {
  constructor(apiClient, projectId) {
    this.apiClient = apiClient;
    this.projectId = projectId;
    this.state = this._getInitialState();
    this.pollingInterval = null;
    this.pollingIntervalMs = 2000; // 2 seconds
    this.eventListeners = {};
  }

  /**
   * Get initial pipeline state
   */
  _getInitialState() {
    return {
      projectId: this.projectId,
      conversionId: null,
      status: 'idle', // 'idle' | 'running' | 'completed' | 'failed'
      progress: 0,
      currentStage: null,
      stages: this._getStageDefinitions(),
      metrics: {
        totalDuration: 0,
        tokenUsage: {},
        fileSizes: {}
      },
      lastUpdated: null
    };
  }

  /**
   * Get stage definitions (7 main stages + sub-stages)
   */
  _getStageDefinitions() {
    return [
      {
        id: 'parse_cobol',
        name: 'Stage 1: Parse COBOL to AST',
        displayName: 'Parse COBOL',
        description: 'Parse COBOL source code into Abstract Syntax Tree using ProLeap parser',
        status: 'pending',
        startTime: null,
        endTime: null,
        duration: null,
        inputArtifacts: [],
        outputArtifacts: [],
        error: null,
        metadata: {},
        subStages: []
      },
      {
        id: 'build_ir',
        name: 'Stage 2: Build IR from AST',
        displayName: 'Build IR',
        description: 'Transform AST into Intermediate Representation with dependency graph',
        status: 'pending',
        startTime: null,
        endTime: null,
        duration: null,
        inputArtifacts: [],
        outputArtifacts: [],
        error: null,
        metadata: {},
        subStages: []
      },
      {
        id: 'design_blueprint',
        name: 'Stage 3: Summarize & Design Blueprint',
        displayName: 'Design Blueprint',
        description: 'Generate program summary and Java blueprint using LLM',
        status: 'pending',
        startTime: null,
        endTime: null,
        duration: null,
        inputArtifacts: [],
        outputArtifacts: [],
        error: null,
        metadata: {},
        subStages: []
      },
      {
        id: 'generate_java',
        name: 'Stage 4: Generate Java Code',
        displayName: 'Generate Java',
        description: 'Generate Java code from blueprint and IR',
        status: 'pending',
        startTime: null,
        endTime: null,
        duration: null,
        inputArtifacts: [],
        outputArtifacts: [],
        error: null,
        metadata: {},
        subStages: [
          {
            id: 'parse_java_to_ir',
            name: 'Stage 4.1: Parse Java to IR',
            displayName: 'Parse Java to IR',
            status: 'pending',
            duration: null
          },
          {
            id: 'validate_java_structure',
            name: 'Stage 4.2: Validate Java Structure',
            displayName: 'Validate Structure',
            status: 'pending',
            duration: null
          },
          {
            id: 'generate_serialization',
            name: 'Stage 4.3: Data Type Serialization',
            displayName: 'Generate Serialization',
            status: 'pending',
            duration: null
          }
        ]
      },
      {
        id: 'compare_irs',
        name: 'Stage 5: Compare IRs',
        displayName: 'Compare IRs',
        description: 'Compare COBOL IR and Java IR to identify differences',
        status: 'pending',
        startTime: null,
        endTime: null,
        duration: null,
        inputArtifacts: [],
        outputArtifacts: [],
        error: null,
        metadata: {},
        subStages: []
      },
      {
        id: 'extract_blocks',
        name: 'Stage 6: Extract Blocks & Structure',
        displayName: 'Extract Blocks',
        description: 'Extract code blocks and chunk Java code for testing',
        status: 'pending',
        startTime: null,
        endTime: null,
        duration: null,
        inputArtifacts: [],
        outputArtifacts: [],
        error: null,
        metadata: {},
        subStages: []
      },
      {
        id: 'review_code',
        name: 'Stage 7: IR-Based Code Review',
        displayName: 'Code Review',
        description: 'Review and fix Java code based on IR comparison',
        status: 'pending',
        startTime: null,
        endTime: null,
        duration: null,
        inputArtifacts: [],
        outputArtifacts: [],
        error: null,
        metadata: {},
        subStages: []
      }
    ];
  }

  /**
   * Start pipeline execution
   */
  async startPipeline(options = {}) {
    try {
      console.log('🚀 Starting pipeline for project:', this.projectId);
      
      // Call backend API to start conversion
      const response = await this.apiClient.startConversion(this.projectId, options);
      
      if (response.success) {
        this.state.conversionId = response.conversion_id;
        this.state.status = 'running';
        this.state.lastUpdated = new Date().toISOString();
        
        this._emit('pipelineStart', { conversionId: response.conversion_id });
        
        return response;
      } else {
        throw new Error(response.message || 'Failed to start pipeline');
      }
    } catch (error) {
      console.error('❌ Failed to start pipeline:', error);
      this.state.status = 'failed';
      this._emit('pipelineError', { error: error.message });
      throw error;
    }
  }

  /**
   * Stop pipeline execution
   */
  async stopPipeline() {
    console.log('🛑 Stopping pipeline');
    this.stopPolling();
    this.state.status = 'idle';
    this._emit('pipelineStop', {});
  }

  /**
   * Get current pipeline state
   */
  getPipelineState() {
    return { ...this.state };
  }

  /**
   * Get specific stage by ID
   */
  getStage(stageId) {
    return this.state.stages.find(s => s.id === stageId);
  }

  /**
   * Get all stages
   */
  getAllStages() {
    return [...this.state.stages];
  }

  /**
   * Get artifacts for a specific stage
   */
  getArtifacts(stageId) {
    const stage = this.getStage(stageId);
    return stage ? stage.outputArtifacts : [];
  }

  /**
   * Get performance metrics
   */
  getMetrics() {
    return { ...this.state.metrics };
  }

  /**
   * Start polling for pipeline status
   */
  startPolling(intervalMs = null) {
    if (this.pollingInterval) {
      console.warn('⚠️ Polling already active');
      return;
    }

    const interval = intervalMs || this.pollingIntervalMs;
    console.log(`📡 Starting polling (interval: ${interval}ms)`);

    this.pollingInterval = setInterval(async () => {
      await this._pollStatus();
    }, interval);

    // Poll immediately
    this._pollStatus();
  }

  /**
   * Stop polling
   */
  stopPolling() {
    if (this.pollingInterval) {
      console.log('📡 Stopping polling');
      clearInterval(this.pollingInterval);
      this.pollingInterval = null;
    }
  }

  /**
   * Poll backend for pipeline status
   */
  async _pollStatus() {
    try {
      // Get observability data from backend
      const observabilityData = await this._fetchObservabilityData();
      
      if (observabilityData) {
        this._updateStateFromObservability(observabilityData);
      }

      // Check if pipeline is complete or failed
      if (this.state.status === 'completed' || this.state.status === 'failed') {
        this.stopPolling();
      }
    } catch (error) {
      console.error('❌ Polling error:', error);
      // Don't stop polling on error - might be temporary network issue
    }
  }

  /**
   * Fetch observability data from backend
   */
  async _fetchObservabilityData() {
    try {
      // Try to get pipeline observability data
      // This endpoint needs to be added to the backend API
      const response = await this.apiClient.request(
        `/cobol/${this.projectId}/pipeline/observability`
      );
      return response;
    } catch (error) {
      // Fallback: try to get conversion status
      try {
        const status = await this.apiClient.getConversionStatus(this.projectId);
        return this._convertStatusToObservability(status);
      } catch (fallbackError) {
        console.warn('Could not fetch pipeline status:', fallbackError.message);
        return null;
      }
    }
  }

  /**
   * Convert status response to observability format
   */
  _convertStatusToObservability(status) {
    // Convert simple status to observability format
    return {
      conversion_id: status.conversion_id || this.state.conversionId,
      stages: [],
      metadata: status.metadata || {}
    };
  }

  /**
   * Update state from observability data
   */
  _updateStateFromObservability(data) {
    if (!data) return;

    const previousState = { ...this.state };

    // Update conversion ID
    if (data.conversion_id) {
      this.state.conversionId = data.conversion_id;
    }

    // Update stages from observability data
    if (data.stages && Array.isArray(data.stages)) {
      data.stages.forEach(stageData => {
        this._updateStageFromData(stageData);
      });
    }

    // Calculate overall progress
    this._calculateProgress();

    // Update metrics
    if (data.metadata) {
      this._updateMetrics(data.metadata);
    }

    this.state.lastUpdated = new Date().toISOString();

    // Emit events for state changes
    this._emitStateChangeEvents(previousState, this.state);
  }

  /**
   * Update individual stage from observability data
   */
  _updateStageFromData(stageData) {
    const stage = this.state.stages.find(s => 
      s.id === stageData.stage_name || 
      s.name.includes(stageData.stage_name)
    );

    if (!stage) return;

    const previousStatus = stage.status;

    // Map status
    const statusMap = {
      'STARTED': 'in_progress',
      'COMPLETED': 'completed',
      'FAILED': 'failed',
      'SKIPPED': 'skipped',
      'CACHED': 'cached'
    };

    stage.status = statusMap[stageData.status] || stageData.status.toLowerCase();
    stage.startTime = stageData.start_time;
    stage.endTime = stageData.end_time;
    stage.duration = stageData.duration_seconds;
    stage.inputArtifacts = stageData.input_artifacts || [];
    stage.outputArtifacts = stageData.output_artifacts || [];
    stage.error = stageData.error;
    stage.metadata = stageData.metadata || {};

    // Emit stage-specific events
    if (previousStatus !== stage.status) {
      if (stage.status === 'in_progress') {
        this._emit('stageStart', { stageName: stage.id, stage });
      } else if (stage.status === 'completed') {
        this._emit('stageComplete', { stageName: stage.id, stage });
      } else if (stage.status === 'failed') {
        this._emit('stageFail', { stageName: stage.id, stage, error: stage.error });
      }
    }
  }

  /**
   * Calculate overall progress percentage
   */
  _calculateProgress() {
    const totalStages = this.state.stages.length;
    const completedStages = this.state.stages.filter(s => 
      s.status === 'completed' || s.status === 'cached'
    ).length;

    this.state.progress = Math.round((completedStages / totalStages) * 100);

    // Determine overall status
    const hasFailedStage = this.state.stages.some(s => s.status === 'failed');
    const allCompleted = completedStages === totalStages;
    const hasInProgress = this.state.stages.some(s => s.status === 'in_progress');

    if (hasFailedStage) {
      this.state.status = 'failed';
    } else if (allCompleted) {
      this.state.status = 'completed';
      this._emit('pipelineComplete', { state: this.state });
    } else if (hasInProgress) {
      this.state.status = 'running';
    }

    // Update current stage
    const inProgressStage = this.state.stages.find(s => s.status === 'in_progress');
    this.state.currentStage = inProgressStage ? inProgressStage.id : null;
  }

  /**
   * Update metrics from metadata
   */
  _updateMetrics(metadata) {
    // Calculate total duration
    const totalDuration = this.state.stages
      .filter(s => s.duration !== null)
      .reduce((sum, s) => sum + (s.duration || 0), 0);

    this.state.metrics.totalDuration = totalDuration;

    // Extract token usage if available
    if (metadata.token_usage) {
      this.state.metrics.tokenUsage = metadata.token_usage;
    }

    // Extract file sizes if available
    if (metadata.file_sizes) {
      this.state.metrics.fileSizes = metadata.file_sizes;
    }
  }

  /**
   * Emit state change events
   */
  _emitStateChangeEvents(previousState, currentState) {
    // Emit progress update if changed
    if (previousState.progress !== currentState.progress) {
      this._emit('progressUpdate', { 
        progress: currentState.progress,
        currentStage: currentState.currentStage
      });
    }

    // Emit status change if changed
    if (previousState.status !== currentState.status) {
      this._emit('statusChange', { 
        oldStatus: previousState.status,
        newStatus: currentState.status
      });
    }
  }

  /**
   * Event system: Register event listener
   */
  on(event, callback) {
    if (!this.eventListeners[event]) {
      this.eventListeners[event] = [];
    }
    this.eventListeners[event].push(callback);
  }

  /**
   * Event system: Unregister event listener
   */
  off(event, callback) {
    if (!this.eventListeners[event]) return;
    
    this.eventListeners[event] = this.eventListeners[event].filter(
      cb => cb !== callback
    );
  }

  /**
   * Event system: Emit event
   */
  _emit(event, data) {
    if (!this.eventListeners[event]) return;
    
    this.eventListeners[event].forEach(callback => {
      try {
        callback(data);
      } catch (error) {
        console.error(`Error in event listener for ${event}:`, error);
      }
    });
  }
}

// Export for browser use
window.PipelineManager = PipelineManager;

// Export for use in other modules
if (typeof module !== 'undefined' && module.exports) {
  module.exports = { PipelineManager };
}
