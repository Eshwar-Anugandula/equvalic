/**
 * Interactive Tree Viewer
 * 
 * Advanced tree visualization for AST, IR, and Dependency Graphs
 * Features:
 * - Collapsible/expandable nodes
 * - Search and filter
 * - Syntax highlighting
 * - Node type badges
 * - Path breadcrumbs
 * - Export options
 */

class TreeViewer {
  constructor(containerElement) {
    this.container = containerElement;
    this.data = null;
    this.dataType = null; // 'ast', 'ir', 'dependency_graph'
    this.expandedNodes = new Set();
    this.searchTerm = '';
    this.selectedNode = null;
  }

  /**
   * Load and display tree data
   */
  loadTree(data, dataType = 'ast') {
    this.data = typeof data === 'string' ? JSON.parse(data) : data;
    this.dataType = dataType;
    this.expandedNodes.clear();
    this.selectedNode = null;
    this.searchTerm = '';
    
    this.render();
  }

  /**
   * Main render method
   */
  render() {
    this.container.innerHTML = '';
    
    const viewer = document.createElement('div');
    viewer.className = 'tree-viewer';
    viewer.style.cssText = 'height: 100%; display: flex; flex-direction: column; background: white; border-radius: 8px; overflow: hidden;';
    
    // Toolbar
    const toolbar = this._createToolbar();
    viewer.appendChild(toolbar);
    
    // Tree container with scrolling
    const treeContainer = document.createElement('div');
    treeContainer.className = 'tree-container';
    treeContainer.style.cssText = 'flex: 1; overflow-y: auto; padding: 16px; font-family: monospace; font-size: 13px; line-height: 1.6;';
    
    // Render tree based on type
    const tree = this._renderTree(this.data);
    treeContainer.appendChild(tree);
    
    viewer.appendChild(treeContainer);
    
    // Info panel (if node selected)
    if (this.selectedNode) {
      const infoPanel = this._createInfoPanel();
      viewer.appendChild(infoPanel);
    }
    
    this.container.appendChild(viewer);
  }

  /**
   * Create toolbar with controls
   */
  _createToolbar() {
    const toolbar = document.createElement('div');
    toolbar.style.cssText = 'display: flex; align-items: center; gap: 12px; padding: 12px 16px; background: #f8f9fa; border-bottom: 1px solid #dee2e6;';
    
    // Title
    const title = document.createElement('div');
    title.style.cssText = 'font-weight: 600; color: #212529; flex: 1;';
    title.textContent = this._getTitle();
    toolbar.appendChild(title);
    
    // Search box
    const searchContainer = document.createElement('div');
    searchContainer.style.cssText = 'position: relative;';
    
    const searchInput = document.createElement('input');
    searchInput.type = 'text';
    searchInput.placeholder = 'Search nodes...';
    searchInput.value = this.searchTerm;
    searchInput.style.cssText = 'padding: 6px 32px 6px 12px; border: 1px solid #ced4da; border-radius: 4px; font-size: 13px; width: 200px;';
    searchInput.oninput = (e) => {
      this.searchTerm = e.target.value.toLowerCase();
      this.render();
    };
    searchContainer.appendChild(searchInput);
    
    const searchIcon = document.createElement('span');
    searchIcon.textContent = '🔍';
    searchIcon.style.cssText = 'position: absolute; right: 8px; top: 50%; transform: translateY(-50%); pointer-events: none;';
    searchContainer.appendChild(searchIcon);
    
    toolbar.appendChild(searchContainer);
    
    // Expand/Collapse All button
    const expandBtn = document.createElement('button');
    expandBtn.textContent = this.expandedNodes.size > 0 ? 'Collapse All' : 'Expand All';
    expandBtn.style.cssText = 'padding: 6px 12px; border: 1px solid #0d6efd; background: white; color: #0d6efd; border-radius: 4px; cursor: pointer; font-size: 13px;';
    expandBtn.onclick = () => this._toggleAllNodes();
    toolbar.appendChild(expandBtn);
    
    // Export button
    const exportBtn = document.createElement('button');
    exportBtn.textContent = '⬇ Export';
    exportBtn.style.cssText = 'padding: 6px 12px; border: 1px solid #6c757d; background: white; color: #6c757d; border-radius: 4px; cursor: pointer; font-size: 13px;';
    exportBtn.onclick = () => this._exportTree();
    toolbar.appendChild(exportBtn);
    
    return toolbar;
  }

