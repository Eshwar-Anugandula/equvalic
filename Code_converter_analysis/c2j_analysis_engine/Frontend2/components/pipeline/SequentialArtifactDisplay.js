/**
 * Sequential Artifact Display
 * 
 * Displays generated artifacts (AST, IR, Summary, Blueprint) in sequential order
 * as they are generated during the conversion pipeline.
 */

class SequentialArtifactDisplay {
  constructor(containerElement, apiClient) {
    this.container = containerElement;
    this.apiClient = apiClient;
    this.projectId = null;
    this.artifacts = [];
    this.pollingInterval = null;
    this.artifactViewer = null;
    
    // Define artifact sequence
    this.artifactSequence = [
      {
        id: 'ast',
        name: 'Abstract Syntax Tree',
        icon: '🌳',
        description: 'Parsed COBOL structure',
        stage: 'parse_cobol',
        checkMethod: 'getAST'
      },
      {
        id: 'ir',
        name: 'Intermediate Representation',
        icon: '🔄',
        description: 'Transformed IR with dependencies',
        stage: 'build_ir',
        checkMethod: 'getIR'
      },
      {
        id: 'summary',
        name: 'Program Summary',
        icon: '📋',
        description: 'LLM-generated program analysis',
        stage: 'design_blueprint',
        checkMethod: 'getProgramSummary'
      },
      {
        id: 'blueprint',
        name: 'Java Blueprint',
        icon: '📐',
        description: 'Java architecture design',
        stage: 'design_blueprint',
        checkMethod: 'getBlueprint'
      }
    ];
  }

  /**
   * Initialize display for a project
   */
  initialize(projectId) {
    this.projectId = projectId;
    this.artifacts = [];
    this.render();
  }

  /**
   * Start monitoring for new artifacts
   */
  startMonitoring(intervalMs = 2000) {
    if (this.pollingInterval) {
      console.warn('⚠️ Already monitoring artifacts');
      return;
    }

    console.log('📡 Starting artifact monitoring');
    
    this.pollingInterval = setInterval(async () => {
      await this.checkForNewArtifacts();
    }, intervalMs);

    // Check immediately
    this.checkForNewArtifacts();
  }

  /**
   * Stop monitoring
   */
  stopMonitoring() {
    if (this.pollingInterval) {
      console.log('📡 Stopping artifact monitoring');
      clearInterval(this.pollingInterval);
      this.pollingInterval = null;
    }
  }

  /**
   * Check for newly generated artifacts
   */
  async checkForNewArtifacts() {
    if (!this.projectId) return;

    for (const artifactDef of this.artifactSequence) {
      // Skip if already loaded
      if (this.artifacts.find(a => a.id === artifactDef.id)) {
        continue;
      }

      try {
        // Try to fetch the artifact
        const content = await this.apiClient[artifactDef.checkMethod](this.projectId);
        
        if (content) {
          console.log(`✅ New artifact available: ${artifactDef.name}`);
          
          // Add to artifacts list
          this.artifacts.push({
            ...artifactDef,
            content: content,
            timestamp: new Date().toISOString(),
            status: 'available'
          });

          // Re-render to show new artifact
          this.render();
          
          // Emit event
          this._emit('artifactAvailable', { artifact: artifactDef });
        }
      } catch (error) {
        // Artifact not yet available - this is expected
        if (!error.message.includes('404')) {
          console.warn(`⚠️ Error checking ${artifactDef.name}:`, error.message);
        }
      }
    }
  }

  /**
   * Render the sequential artifact display
   */
  render() {
    this.container.innerHTML = '';

    const wrapper = document.createElement('div');
    wrapper.className = 'sequential-artifacts';
    wrapper.style.cssText = `
      display: flex;
      flex-direction: column;
      gap: 16px;
      padding: 16px;
    `;

    // Render each artifact in sequence
    this.artifactSequence.forEach((artifactDef, index) => {
      const artifact = this.artifacts.find(a => a.id === artifactDef.id);
      const card = this._createArtifactCard(artifactDef, artifact, index);
      wrapper.appendChild(card);
    });

    this.container.appendChild(wrapper);
  }

