/**
 * Conversion Health Card — developer-facing diagnostics UI.
 *
 * Fetches GET /api/v1/cobol/{projectId}/conversion-health-card and renders
 * a gate-by-gate status dashboard with per-program drill-down.
 *
 * Usage:
 *   <div id="conversion-health-card"></div>
 *   <script src="/static/conversion-health-card.js"></script>
 *   <script>renderConversionHealthCard('conversion-health-card', projectId);</script>
 */

/* global sessionId */

const STATUS_ICONS = {
  pass: '✅',
  warning: '⚠️',
  fail: '❌',
  skip: '⏭️',
};

const STATUS_COLORS = {
  pass: '#22c55e',
  warning: '#f59e0b',
  fail: '#ef4444',
  skip: '#94a3b8',
};

const OVERALL_LABELS = {
  healthy: { icon: '💚', label: 'Healthy', color: '#22c55e' },
  needs_review: { icon: '🟡', label: 'Needs Review', color: '#f59e0b' },
  needs_attention: { icon: '🔴', label: 'Needs Attention', color: '#ef4444' },
};

async function fetchHealthCard(projectId) {
  const headers = { 'Content-Type': 'application/json' };
  if (typeof sessionId !== 'undefined' && sessionId) {
    headers['X-Session-ID'] = sessionId;
  }
  const resp = await fetch(`/api/v1/cobol/${projectId}/conversion-health-card`, { headers });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({}));
    throw new Error(err.detail || `HTTP ${resp.status}`);
  }
  const data = await resp.json();
  return data.health_card || data;
}

function renderConversionHealthCard(containerId, projectId) {
  const container = document.getElementById(containerId);
  if (!container) return;
  container.innerHTML = '<div style="padding:24px;text-align:center;color:#64748b;">Loading Conversion Health Card…</div>';

  fetchHealthCard(projectId)
    .then(card => { container.innerHTML = buildCardHTML(card); })
    .catch(err => {
      container.innerHTML =
        '<div style="padding:24px;text-align:center;color:#ef4444;">' +
        'Could not load Conversion Health Card: ' + escapeHTML(err.message) +
        '</div>';
    });
}

function buildCardHTML(card) {
  const overall = OVERALL_LABELS[card.overall_status] || OVERALL_LABELS.needs_attention;
  const summary = card.summary || {};

  let html = `
  <div class="chc-card">
    <div class="chc-header">
      <h2 class="chc-title">${escapeHTML(card.title || 'Conversion Health Card')}</h2>
      <span class="chc-badge" style="background:${overall.color}">
        ${overall.icon} ${overall.label}
      </span>
    </div>

    <div class="chc-summary-grid">
      ${summaryTile('Programs', summary.programs_converted || 0, 'info')}
      ${summaryTile('Compile', summary.compile_success ? 'PASS' : 'FAIL', summary.compile_success ? 'pass' : 'fail')}
      ${summaryTile('IR Coverage', (summary.semantic_coverage_pct || 0) + '%', summary.semantic_coverage_pct >= 80 ? 'pass' : 'warning')}
      ${summaryTile('Tests', summary.tests_passed === true ? 'PASS' : summary.tests_passed === false ? 'FAIL' : 'SKIP', summary.tests_passed ? 'pass' : summary.tests_passed === false ? 'fail' : 'skip')}
      ${summaryTile('LLM Calls', summary.total_llm_calls || 0, 'info')}
      ${summaryTile('Stubs', summary.total_stubs || 0, summary.total_stubs === 0 ? 'pass' : 'warning')}
    </div>

    <div class="chc-gates">
      <h3 class="chc-section-title">Gate-by-Gate Status</h3>
      ${(card.gates || []).map(gateRow).join('')}
    </div>
  </div>`;

  return html;
}

function summaryTile(label, value, type) {
  const color = STATUS_COLORS[type] || '#64748b';
  return `
  <div class="chc-tile">
    <div class="chc-tile-value" style="color:${color}">${escapeHTML(String(value))}</div>
    <div class="chc-tile-label">${escapeHTML(label)}</div>
  </div>`;
}

