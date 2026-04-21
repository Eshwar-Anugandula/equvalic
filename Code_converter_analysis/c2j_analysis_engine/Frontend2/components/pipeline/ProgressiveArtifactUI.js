/**
 * Progressive Artifact UI
 * 
 * Provides an engaging, progressive disclosure interface for viewing
 * conversion artifacts as they become available.
 */

class ProgressiveArtifactUI {
  constructor(containerElement, apiClient) {
    this.container = containerElement;
    this.apiClient = apiClient;
    this.projectId = null;
    this.pollingInterval = null;
    this.selectedArtifact = null;
    
    // Artifact definitions
    this.artifacts = {
      ast: {
        id: 'ast',
        name: 'AST',
        fullName: 'Abstract Syntax Tree',
        icon: '🌳',
        description: 'Parsed COBOL structure',
        status: 'pending', // 'pending' | 'generating' | 'available' | 'error'
        data: null,
        checkMethod: 'getAST',
        order: 1
      },
      ir: {
        id: 'ir',
        name: 'IR',
        fullName: 'Intermediate Representation',
        icon: '🔄',
        description: 'Transformed IR with dependencies',
        status: 'pending',
        data: null,
        checkMethod: 'getIR',
        order: 2
      },
      summary: {
        id: 'summary',
        name: 'Summary',
        fullName: 'Program Summary',
        icon: '📋',
        description: 'LLM-generated program analysis',
        status: 'pending',
        data: null,
        checkMethod: 'getProgramSummary',
        order: 3,
        preview: null // Will store preview data
      },
      blueprint: {
        id: 'blueprint',
        name: 'Blueprint',
        fullName: 'Java Blueprint',
        icon: '📐',
        description: 'Java architecture design',
        status: 'pending',
        data: null,
        checkMethod: 'getBlueprint',
        order: 4,
        preview: null
      },
      targetPreview: {
        id: 'targetPreview',
        name: 'Target Preview',
        fullName: 'Target Architecture Preview',
        icon: '🧭',
        description: 'Projected Spring Boot routes + folder structure',
        status: 'pending',
        data: null,
        checkMethod: 'getTargetPreview',
        order: 4.5,
        preview: null
      },
      javaCode: {
        id: 'javaCode',
        name: 'Java Code',
        fullName: 'Converted Java Code',
        icon: '☕',
        description: 'Final Java implementation',
        status: 'pending',
        data: null,
        checkMethod: 'getConvertedCode',
        order: 5
      }
    };
    
    this.overallProgress = 0;
  }

  /**
   * Initialize for a project
   */
  initialize(projectId) {
    this.projectId = projectId;
    this.selectedArtifact = null;
    
    // Reset all artifacts
    Object.values(this.artifacts).forEach(artifact => {
      artifact.status = 'pending';
      artifact.data = null;
      artifact.preview = null;
    });
    
    this.overallProgress = 0;
    this.render();
  }

  /**
   * Start monitoring for artifacts
   */
  startMonitoring(intervalMs = 2000) {
    if (this.pollingInterval) {
      console.warn('⚠️ Already monitoring');
      return;
    }

    console.log('📡 Starting progressive artifact monitoring');
    
    this.pollingInterval = setInterval(async () => {
      await this.checkArtifacts();
    }, intervalMs);

    // Check immediately
    this.checkArtifacts();
  }

  /**
   * Stop monitoring
   */
  stopMonitoring() {
    if (this.pollingInterval) {
      console.log('📡 Stopping monitoring');
      clearInterval(this.pollingInterval);
      this.pollingInterval = null;
    }
  }

