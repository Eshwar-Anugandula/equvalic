"""
Cobol Analysis Report Service
Generates HTML reports from COBOL script analysis results.
"""
from __future__ import annotations

from pathlib import Path
from datetime import datetime
from typing import Dict, Any


class CobolAnalysisReportService:
    """Create interactive HTML report for COBOL script analysis."""

    def __init__(self):
        pass

    def generate_html_report(
        self,
        script_analysis: Dict[str, Any],
        project_name: str,
        output_path: str,
    ) -> str:
        html = self._build_html(script_analysis, project_name)
        Path(output_path).write_text(html, encoding="utf-8")
        return output_path

    def _build_html(self, data: Dict[str, Any], project_name: str) -> str:
        divisions = data.get("program_structure", {})
        data_divisions = data.get("data_divisions", {})
        procedure_divisions = data.get("procedure_divisions", {})
        dependencies = data.get("dependencies", {})

        return f"""<!DOCTYPE html>
<html lang=\"en\">
<head>
<meta charset=\"UTF-8\" />
<meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\" />
<title>COBOL Script Analysis - {project_name}</title>
<style>
{self._css()}
</style>
</head>
<body>
<div class=\"container\">
  <header class=\"header\">
    <h1>COBOL Script Analysis</h1>
    <h2>{project_name}</h2>
    <div class=\"timestamp\">Generated {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</div>
  </header>

  <section class=\"cards\">
    {self._summary_cards(divisions, data_divisions, procedure_divisions, dependencies)}
  </section>

  <section class=\"sections\">
    {self._render_program_structure(divisions)}
    {self._render_data_sections(data_divisions)}
    {self._render_procedure_sections(procedure_divisions)}
    {self._render_dependencies(dependencies)}
  </section>
</div>
<script>
{self._js()}
</script>
</body>
</html>"""

    def _css(self) -> str:
        return """
body { font-family: 'Segoe UI', sans-serif; margin:0; background:#f3f4f6; }
.container { max-width: 1100px; margin:0 auto; padding:24px; }
.header { background:white; padding:32px; border-radius:16px; box-shadow:0 8px 20px rgba(15,23,42,0.08); text-align:center; margin-bottom:32px; }
.header h1 { margin-bottom:12px; color:#2563eb; }
.cards { display:grid; gap:20px; grid-template-columns: repeat(auto-fit,minmax(240px,1fr)); margin-bottom:32px; }
.card { background:white; padding:24px; border-radius:14px; box-shadow:0 4px 12px rgba(15,23,42,0.04); border-left:4px solid #2563eb; }
.card h3 { margin-bottom:8px; font-size:1.05rem; }
.sections { display:flex; flex-direction:column; gap:24px; }
.section { background:white; border-radius:14px; box-shadow:0 4px 12px rgba(15,23,42,0.04); overflow:hidden; }
.section-header { padding:20px; background:#2563eb; color:white; cursor:pointer; display:flex; justify-content:space-between; align-items:center; }
.section-header:hover { background:#1d4ed8; }
.section-content { display:none; padding:20px; }
.badge { display:inline-block; padding:4px 10px; border-radius:999px; font-size:0.75rem; background:#e0e7ff; color:#1e40af; margin-right:8px; }
ul { padding-left:20px; }
.tag { display:inline-block; margin:4px 8px 4px 0; padding:4px 10px; border-radius:999px; background:#f3f4f6; font-size:0.75rem; }
.timestamp { color:#6b7280; font-size:0.85rem; }
"""

    def _js(self) -> str:
        return """
for (const header of document.querySelectorAll('.section-header')) {
  header.addEventListener('click', () => {
    const content = header.nextElementSibling;
    const open = content.style.display === 'block';
    content.style.display = open ? 'none' : 'block';
    header.querySelector('.toggle').textContent = open ? '+' : '-';
  });
}
"""

    def _summary_cards(
        self,
        divisions: Dict[str, Any],
        data_divisions: Dict[str, Any],
        procedure_divisions: Dict[str, Any],
        dependencies: Dict[str, Any],
    ) -> str:
        program_count = len(divisions.keys())
        working_storage_items = sum(len(section.get('working_storage', [])) for section in data_divisions.values())
        file_defs = sum(len(section.get('file_section', [])) for section in data_divisions.values())
        procedure_sections = sum(len(sec.get('sections', [])) for sec in procedure_divisions.values())

        cards = [
            ("Programs", program_count, "Identified PROGRAM-ID entries"),
            ("Working Storage Variables", working_storage_items, "Total data items"),
            ("File Definitions", file_defs, "FILE SECTION entries"),
            ("Procedure Sections", procedure_sections, "Distinct PROCEDURE sections"),
        ]
        return "".join(
            f"<div class='card'><h3>{title}</h3><div class='badge'>{value}</div><p>{desc}</p></div>"
            for title, value, desc in cards
        )

    def _render_program_structure(self, divisions: Dict[str, Any]) -> str:
        if not divisions:
            return ""
        items = []
        for block_id, info in divisions.items():
            name = info.get('program_name', block_id)
            divs = ", ".join(info.get('divisions', []))
            items.append(f"<li><span class='badge'>Program</span><strong>{name}</strong> - divisions: {divs}</li>")
        return self._section("Program Structure", "High-level breakdown of COBOL divisions", "".join(items))

    def _render_data_sections(self, data_divisions: Dict[str, Any]) -> str:
        if not data_divisions:
            return ""
        cards = []
        for block_id, data_section in data_divisions.items():
            working = data_section.get('working_storage', [])
            files = data_section.get('file_section', [])
            linkage = data_section.get('linkage_section', [])
            content = ["<ul>"]
            if working:
                content.append("<li><strong>Working Storage</strong><ul>" + "".join(f"<li>{var.get('name')} ({var.get('type')})</li>" for var in working[:20]) + "</ul></li>")
            if files:
                content.append("<li><strong>File Section</strong><ul>" + "".join(f"<li>{file.get('name')}</li>" for file in files[:20]) + "</ul></li>")
            if linkage:
                content.append("<li><strong>Linkage Section</strong><ul>" + "".join(f"<li>{var.get('name')}</li>" for var in linkage[:20]) + "</ul></li>")
            content.append("</ul>")
            cards.append("".join(content))
        return self._section("Data Division", "Variables and file definitions", "".join(cards))

    def _render_procedure_sections(self, procedure_divisions: Dict[str, Any]) -> str:
        if not procedure_divisions:
            return ""
        items = []
        for block_id, proc in procedure_divisions.items():
            paragraphs = proc.get('paragraphs', [])
            sections = proc.get('sections', [])
            items.append(
                "<div class='card'>"
                f"<h4>Block {block_id}</h4>"
                f"<p><strong>Sections:</strong> {' | '.join(sections) or 'None'}</p>"
                f"<p><strong>Paragraphs:</strong> {' | '.join(paragraphs) or 'None'}</p>"
                "</div>"
            )
        return self._section("Procedure Division", "Control flow overview", "".join(items))

    def _render_dependencies(self, dependencies: Dict[str, Any]) -> str:
        if not dependencies:
            return ""
        program_calls = dependencies.get('program_calls', [])
        copy_deps = dependencies.get('copy_dependencies', [])
        file_deps = dependencies.get('file_dependencies', [])
        content = ["<div class='deps'>"]
        if program_calls:
            content.append("<h4>Program Calls</h4><ul>" + "".join(f"<li>{dep['from_block']} -> {dep['to_program']}</li>" for dep in program_calls) + "</ul>")
        if copy_deps:
            content.append("<h4>COPY Dependencies</h4><ul>" + "".join(f"<li>{dep['from_block']} -> {dep['copy_name']}</li>" for dep in copy_deps) + "</ul>")
        if file_deps:
            content.append("<h4>File Dependencies</h4><ul>" + "".join(f"<li>{dep}</li>" for dep in file_deps) + "</ul>")
        content.append("</div>")
        return self._section("Dependencies", "Cross-program and COPY relationships", "".join(content))

    def _section(self, title: str, subtitle: str, inner_html: str) -> str:
        if not inner_html:
            return ""
        return (
            "<div class='section'>"
            f"<div class='section-header'><div><h3>{title}</h3><div>{subtitle}</div></div><div class='toggle'>+</div></div>"
            f"<div class='section-content'>{inner_html}</div>"
            "</div>"
        )