function gateRow(gate) {
  const icon = STATUS_ICONS[gate.status] || '❓';
  const color = STATUS_COLORS[gate.status] || '#64748b';
  const hasDetails = (gate.items && gate.items.length) || (gate.programs && gate.programs.length);

  let detailsHTML = '';
  if (gate.items && gate.items.length) {
    detailsHTML += '<ul class="chc-detail-list">' +
      gate.items.slice(0, 8).map(i => `<li>${escapeHTML(typeof i === 'string' ? i : JSON.stringify(i))}</li>`).join('') +
      '</ul>';
  }
  if (gate.programs && gate.programs.length) {
    detailsHTML += '<div class="chc-program-list">';
    gate.programs.slice(0, 10).forEach(p => {
      const name = p.program || p.program_name || '?';

      // Build info line based on what data is available
      let info = '';
      if (p.stubs) {
        info = p.stubs + ' stub(s): ' + (p.stubbed_methods || []).join(', ');
      } else if (p.status) {
        info = p.status + ' — ' + (p.errors || 0) + ' error(s), ' + (p.healing_attempts || 0) + ' healing attempt(s)';
      } else if (p.coverage_pct !== undefined) {
        info = 'coverage ' + p.coverage_pct + '% (' + (p.matched || 0) + '/' + (p.total || 0) + ' matched)';
      }

      detailsHTML += '<div class="chc-program-row">' +
        '<span class="chc-program-name">' + escapeHTML(name) + '</span>' +
        '<span class="chc-program-info">' + escapeHTML(info) + '</span>' +
        '</div>';

      // Error messages (Gate D)
      if (p.error_messages && p.error_messages.length) {
        detailsHTML += '<div class="chc-error-list">';
        p.error_messages.forEach(msg => {
          detailsHTML += '<div class="chc-error-msg">⛔ ' + escapeHTML(msg) + '</div>';
        });
        detailsHTML += '</div>';
      }

      // B.8 fix details (Gate B)
      if (p.b8_fixes && p.b8_fixes.length) {
        detailsHTML += '<div class="chc-fix-list">';
        p.b8_fixes.forEach(fix => {
          detailsHTML += '<div class="chc-fix-msg">🔧 ' + escapeHTML(fix) + '</div>';
        });
        detailsHTML += '</div>';
      }

      // Missing operations (Semantic)
      if (p.missing && p.missing.length) {
        detailsHTML += '<div class="chc-missing-list">';
        p.missing.forEach(op => {
          detailsHTML += '<div class="chc-missing-msg">📋 Missing: ' + escapeHTML(op) + '</div>';
        });
        detailsHTML += '</div>';
      }

      // Paragraph-level detail (Semantic)
      if (p.paragraphs && p.paragraphs.length) {
        detailsHTML += '<div class="chc-paragraph-list">';
        p.paragraphs.forEach(para => {
          detailsHTML += '<div class="chc-para-row">' +
            '<span class="chc-para-name">¶ ' + escapeHTML(para.paragraph || '?') + '</span>' +
            '<span class="chc-para-cov">' + (para.coverage_pct || 0) + '%</span>' +
            '</div>';
          if (para.missing && para.missing.length) {
            para.missing.forEach(m => {
              detailsHTML += '<div class="chc-para-missing">  → ' + escapeHTML(m) + '</div>';
            });
          }
        });
        detailsHTML += '</div>';
      }

      // Unmatched data flow fields
      if (p.unmatched_fields && p.unmatched_fields.length) {
        detailsHTML += '<div class="chc-dataflow-list">';
        p.unmatched_fields.forEach(f => {
          detailsHTML += '<div class="chc-dataflow-msg">🔀 Data path missing: ' + escapeHTML(f) + '</div>';
        });
        detailsHTML += '</div>';
      }
    });
    detailsHTML += '</div>';
  }

  // Data flow summary (Semantic gate)
  if (gate.data_flow && gate.data_flow.length) {
    detailsHTML += '<div class="chc-dataflow-summary"><strong>Data Flow Gaps:</strong></div>';
    detailsHTML += '<div class="chc-program-list">';
    gate.data_flow.forEach(df => {
      detailsHTML += '<div class="chc-program-row">' +
        '<span class="chc-program-name">' + escapeHTML(df.program || '?') + '</span>' +
        '<span class="chc-program-info">' + (df.matched || 0) + '/' + (df.complete_paths || 0) +
        ' paths (' + (df.coverage_pct || 0) + '%)</span></div>';
    });
    detailsHTML += '</div>';
  }

  return `
  <div class="chc-gate-row">
    <div class="chc-gate-header" ${hasDetails ? 'onclick="this.parentElement.classList.toggle(\'chc-open\')"' : ''}>
      <span class="chc-gate-icon">${icon}</span>
      <span class="chc-gate-name">${escapeHTML(gate.gate)}</span>
      <span class="chc-gate-detail">${escapeHTML(gate.detail || '')}</span>
      ${hasDetails ? '<span class="chc-gate-chevron">▸</span>' : ''}
    </div>
    ${detailsHTML ? `<div class="chc-gate-body">${detailsHTML}</div>` : ''}
  </div>`;
}

function escapeHTML(str) {
  const div = document.createElement('div');
  div.textContent = str;
  return div.innerHTML;
}