  /**
   * Render tree recursively
   */
  _renderTree(node, path = [], level = 0) {
    const container = document.createElement('div');
    
    if (node === null || node === undefined) {
      container.textContent = 'null';
      container.style.color = '#6c757d';
      return container;
    }
    
    // Primitive values
    if (typeof node !== 'object') {
      const valueSpan = document.createElement('span');
      valueSpan.style.color = this._getValueColor(node);
      valueSpan.textContent = JSON.stringify(node);
      container.appendChild(valueSpan);
      return container;
    }
    
    // Check if node matches search
    const nodeStr = JSON.stringify(node).toLowerCase();
    const matchesSearch = !this.searchTerm || nodeStr.includes(this.searchTerm);
    
    if (!matchesSearch && level > 0) {
      return container; // Skip non-matching nodes
    }
    
    const isArray = Array.isArray(node);
    const nodeId = path.join('.');
    const isExpanded = this.expandedNodes.has(nodeId);
    
    // Node line
    const nodeLine = document.createElement('div');
    nodeLine.style.cssText = `
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 4px 8px;
      margin-left: ${level * 20}px;
      border-radius: 4px;
      cursor: pointer;
      transition: background 0.2s;
    `;
    
    nodeLine.onmouseenter = () => {
      nodeLine.style.background = '#f8f9fa';
    };
    nodeLine.onmouseleave = () => {
      nodeLine.style.background = this.selectedNode === nodeId ? '#e7f3ff' : '';
    };
    
    if (this.selectedNode === nodeId) {
      nodeLine.style.background = '#e7f3ff';
    }
    
    // Expand/collapse button
    const hasChildren = this._hasChildren(node);
    if (hasChildren) {
      const toggleBtn = document.createElement('span');
      toggleBtn.textContent = isExpanded ? '▼' : '▶';
      toggleBtn.style.cssText = 'color: #0d6efd; font-size: 10px; width: 12px; text-align: center;';
      nodeLine.appendChild(toggleBtn);
    } else {
      const spacer = document.createElement('span');
      spacer.style.width = '12px';
      nodeLine.appendChild(spacer);
    }
    
    // Node type badge (for AST/IR)
    if (node.type) {
      const badge = document.createElement('span');
      badge.textContent = node.type;
      badge.style.cssText = `
        padding: 2px 6px;
        background: ${this._getNodeTypeColor(node.type)};
        color: white;
        border-radius: 3px;
        font-size: 11px;
        font-weight: 500;
      `;
      nodeLine.appendChild(badge);
    }
    
    // Node label
    const label = document.createElement('span');
    label.style.cssText = 'flex: 1; color: #212529;';
    label.textContent = this._getNodeLabel(node, path);
    nodeLine.appendChild(label);
    
    // Node metadata (count, size, etc.)
    const metadata = this._getNodeMetadata(node);
    if (metadata) {
      const metaSpan = document.createElement('span');
      metaSpan.style.cssText = 'font-size: 11px; color: #6c757d;';
      metaSpan.textContent = metadata;
      nodeLine.appendChild(metaSpan);
    }
    
    // Click handler
    nodeLine.onclick = (e) => {
      e.stopPropagation();
      if (hasChildren) {
        if (isExpanded) {
          this.expandedNodes.delete(nodeId);
        } else {
          this.expandedNodes.add(nodeId);
        }
      }
      this.selectedNode = nodeId;
      this.render();
    };
    
    container.appendChild(nodeLine);
    
    // Children (if expanded)
    if (hasChildren && isExpanded) {
      const childrenContainer = document.createElement('div');
      
      if (isArray) {
        node.forEach((child, index) => {
          const childTree = this._renderTree(child, [...path, index], level + 1);
          if (childTree.children.length > 0) {
            childrenContainer.appendChild(childTree);
          }
        });
      } else {
        Object.entries(node).forEach(([key, value]) => {
          // Skip certain keys for cleaner display
          if (this._shouldSkipKey(key)) return;
          
          const childTree = this._renderTree(value, [...path, key], level + 1);
          if (childTree.children.length > 0) {
            childrenContainer.appendChild(childTree);
          }
        });
      }
      
      container.appendChild(childrenContainer);
    }
    
    return container;
  }

  /**
   * Create info panel for selected node
   */
  _createInfoPanel() {
    const panel = document.createElement('div');
    panel.style.cssText = 'border-top: 1px solid #dee2e6; background: #f8f9fa; padding: 16px; max-height: 200px; overflow-y: auto;';
    
    const node = this._getNodeByPath(this.selectedNode);
    
    const title = document.createElement('div');
    title.style.cssText = 'font-weight: 600; margin-bottom: 8px; color: #212529;';
    title.textContent = 'Node Details';
    panel.appendChild(title);
    
    const details = document.createElement('pre');
    details.style.cssText = 'margin: 0; font-size: 12px; color: #495057; white-space: pre-wrap; word-wrap: break-word;';
    details.textContent = JSON.stringify(node, null, 2);
    panel.appendChild(details);
    
    return panel;
  }

  /**
   * Get node by path
   */
  _getNodeByPath(path) {
    if (!path) return null;
    const parts = path.split('.');
    let node = this.data;
    for (const part of parts) {
      if (node === null || node === undefined) return null;
      node = node[part];
    }
    return node;
  }