  /**
   * Check for available artifacts
   */
  async checkArtifacts() {
    if (!this.projectId) return;

    let availableCount = 0;
    const totalArtifacts = Object.keys(this.artifacts).length;

    for (const artifact of Object.values(this.artifacts)) {
      // Skip if already available
      if (artifact.status === 'available') {
        availableCount++;
        continue;
      }

      // Mark as generating on first check
      if (artifact.status === 'pending') {
        artifact.status = 'generating';
        this.render();
      }

      try {
        const data = await this.apiClient[artifact.checkMethod](this.projectId);
        
        if (data) {
          console.log(`✅ ${artifact.name} available`);
          artifact.status = 'available';
          artifact.data = data;
          
          // Extract preview for summary and blueprint
          if (artifact.id === 'summary') {
            artifact.preview = this._extractSummaryPreview(data);
          } else if (artifact.id === 'blueprint') {
            artifact.preview = this._extractBlueprintPreview(data);
          } else if (artifact.id === 'targetPreview') {
            artifact.preview = this._extractTargetPreview(data);
          }
          
          availableCount++;
          this.render();
          
          // Emit event
          this._emit('artifactAvailable', { artifact });
        }
      } catch (error) {
        // 404 means not ready yet - this is expected
        if (!error.message.includes('404')) {
          console.warn(`⚠️ Error checking ${artifact.name}:`, error.message);
        }
      }
    }

    // Update overall progress
    this.overallProgress = Math.round((availableCount / totalArtifacts) * 100);
    
    // Stop polling if all artifacts are available
    if (availableCount === totalArtifacts) {
      this.stopMonitoring();
      this._emit('allArtifactsAvailable', {});
    }
  }

  /**
   * Extract preview from summary data
   */
  _extractSummaryPreview(data) {
    return {
      purpose: data.purpose || data.overview || 'N/A',
      complexity: data.complexity?.level || data.complexity || 'Unknown',
      functions: data.function_count || data.control_flow?.length || 0
    };
  }

  /**
   * Extract preview from blueprint data
   */
  _extractBlueprintPreview(data) {
    return {
      entities: data.entities?.length || 0,
      services: data.services?.length || 0,
      endpoints: data.rest_endpoints?.length || 0
    };
  }

  /**
   * Extract preview from target preview data
   */
  _extractTargetPreview(data) {
    const endpoints = data?.endpoints || [];
    const enabledEndpoints = endpoints.filter(e => e && e.enabled).length;
    const batchDisabled = endpoints.filter(e => e && e.category === 'BATCH' && e.enabled === false).length;

    const moduleCount = data?.folderStructure?.modules?.length || 0;
    return {
      endpoints: endpoints.length,
      enabledEndpoints,
      disabledBatchJobs: batchDisabled,
      modules: moduleCount
    };
  }

  /**
   * Render the UI
   */
  render() {
    this.container.innerHTML = '';

    const wrapper = document.createElement('div');
    wrapper.className = 'progressive-artifact-ui';

    // Progress bar
    const progressSection = this._createProgressSection();
    wrapper.appendChild(progressSection);

    // Artifact buttons
    const buttonsSection = this._createArtifactButtons();
    wrapper.appendChild(buttonsSection);

    // Viewer area
    const viewerSection = this._createViewerSection();
    wrapper.appendChild(viewerSection);

    // Final CTA button (if Java code is ready)
    if (this.artifacts.javaCode.status === 'available') {
      const ctaButton = this._createFinalCTA();
      wrapper.appendChild(ctaButton);
    }

    this.container.appendChild(wrapper);
  }

  /**
   * Create progress section
   */
  _createProgressSection() {
    const section = document.createElement('div');
    section.className = 'progress-section';
    section.style.cssText = 'margin-bottom: 24px;';

    const label = document.createElement('div');
    label.style.cssText = 'font-size: 14px; color: #6c757d; margin-bottom: 8px; font-weight: 500;';
    label.textContent = `Pipeline Progress: ${this.overallProgress}%`;
    section.appendChild(label);

    const progressBar = document.createElement('div');
    progressBar.style.cssText = `
      background: #e9ecef;
      border-radius: 8px;
      height: 12px;
      overflow: hidden;
      position: relative;
    `;

    const progressFill = document.createElement('div');
    progressFill.style.cssText = `
      background: linear-gradient(90deg, #0d6efd 0%, #0dcaf0 100%);
      height: 100%;
      width: ${this.overallProgress}%;
      transition: width 0.5s ease;
      border-radius: 8px;
    `;
    progressBar.appendChild(progressFill);

    section.appendChild(progressBar);

    return section;
  }