  /**
   * Create artifact card
   */
  _createArtifactCard(artifactDef, artifact, index) {
    const card = document.createElement('div');
    card.className = 'artifact-card';
    
    const isAvailable = !!artifact;
    const isExpanded = isAvailable && this.expandedArtifact === artifactDef.id;
    
    card.style.cssText = `
      background: ${isAvailable ? '#ffffff' : '#f8f9fa'};
      border: 2px solid ${isAvailable ? '#0d6efd' : '#dee2e6'};
      border-radius: 8px;
      padding: 16px;
      transition: all 0.3s ease;
      opacity: ${isAvailable ? '1' : '0.6'};
    `;

    // Header
    const header = document.createElement('div');
    header.style.cssText = `
      display: flex;
      align-items: center;
      justify-content: space-between;
      cursor: ${isAvailable ? 'pointer' : 'default'};
    `;

    if (isAvailable) {
      header.onclick = () => this.toggleArtifact(artifactDef.id);
    }

    // Left side: icon, name, description
    const leftSide = document.createElement('div');
    leftSide.style.cssText = 'display: flex; align-items: center; gap: 12px;';

    const stepNumber = document.createElement('div');
    stepNumber.style.cssText = `
      width: 32px;
      height: 32px;
      border-radius: 50%;
      background: ${isAvailable ? '#0d6efd' : '#6c757d'};
      color: white;
      display: flex;
      align-items: center;
      justify-content: center;
      font-weight: bold;
      font-size: 14px;
    `;
    stepNumber.textContent = index + 1;
    leftSide.appendChild(stepNumber);

    const icon = document.createElement('div');
    icon.style.cssText = 'font-size: 24px;';
    icon.textContent = artifactDef.icon;
    leftSide.appendChild(icon);

    const textContainer = document.createElement('div');
    
    const name = document.createElement('div');
    name.style.cssText = 'font-weight: 600; font-size: 16px; color: #212529;';
    name.textContent = artifactDef.name;
    textContainer.appendChild(name);

    const description = document.createElement('div');
    description.style.cssText = 'font-size: 13px; color: #6c757d; margin-top: 2px;';
    description.textContent = artifactDef.description;
    textContainer.appendChild(description);

    leftSide.appendChild(textContainer);
    header.appendChild(leftSide);

    // Right side: status badge
    const statusBadge = document.createElement('div');
    statusBadge.style.cssText = `
      padding: 4px 12px;
      border-radius: 12px;
      font-size: 12px;
      font-weight: 600;
      background: ${isAvailable ? '#d1e7dd' : '#e9ecef'};
      color: ${isAvailable ? '#0f5132' : '#6c757d'};
    `;
    statusBadge.textContent = isAvailable ? '✓ Available' : 'Pending...';
    header.appendChild(statusBadge);

    card.appendChild(header);

    // Expanded content (if available and expanded)
    if (isAvailable && isExpanded) {
      const contentContainer = document.createElement('div');
      contentContainer.style.cssText = `
        margin-top: 16px;
        padding-top: 16px;
        border-top: 1px solid #dee2e6;
      `;

      // Action buttons
      const actions = document.createElement('div');
      actions.style.cssText = 'display: flex; gap: 8px; margin-bottom: 12px;';

      const viewBtn = document.createElement('button');
      viewBtn.className = 'btn btn-sm btn-primary';
      viewBtn.textContent = '👁️ View Full';
      viewBtn.onclick = (e) => {
        e.stopPropagation();
        this.viewArtifactFull(artifactDef.id);
      };
      actions.appendChild(viewBtn);

      const downloadBtn = document.createElement('button');
      downloadBtn.className = 'btn btn-sm btn-outline-secondary';
      downloadBtn.textContent = '⬇️ Download';
      downloadBtn.onclick = (e) => {
        e.stopPropagation();
        this.downloadArtifact(artifactDef.id);
      };
      actions.appendChild(downloadBtn);

      contentContainer.appendChild(actions);

      // Preview
      const preview = this._createArtifactPreview(artifact);
      contentContainer.appendChild(preview);

      card.appendChild(contentContainer);
    }

    return card;
  }

  /**
   * Create artifact preview
   */
  _createArtifactPreview(artifact) {
    const preview = document.createElement('div');
    preview.style.cssText = `
      background: #f8f9fa;
      border-radius: 4px;
      padding: 12px;
      max-height: 200px;
      overflow: auto;
      font-family: monospace;
      font-size: 12px;
      line-height: 1.5;
    `;

    try {
      const content = typeof artifact.content === 'string' 
        ? artifact.content 
        : JSON.stringify(artifact.content, null, 2);
      
      // Show first 500 characters
      const previewText = content.substring(0, 500);
      preview.textContent = previewText + (content.length > 500 ? '\n...' : '');
    } catch (error) {
      preview.textContent = 'Error displaying preview';
    }

    return preview;
  }

  /**
   * Toggle artifact expansion
   */
  toggleArtifact(artifactId) {
    if (this.expandedArtifact === artifactId) {
      this.expandedArtifact = null;
    } else {
      this.expandedArtifact = artifactId;
    }
    this.render();
  }

  /**
   * View artifact in full viewer
   */
  viewArtifactFull(artifactId) {
    const artifact = this.artifacts.find(a => a.id === artifactId);
    if (!artifact) return;

    // Emit event for parent to handle
    this._emit('viewArtifactFull', { artifact });
  }

  /**
   * Download artifact
   */
  downloadArtifact(artifactId) {
    const artifact = this.artifacts.find(a => a.id === artifactId);
    if (!artifact) return;

    try {
      const content = typeof artifact.content === 'string'
        ? artifact.content
        : JSON.stringify(artifact.content, null, 2);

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
      console.error('❌ Failed to download artifact:', error);
      alert('Failed to download artifact');
    }
  }

  /**
   * Get artifact by ID
   */
  getArtifact(artifactId) {
    return this.artifacts.find(a => a.id === artifactId);
  }

  /**
   * Get all available artifacts
   */
  getAvailableArtifacts() {
    return [...this.artifacts];
  }

  /**
   * Clear all artifacts
   */
  clear() {
    this.stopMonitoring();
    this.artifacts = [];
    this.expandedArtifact = null;
    this.render();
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

  /**
   * Destroy and cleanup
   */
  destroy() {
    this.stopMonitoring();
    this.container.innerHTML = '';
    this.artifacts = [];
    this.eventListeners = {};
  }
}

// Export for browser use
window.SequentialArtifactDisplay = SequentialArtifactDisplay;

// Export for use in other modules
if (typeof module !== 'undefined' && module.exports) {
  module.exports = { SequentialArtifactDisplay };
}