  /**
   * Check if node has children
   */
  _hasChildren(node) {
    if (typeof node !== 'object' || node === null) return false;
    if (Array.isArray(node)) return node.length > 0;
    const keys = Object.keys(node).filter(k => !this._shouldSkipKey(k));
    return keys.length > 0;
  }

  /**
   * Should skip key in display
   */
  _shouldSkipKey(key) {
    // Skip metadata keys that clutter the view
    const skipKeys = ['location', 'line', 'column', 'symbol', 'symbolName', 'compilationUnit'];
    return skipKeys.includes(key);
  }

  /**
   * Get node label
   */
  _getNodeLabel(node, path) {
    const key = path[path.length - 1];
    
    // For AST nodes
    if (node.type) {
      if (node.name) return `${node.name}`;
      if (node.value) return `= ${node.value}`;
      if (node.text && node.text.length < 30) return `"${node.text}"`;
      return node.type;
    }
    
    // For dependency graph
    if (node.program_name) return node.program_name;
    if (node.calls) return `Calls (${node.calls.length})`;
    if (node.called_by) return `Called By (${node.called_by.length})`;
    
    // For IR
    if (node.stype) return node.stype;
    
    // Default: use key
    return key !== undefined ? String(key) : 'root';
  }

  /**
   * Get node metadata
   */
  _getNodeMetadata(node) {
    if (Array.isArray(node)) {
      return `[${node.length}]`;
    }
    
    if (typeof node === 'object' && node !== null) {
      const keys = Object.keys(node).filter(k => !this._shouldSkipKey(k));
      if (keys.length > 0) {
        return `{${keys.length}}`;
      }
    }
    
    return null;
  }

  /**
   * Get color for node type
   */
  _getNodeTypeColor(type) {
    const typeColors = {
      // Control flow
      'ifStatement': '#dc3545',
      'evaluateStatement': '#fd7e14',
      'whenClause': '#ffc107',
      'when': '#ffc107',
      'performStatement': '#20c997',
      
      // Statements
      'moveStatement': '#0dcaf0',
      'computeStatement': '#6610f2',
      'displayStatement': '#d63384',
      'acceptStatement': '#6f42c1',
      
      // Data
      'dataDescriptionEntry': '#0d6efd',
      'workingStorageSection': '#198754',
      'fileSection': '#20c997',
      
      // IR
      'MOVE': '#0dcaf0',
      'COMPUTE': '#6610f2',
      'IF': '#dc3545',
      'PERFORM': '#20c997',
      'DISPLAY': '#d63384',
      
      // Default
      'default': '#6c757d'
    };
    
    return typeColors[type] || typeColors.default;
  }

  /**
   * Get color for value type
   */
  _getValueColor(value) {
    if (value === null) return '#6c757d';
    if (typeof value === 'string') return '#198754';
    if (typeof value === 'number') return '#0d6efd';
    if (typeof value === 'boolean') return '#d63384';
    return '#212529';
  }

  /**
   * Get title based on data type
   */
  _getTitle() {
    const titles = {
      'ast': '🌳 Abstract Syntax Tree',
      'ir': '⚙️ Intermediate Representation',
      'dependency_graph': '🔗 Dependency Graph',
      'summary': '📊 Program Summary',
      'blueprint': '📐 Java Blueprint',
      'targetPreview': '🧭 Target Architecture Preview'
    };
    return titles[this.dataType] || '📄 Tree View';
  }

  /**
   * Toggle all nodes
   */
  _toggleAllNodes() {
    if (this.expandedNodes.size > 0) {
      this.expandedNodes.clear();
    } else {
      this._expandAll(this.data, []);
    }
    this.render();
  }

  /**
   * Expand all nodes recursively
   */
  _expandAll(node, path, maxDepth = 3) {
    if (path.length >= maxDepth) return;
    
    const nodeId = path.join('.');
    if (this._hasChildren(node)) {
      this.expandedNodes.add(nodeId);
      
      if (Array.isArray(node)) {
        node.forEach((child, index) => {
          this._expandAll(child, [...path, index], maxDepth);
        });
      } else if (typeof node === 'object' && node !== null) {
        Object.entries(node).forEach(([key, value]) => {
          if (!this._shouldSkipKey(key)) {
            this._expandAll(value, [...path, key], maxDepth);
          }
        });
      }
    }
  }

  /**
   * Export tree
   */
  _exportTree() {
    const blob = new Blob([JSON.stringify(this.data, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${this.dataType}_${Date.now()}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }

  /**
   * Clear viewer
   */
  clear() {
    this.container.innerHTML = '';
    this.data = null;
    this.expandedNodes.clear();
    this.selectedNode = null;
  }
}

// Export for browser use
window.TreeViewer = TreeViewer;

// Export for use in other modules
if (typeof module !== 'undefined' && module.exports) {
  module.exports = { TreeViewer };
}