  /**
   * Create artifact buttons
   */
  _createArtifactButtons() {
    const section = document.createElement('div');
    section.className = 'artifact-buttons-section';
    section.style.cssText = 'margin-bottom: 24px;';

    const title = document.createElement('div');
    title.style.cssText = 'font-size: 16px; font-weight: 600; margin-bottom: 16px; color: #212529;';
    title.textContent = 'Artifacts (Click to View)';
    section.appendChild(title);

    const buttonsContainer = document.createElement('div');
    buttonsContainer.style.cssText = `
      display: flex;
      gap: 12px;
      flex-wrap: wrap;
    `;

    // Sort artifacts by order
    const sortedArtifacts = Object.values(this.artifacts).sort((a, b) => a.order - b.order);

    sortedArtifacts.forEach(artifact => {
      const button = this._createArtifactButton(artifact);
      buttonsContainer.appendChild(button);
    });

    section.appendChild(buttonsContainer);

    return section;
  }

  /**
   * Create individual artifact button
   */
  _createArtifactButton(artifact) {
    const button = document.createElement('button');
    button.className = 'artifact-button';
    
    const isAvailable = artifact.status === 'available';
    const isGenerating = artifact.status === 'generating';
    const isSelected = this.selectedArtifact === artifact.id;
    
    button.style.cssText = `
      padding: 16px 20px;
      border: 2px solid ${isAvailable ? '#0d6efd' : '#dee2e6'};
      border-radius: 8px;
      background: ${isSelected ? '#e7f1ff' : (isAvailable ? '#ffffff' : '#f8f9fa')};
      cursor: ${isAvailable ? 'pointer' : 'not-allowed'};
      transition: all 0.2s ease;
      min-width: 140px;
      opacity: ${isAvailable ? '1' : '0.6'};
      position: relative;
    `;

    // Icon and name
    const content = document.createElement('div');
    content.style.cssText = 'display: flex; flex-direction: column; align-items: center; gap: 8px;';

    const icon = document.createElement('div');
    icon.style.cssText = 'font-size: 32px;';
    icon.textContent = artifact.icon;
    content.appendChild(icon);

    const name = document.createElement('div');
    name.style.cssText = 'font-weight: 600; font-size: 14px; color: #212529;';
    name.textContent = artifact.name;
    content.appendChild(name);

    // Status badge
    const statusBadge = document.createElement('div');
    statusBadge.style.cssText = `
      font-size: 12px;
      padding: 2px 8px;
      border-radius: 10px;
      font-weight: 500;
    `;

    if (isAvailable) {
      statusBadge.textContent = '✓ Ready';
      statusBadge.style.background = '#d1e7dd';
      statusBadge.style.color = '#0f5132';
    } else if (isGenerating) {
      statusBadge.textContent = '⏳ Generating...';
      statusBadge.style.background = '#fff3cd';
      statusBadge.style.color = '#856404';
    } else {
      statusBadge.textContent = '⏸ Pending';
      statusBadge.style.background = '#e9ecef';
      statusBadge.style.color = '#6c757d';
    }
    content.appendChild(statusBadge);

    button.appendChild(content);

    // Click handler
    if (isAvailable) {
      button.onclick = () => this.selectArtifact(artifact.id);
      
      button.onmouseenter = () => {
        if (!isSelected) {
          button.style.background = '#f0f7ff';
          button.style.transform = 'translateY(-2px)';
          button.style.boxShadow = '0 4px 12px rgba(13, 110, 253, 0.2)';
        }
      };
      
      button.onmouseleave = () => {
        if (!isSelected) {
          button.style.background = '#ffffff';
          button.style.transform = 'translateY(0)';
          button.style.boxShadow = 'none';
        }
      };
    }

    return button;
  }

