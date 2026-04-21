"""
Test Project DNA Service

Tests the Project DNA dashboard generation with sample data.
"""
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent / "backend_engine_cbl_java"))

from services.project_dna_service import ProjectDnaService
import json


def test_project_dna():
    """Test Project DNA generation with a real project"""
    
    # Find a project directory
    output_dir = Path("backend_engine_cbl_java/output")
    if not output_dir.exists():
        print("❌ No output directory found")
        return
    
    # Find first project with classification report
    project_dirs = [d for d in output_dir.iterdir() if d.is_dir()]
    if not project_dirs:
        print("❌ No projects found in output directory")
        return
    
    # Find project with classification report
    project_dir = None
    for d in project_dirs:
        if (d / "analysis" / "classification_report.json").exists():
            project_dir = d
            break
    
    if not project_dir:
        print("❌ No projects with classification report found")
        return
    project_id = project_dir.name.split('_')[-1] if '_' in project_dir.name else project_dir.name
    
    print(f"Testing Project DNA for: {project_dir.name}")
    print(f"Project ID: {project_id}")
    print(f"Project Dir: {project_dir}")
    print()
    
    # Generate DNA
    service = ProjectDnaService()
    dna_data = service.generate_project_dna(project_id, project_dir)
    
    if not dna_data.get('success'):
        print(f"❌ Failed to generate DNA: {dna_data.get('error')}")
        return
    
    print("✅ Project DNA generated successfully!")
    print()
    
    # Display hero metrics
    print("=" * 60)
    print("HERO METRICS")
    print("=" * 60)
    hero = dna_data['hero_metrics']
    print(f"📊 Total Programs: {hero['total_programs']}")
    print(f"   Batch: {hero['program_breakdown']['batch']}")
    print(f"   CICS: {hero['program_breakdown']['cics']}")
    print(f"   Mixed: {hero['program_breakdown']['mixed']}")
    print()
    print(f"📝 Total LOC: {hero['total_loc']:,}")
    print(f"   Active: {hero['active_loc_pct']}%")
    print(f"   Dead: {hero['dead_code_pct']}%")
    print()
    print(f"🎯 Complexity Score: {hero['complexity_score']}")
    print(f"   Low: {hero['complexity_distribution']['low']}")
    print(f"   Medium: {hero['complexity_distribution']['medium']}")
    print(f"   High: {hero['complexity_distribution']['high']}")
    print()
    print(f"⏱️  Migration Effort: {hero['migration_effort_months']} months")
    print()
    
    # Display financial impact
    print("=" * 60)
    print("FINANCIAL IMPACT")
    print("=" * 60)
    financial = dna_data['business_impact']['financial']
    print(f"💰 Annual Savings: ${financial['annual_savings']:,}")
    print(f"   Mainframe Cost: ${financial['mainframe_annual_cost']:,}/year")
    print(f"   Cloud Cost: ${financial['cloud_annual_cost']:,}/year")
    print()
    print(f"💵 Migration Investment: ${financial['migration_cost']:,}")
    print(f"   Effort: {financial['migration_effort_months']} months")
    print(f"   Rate: ${financial['cost_per_month']:,}/month")
    print()
    print(f"📈 ROI: {financial['roi_percentage']}%")
    print(f"   Payback Period: {financial['payback_years']} years")
    print(f"   5-Year NPV: ${financial['npv_5year']:,}")
    print()
    
    # Display modernization readiness
    print("=" * 60)
    print("MODERNIZATION READINESS")
    print("=" * 60)
    readiness = dna_data['business_impact']['modernization_readiness']
    print(f"🎯 Quality Score: {readiness['quality_score']}")
    print(f"⚠️  Risk Level: {readiness['risk_level']}")
    print(f"✅ Readiness: {readiness['readiness_status']}")
    print()
    
    # Display risk mitigation
    print("=" * 60)
    print("RISK MITIGATION")
    print("=" * 60)
    risk = dna_data['business_impact']['risk_mitigation']
    print(f"⚠️  Dead Code: {risk['dead_code_pct']}% ({len(risk['dead_programs'])} programs)")
    print(f"🔗 Missing Dependencies: {risk['missing_dependencies']}")
    print(f"🎯 High Complexity: {risk['high_complexity_count']} programs")
    print(f"🌐 CICS Programs: {risk['cics_programs']}")
    print()
    
    # Display roadmap
    print("=" * 60)
    print("MIGRATION ROADMAP")
    print("=" * 60)
    roadmap = dna_data['business_impact']['roadmap']
    for phase_key in ['phase1', 'phase2', 'phase3']:
        phase = roadmap[phase_key]
        print(f"\n{phase_key.upper()}: {phase['name']}")
        print(f"  Duration: {phase['duration_months']} months")
        print(f"  Programs: {phase['programs']}")
        print(f"  Effort: {phase['effort_pct']}%")
        print(f"  Risk: {phase['risk']}")
    print()
    
    # Save to file for inspection
    output_file = Path("project_dna_test_output.json")
    with open(output_file, 'w') as f:
        json.dump(dna_data, f, indent=2)
    
    print(f"✅ Full DNA data saved to: {output_file}")
    print()
    print("=" * 60)
    print("TEST COMPLETE")
    print("=" * 60)
    print()
    print("Next steps:")
    print("1. Start the backend server: cd backend_engine_cbl_java && python main.py")
    print("2. Open browser: http://localhost:8000/project-dna.html?project=" + project_id)
    print("3. View the Project DNA dashboard")


if __name__ == "__main__":
    test_project_dna()