  /**
   * Create viewer section
   */
  _createViewerSection() {
    const section = document.createElement('div');
    section.className = 'artifact-viewer-section';
    section.style.cssText = `
      background: #ffffff;
      border: 2px solid #dee2e6;
      border-radius: 8px;
      min-height: 400px;
      padding: 24px;
    `;

    if (!this.selectedArtifact) {
      // Empty state
      const emptyState = document.createElement('div');
      emptyState.style.cssText = `
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        height: 400px;
        color: #6c757d;
      `;

      const icon = document.createElement('div');
      icon.style.cssText = 'font-size: 64px; margin-bottom: 16px; opacity: 0.5;';
      icon.textContent = '👆';
      emptyState.appendChild(icon);

      const text = document.createElement('div');
      text.style.cssText = 'font-size: 16px;';
      text.textContent = 'Select an artifact above to view its contents';
      emptyState.appendChild(text);

      section.appendChild(emptyState);
    } else {
      // Show selected artifact
      const artifact = this.artifacts[this.selectedArtifact];
      const artifactView = this._createArtifactView(artifact);
      section.appendChild(artifactView);
    }

    return section;
  }

  /**
   * Create artifact view
   */
  _createArtifactView(artifact) {
    const view = document.createElement('div');
    view.className = 'artifact-view';

    // Header
    const header = document.createElement('div');
    header.style.cssText = `
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 20px;
      padding-bottom: 16px;
      border-bottom: 2px solid #dee2e6;
    `;

    const titleSection = document.createElement('div');
    const title = document.createElement('div');
    title.style.cssText = 'font-size: 20px; font-weight: 600; color: #212529;';
    title.textContent = `${artifact.icon} ${artifact.fullName}`;
    titleSection.appendChild(title);

    const description = document.createElement('div');
    description.style.cssText = 'font-size: 14px; color: #6c757d; margin-top: 4px;';
    description.textContent = artifact.description;
    titleSection.appendChild(description);

    header.appendChild(titleSection);

    // Actions
    const actions = document.createElement('div');
    actions.style.cssText = 'display: flex; gap: 8px;';

    const downloadBtn = document.createElement('button');
    downloadBtn.className = 'btn btn-sm btn-outline-secondary';
    downloadBtn.textContent = '⬇️ Download';
    downloadBtn.onclick = () => this.downloadArtifact(artifact.id);
    actions.appendChild(downloadBtn);

    header.appendChild(actions);
    view.appendChild(header);

    // Preview (for summary and blueprint)
    if (artifact.preview) {
      const preview = this._createPreviewCard(artifact);
      view.appendChild(preview);
    }

    // Content - Render using TreeViewer for structured data
    const content = document.createElement('div');
    content.style.cssText = `
      background: #f8f9fa;
      border-radius: 4px;
      padding: 16px;
      max-height: 500px;
      overflow: auto;
    `;

    // Try to use TreeViewer for structured data (AST, IR, etc.)
    try {
      let jsonData = artifact.data;
      
      // If it's a string, try to parse it
      if (typeof jsonData === 'string') {
        jsonData = JSON.parse(jsonData);
      }
      
      // Use TreeViewer for structured artifacts
      if (typeof TreeViewer !== 'undefined' && ['ast', 'ir', 'summary', 'blueprint', 'targetPreview'].includes(artifact.id)) {
        const treeViewer = new TreeViewer(content);
        treeViewer.loadTree(jsonData, artifact.id);
      } else {
        // Fallback to basic JSON tree
        const jsonTree = this._createJSONTree(jsonData);
        content.appendChild(jsonTree);
      }
    } catch (error) {
      // If parsing fails, show as plain text
      console.warn('Failed to parse JSON, showing as text:', error);
      content.style.fontFamily = 'monospace';
      content.style.fontSize = '13px';
      content.style.lineHeight = '1.6';
      
      const contentText = typeof artifact.data === 'string'
        ? artifact.data
        : JSON.stringify(artifact.data, null, 2);
      
      content.textContent = contentText;
    }

    view.appendChild(content);

    return view;
  }

  /**
   * Create collapsible JSON tree
   */
  _createJSONTree(obj, level = 0, key = null) {
    const container = document.createElement('div');
    container.style.cssText = `
      padding-left: ${level * 20}px;
      font-family: monospace;
      font-size: 13px;
      line-height: 1.8;
    `;

    // Handle null/undefined
    if (obj === null || obj === undefined) {
      const value = document.createElement('span');
      value.style.color = '#808080';
      value.textContent = String(obj);
      container.appendChild(value);
      return container;
    }

    // Handle primitives
    if (typeof obj !== 'object') {
      const value = document.createElement('span');
      value.style.color = this._getJSONColor(obj);
      value.textContent = typeof obj === 'string' ? `"${obj}"` : String(obj);
      container.appendChild(value);
      return container;
    }

    const isArray = Array.isArray(obj);
    const entries = isArray ? obj.map((v, i) => [i, v]) : Object.entries(obj);

    // Opening bracket
    const openLine = document.createElement('div');
    openLine.style.cssText = 'display: flex; align-items: center;';

    // Key (if provided)
    if (key !== null) {
      const keySpan = document.createElement('span');
      keySpan.style.cssText = 'color: #0066cc; font-weight: 600;';
      keySpan.textContent = `"${key}": `;
      openLine.appendChild(keySpan);
    }

    const openBracket = document.createElement('span');
    openBracket.style.color = '#666';
    openBracket.textContent = isArray ? '[' : '{';
    openLine.appendChild(openBracket);

    if (entries.length > 0) {
      // Collapse/expand button
      const toggleBtn = document.createElement('button');
      toggleBtn.textContent = '▼';
      toggleBtn.style.cssText = `
        border: none;
        background: none;
        cursor: pointer;
        padding: 0 6px;
        color: #0d6efd;
        font-size: 12px;
        margin-left: 4px;
      `;
      openLine.appendChild(toggleBtn);

      // Count badge
      const countBadge = document.createElement('span');
      countBadge.style.cssText = 'color: #6c757d; font-size: 11px; margin-left: 4px;';
      countBadge.textContent = `${entries.length} ${isArray ? 'items' : 'keys'}`;
      openLine.appendChild(countBadge);

      container.appendChild(openLine);

      // Children container
      const childrenContainer = document.createElement('div');
      childrenContainer.style.cssText = 'margin-left: 20px;';

      entries.forEach(([k, v], index) => {
        const line = document.createElement('div');
        line.style.cssText = 'margin: 2px 0;';

        // Key (for objects)
        if (!isArray) {
          const keySpan = document.createElement('span');
          keySpan.style.cssText = 'color: #0066cc; font-weight: 600;';
          keySpan.textContent = `"${k}": `;
          line.appendChild(keySpan);
        } else {
          // Array index
          const indexSpan = document.createElement('span');
          indexSpan.style.cssText = 'color: #999; margin-right: 4px;';
          indexSpan.textContent = `${k}:`;
          line.appendChild(indexSpan);
        }

        // Value
        if (typeof v === 'object' && v !== null) {
          const nested = this._createJSONTree(v, 0, null);
          line.appendChild(nested);
        } else {
          const valueSpan = document.createElement('span');
          valueSpan.style.color = this._getJSONColor(v);
          valueSpan.textContent = typeof v === 'string' ? `"${v}"` : String(v);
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
      toggleBtn.onclick = (e) => {
        e.stopPropagation();
        const isCollapsed = childrenContainer.style.display === 'none';
        childrenContainer.style.display = isCollapsed ? 'block' : 'none';
        toggleBtn.textContent = isCollapsed ? '▼' : '▶';
        countBadge.style.display = isCollapsed ? 'none' : 'inline';
      };
    } else {
      container.appendChild(openLine);
    }

    // Closing bracket
    const closeLine = document.createElement('div');
    const closeBracket = document.createElement('span');
    closeBracket.style.color = '#666';
    closeBracket.textContent = isArray ? ']' : '}';
    closeLine.appendChild(closeBracket);
    container.appendChild(closeLine);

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
   * Create preview card
   */
  _createPreviewCard(artifact) {
    const card = document.createElement('div');
    card.style.cssText = `
      background: #e7f1ff;
      border-left: 4px solid #0d6efd;
      padding: 16px;
      margin-bottom: 20px;
      border-radius: 4px;
    `;

    const title = document.createElement('div');
    title.style.cssText = 'font-weight: 600; margin-bottom: 12px; color: #084298;';
    title.textContent = 'Quick Preview';
    card.appendChild(title);

    const previewContent = document.createElement('div');
    previewContent.style.cssText = 'display: flex; flex-direction: column; gap: 8px;';

    Object.entries(artifact.preview).forEach(([key, value]) => {
      const item = document.createElement('div');
      item.style.cssText = 'font-size: 14px;';
      
      const label = document.createElement('span');
      label.style.cssText = 'font-weight: 500; color: #495057;';
      label.textContent = `${key.charAt(0).toUpperCase() + key.slice(1)}: `;
      
      const valueSpan = document.createElement('span');
      valueSpan.style.cssText = 'color: #212529;';
      valueSpan.textContent = value;
      
      item.appendChild(label);
      item.appendChild(valueSpan);
      previewContent.appendChild(item);
    });

    card.appendChild(previewContent);

    return card;
  }

  /**
   * Create final CTA button
   */
  _createFinalCTA() {
    const section = document.createElement('div');
    section.style.cssText = 'margin-top: 32px; text-align: center;';

    const button = document.createElement('button');
    button.className = 'btn btn-lg btn-success';
    button.style.cssText = `
      padding: 16px 48px;
      font-size: 18px;
      font-weight: 600;
      border-radius: 8px;
      box-shadow: 0 4px 12px rgba(25, 135, 84, 0.3);
      transition: all 0.2s ease;
    `;
    button.textContent = '🎯 View Converted Java Code';
    button.onclick = () => this._emit('viewFinalCode', {});

    button.onmouseenter = () => {
      button.style.transform = 'translateY(-2px)';
      button.style.boxShadow = '0 6px 16px rgba(25, 135, 84, 0.4)';
    };

    button.onmouseleave = () => {
      button.style.transform = 'translateY(0)';
      button.style.boxShadow = '0 4px 12px rgba(25, 135, 84, 0.3)';
    };

    section.appendChild(button);

    return section;
  }

  /**
   * Select an artifact to view
   */
  selectArtifact(artifactId) {
    const artifact = this.artifacts[artifactId];
    
    if (artifact.status !== 'available') {
      return;
    }

    this.selectedArtifact = artifactId;
    this.render();
    
    this._emit('artifactSelected', { artifact });
  }

  /**
   * Download artifact
   */
  downloadArtifact(artifactId) {
    const artifact = this.artifacts[artifactId];
    
    if (!artifact.data) return;

    try {
      const content = typeof artifact.data === 'string'
        ? artifact.data
        : JSON.stringify(artifact.data, null, 2);

      const blob = new Blob([content], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${artifact.id}_${this.projectId}.json`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);

      console.log(`✅ Downloaded ${artifact.name}`);
    } catch (error) {
      console.error('❌ Failed to download:', error);
      alert('Failed to download artifact');
    }
  }

  /**
   * Clear and reset
   */
  clear() {
    this.stopMonitoring();
    this.selectedArtifact = null;
    Object.values(this.artifacts).forEach(artifact => {
      artifact.status = 'pending';
      artifact.data = null;
      artifact.preview = null;
    });
    this.overallProgress = 0;
    this.container.innerHTML = '';
  }

  /**
   * Event system
   */
  on(event, callback) {
    if (!this.eventListeners) {
      this.eventListeners = {};
    }
    if (!this.eventListeners[event]) {
      this.eventListeners[event] = [];
    }
    this.eventListeners[event].push(callback);
  }

  _emit(event, data) {
    if (!this.eventListeners || !this.eventListeners[event]) return;
    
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
window.ProgressiveArtifactUI = ProgressiveArtifactUI;

// Export for use in other modules
if (typeof module !== 'undefined' && module.exports) {
  module.exports = { ProgressiveArtifactUI };
}
