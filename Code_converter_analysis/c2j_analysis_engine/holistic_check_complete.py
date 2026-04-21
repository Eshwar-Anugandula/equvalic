"""
Holistic Check - Complete System Verification

Verifies all major components:
1. CICS Integration
2. JCL Support
3. Conversion Status Dashboard
4. Project DNA Dashboard
5. File Tree Status Indicators
"""
import sys
from pathlib import Path
import json

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent / "backend_engine_cbl_java"))

def print_section(title):
    """Print section header"""
    print("\n" + "=" * 80)
    print(f"  {title}")
    print("=" * 80)

def check_backend_services():
    """Check backend services exist and can be imported"""
    print_section("1. BACKEND SERVICES CHECK")
    
    services = {
        "ConversionStatusService": "services.conversion_status_service",
        "ProjectDnaService": "services.project_dna_service",
        "JCLMetadataExtractor": "services.jcl_metadata_extractor"
    }
    
    results = {}
    for service_name, module_path in services.items():
        try:
            module = __import__(module_path, fromlist=[service_name])
            service_class = getattr(module, service_name)
            results[service_name] = "✅ PASS"
            print(f"  ✅ {service_name}: Imported successfully")
        except Exception as e:
            results[service_name] = f"❌ FAIL: {e}"
            print(f"  ❌ {service_name}: {e}")
    
    return results

def check_frontend_files():
    """Check frontend files exist"""
    print_section("2. FRONTEND FILES CHECK")
    
    frontend_files = [
        "Frontend2/app.html",
        "Frontend2/app.js",
        "Frontend2/conversion-status.html",
        "Frontend2/conversion-status.js",
        "Frontend2/project-dna.html",
        "Frontend2/project-dna.js",
        "Frontend2/project-dna.css",
        "Frontend2/jcl-dashboard.js",
        "Frontend2/styles.css"
    ]
    
    results = {}
    for file_path in frontend_files:
        path = Path(file_path)
        if path.exists():
            size = path.stat().st_size
            results[file_path] = f"✅ PASS ({size:,} bytes)"
            print(f"  ✅ {file_path}: {size:,} bytes")
        else:
            results[file_path] = "❌ FAIL: Not found"
            print(f"  ❌ {file_path}: Not found")
    
    return results

def check_project_data():
    """Check for existing project data"""
    print_section("3. PROJECT DATA CHECK")
    
    output_dir = Path("backend_engine_cbl_java/output")
    if not output_dir.exists():
        print("  ❌ No output directory found")
        return {"projects": 0}
    
    projects = [d for d in output_dir.iterdir() if d.is_dir()]
    print(f"  📊 Found {len(projects)} projects")
    
    results = {"projects": len(projects), "details": []}
    
    for project_dir in projects[:3]:  # Check first 3 projects
        project_name = project_dir.name
        print(f"\n  Project: {project_name}")
        
        # Check for key files
        checks = {
            "classification_report": project_dir / "analysis" / "classification_report.json",
            "dependency_graph": project_dir / "analysis" / "project_dependency_graph.json",
            "conversion_status": project_dir / "analysis" / "conversion_status.json",
            "project_dna": project_dir / "analysis" / "project_dna.json"
        }
        
        project_result = {"name": project_name, "files": {}}
        for check_name, file_path in checks.items():
            exists = file_path.exists()
            project_result["files"][check_name] = exists
            status = "✅" if exists else "❌"
            print(f"    {status} {check_name}: {exists}")
        
        results["details"].append(project_result)
    
    return results

def check_cics_integration():
    """Check CICS integration in a real project"""
    print_section("4. CICS INTEGRATION CHECK")
    
    output_dir = Path("backend_engine_cbl_java/output")
    if not output_dir.exists():
        print("  ❌ No output directory")
        return {"status": "FAIL", "reason": "No output directory"}
    
    # Find project with classification report
    for project_dir in output_dir.iterdir():
        if not project_dir.is_dir():
            continue
        
        classification_file = project_dir / "analysis" / "classification_report.json"
        if not classification_file.exists():
            continue
        
        print(f"  Checking project: {project_dir.name}")
        
        # Load classification report
        with open(classification_file) as f:
            classification = json.load(f)
        
        # Check for CICS programs
        programs_by_env = classification.get('programs_by_environment', {})
        cics_programs = []
        
        # Look for CICS in various places
        for env, progs in programs_by_env.items():
            if 'CICS' in env.upper() or 'ONLINE' in env.upper():
                cics_programs.extend(progs)
        
        print(f"  📊 Total programs: {classification.get('total_programs', 0)}")
        print(f"  🌐 CICS programs found: {len(cics_programs)}")
        
        if cics_programs:
            print(f"  ✅ CICS programs detected: {', '.join(cics_programs[:5])}")
            
            # Check IR files for CICS metadata
            analysis_dir = project_dir / "analysis" / "analysis"
            if analysis_dir.exists():
                cics_with_metadata = 0
                for prog_name in cics_programs[:3]:
                    ir_file = analysis_dir / f"batch_{prog_name}" / "ir" / "IR.json"
                    if ir_file.exists():
                        with open(ir_file) as f:
                            ir_data = json.load(f)
                        
                        has_cics = ir_data.get('uses_cics', False)
                        has_metadata = 'cics_metadata' in ir_data
                        
                        if has_cics or has_metadata:
                            cics_with_metadata += 1
                            print(f"    ✅ {prog_name}: CICS metadata present")
                        else:
                            print(f"    ⚠️  {prog_name}: No CICS metadata in IR")
                
                return {
                    "status": "PASS" if cics_with_metadata > 0 else "PARTIAL",
                    "cics_programs": len(cics_programs),
                    "with_metadata": cics_with_metadata
                }
        else:
            print("  ⚠️  No CICS programs found in this project")
        
        break
    
    return {"status": "NO_DATA", "reason": "No CICS programs in available projects"}

def check_jcl_support():
    """Check JCL support in a real project"""
    print_section("5. JCL SUPPORT CHECK")
    
    output_dir = Path("backend_engine_cbl_java/output")
    if not output_dir.exists():
        print("  ❌ No output directory")
        return {"status": "FAIL", "reason": "No output directory"}
    
    # Find project with JCL files
    for project_dir in output_dir.iterdir():
        if not project_dir.is_dir():
            continue
        
        classification_file = project_dir / "analysis" / "classification_report.json"
        if not classification_file.exists():
            continue
        
        print(f"  Checking project: {project_dir.name}")
        
        # Load classification report
        with open(classification_file) as f:
            classification = json.load(f)
        
        jcl_count = classification.get('total_jcl_files', 0)
        print(f"  📊 JCL files: {jcl_count}")
        
        if jcl_count > 0:
            # Check for JCL metadata files
            analysis_dir = project_dir / "analysis" / "analysis"
            if analysis_dir.exists():
                jcl_dirs = list(analysis_dir.glob("batch_*"))
                jcl_with_metadata = 0
                
                for jcl_dir in jcl_dirs[:5]:
                    metadata_file = jcl_dir / "jcl_metadata.json"
                    if metadata_file.exists():
                        jcl_with_metadata += 1
                        with open(metadata_file) as f:
                            metadata = json.load(f)
                        
                        jcl_name = metadata.get('jcl_name', 'Unknown')
                        programs = metadata.get('programs_called', [])
                        print(f"    ✅ {jcl_name}: {len(programs)} programs orchestrated")
                
                print(f"  ✅ JCL files with metadata: {jcl_with_metadata}/{jcl_count}")
                
                return {
                    "status": "PASS",
                    "jcl_files": jcl_count,
                    "with_metadata": jcl_with_metadata
                }
        else:
            print("  ⚠️  No JCL files in this project")
        
        break
    
    return {"status": "NO_DATA", "reason": "No JCL files in available projects"}

def check_conversion_status_service():
    """Check conversion status service"""
    print_section("6. CONVERSION STATUS SERVICE CHECK")
    
    try:
        from services.conversion_status_service import ConversionStatusService
        
        output_dir = Path("backend_engine_cbl_java/output")
        projects = [d for d in output_dir.iterdir() if d.is_dir()]
        
        if not projects:
            print("  ❌ No projects to test")
            return {"status": "NO_DATA"}
        
        project_dir = projects[0]
        project_id = project_dir.name.split('_')[-1] if '_' in project_dir.name else project_dir.name
        
        print(f"  Testing with project: {project_dir.name}")
        
        service = ConversionStatusService()
        status = service.get_conversion_status(project_id, project_dir, save_to_disk=False)
        
        if status.get('success'):
            print(f"  ✅ Service working")
            print(f"    Input: {status['input_counts']['total']} files")
            print(f"    Output: {status['output_counts']['total']} artifacts")
            print(f"    Successful: {status['output_counts']['successful']}")
            print(f"    Partial: {status['output_counts']['partial']}")
            print(f"    Failed: {status['output_counts']['failed']}")
            
            # Check breakdown
            breakdown = status['output_counts'].get('breakdown', {})
            if breakdown:
                print(f"    Breakdown:")
                for file_type, counts in breakdown.items():
                    print(f"      {file_type}: {counts}")
            
            return {"status": "PASS", "data": status}
        else:
            print(f"  ❌ Service failed: {status.get('error')}")
            return {"status": "FAIL", "error": status.get('error')}
            
    except Exception as e:
        print(f"  ❌ Error: {e}")
        return {"status": "FAIL", "error": str(e)}

def check_project_dna_service():
    """Check Project DNA service"""
    print_section("7. PROJECT DNA SERVICE CHECK")
    
    try:
        from services.project_dna_service import ProjectDnaService
        
        output_dir = Path("backend_engine_cbl_java/output")
        projects = [d for d in output_dir.iterdir() if d.is_dir()]
        
        if not projects:
            print("  ❌ No projects to test")
            return {"status": "NO_DATA"}
        
        # Find project with classification report
        project_dir = None
        for d in projects:
            if (d / "analysis" / "classification_report.json").exists():
                project_dir = d
                break
        
        if not project_dir:
            print("  ❌ No projects with classification report")
            return {"status": "NO_DATA"}
        
        project_id = project_dir.name.split('_')[-1] if '_' in project_dir.name else project_dir.name
        
        print(f"  Testing with project: {project_dir.name}")
        
        service = ProjectDnaService()
        dna_data = service.generate_project_dna(project_id, project_dir)
        
        if dna_data.get('success'):
            print(f"  ✅ Service working")
            
            hero = dna_data['hero_metrics']
            print(f"    Programs: {hero['total_programs']}")
            print(f"    LOC: {hero['total_loc']:,}")
            print(f"    Complexity: {hero['complexity_score']}")
            print(f"    Effort: {hero['migration_effort_months']} months")
            
            financial = dna_data['business_impact']['financial']
            print(f"    Annual Savings: ${financial['annual_savings']:,}")
            print(f"    ROI: {financial['roi_percentage']}%")
            
            return {"status": "PASS", "data": dna_data}
        else:
            print(f"  ❌ Service failed: {dna_data.get('error')}")
            return {"status": "FAIL", "error": dna_data.get('error')}
            
    except Exception as e:
        print(f"  ❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return {"status": "FAIL", "error": str(e)}

def generate_summary(results):
    """Generate summary report"""
    print_section("HOLISTIC CHECK SUMMARY")
    
    total_checks = 0
    passed_checks = 0
    
    for category, result in results.items():
        print(f"\n{category}:")
        if isinstance(result, dict):
            if result.get('status') == 'PASS':
                print(f"  ✅ PASS")
                passed_checks += 1
            elif result.get('status') == 'PARTIAL':
                print(f"  ⚠️  PARTIAL")
                passed_checks += 0.5
            elif result.get('status') == 'NO_DATA':
                print(f"  ℹ️  NO DATA (not tested)")
            else:
                print(f"  ❌ FAIL")
            total_checks += 1
        elif isinstance(result, list):
            pass_count = sum(1 for r in result if '✅' in str(r))
            print(f"  {pass_count}/{len(result)} passed")
            passed_checks += pass_count / len(result) if result else 0
            total_checks += 1
    
    print(f"\n{'=' * 80}")
    print(f"OVERALL SCORE: {passed_checks}/{total_checks} ({(passed_checks/total_checks*100):.1f}%)")
    print(f"{'=' * 80}")
    
    if passed_checks == total_checks:
        print("\n🎉 ALL CHECKS PASSED! System is fully operational.")
    elif passed_checks >= total_checks * 0.8:
        print("\n✅ Most checks passed. System is operational with minor issues.")
    elif passed_checks >= total_checks * 0.5:
        print("\n⚠️  Some checks failed. System is partially operational.")
    else:
        print("\n❌ Many checks failed. System needs attention.")

def main():
    """Run holistic check"""
    print("\n" + "=" * 80)
    print("  HOLISTIC SYSTEM CHECK")
    print("  Verifying: CICS, JCL, Conversion Status, Project DNA, Frontend")
    print("=" * 80)
    
    results = {}
    
    # Run all checks
    results['Backend Services'] = check_backend_services()
    results['Frontend Files'] = check_frontend_files()
    results['Project Data'] = check_project_data()
    results['CICS Integration'] = check_cics_integration()
    results['JCL Support'] = check_jcl_support()
    results['Conversion Status'] = check_conversion_status_service()
    results['Project DNA'] = check_project_dna_service()
    
    # Generate summary
    generate_summary(results)
    
    # Save results
    output_file = Path("holistic_check_results.json")
    with open(output_file, 'w') as f:
        # Convert results to JSON-serializable format
        json_results = {}
        for key, value in results.items():
            if isinstance(value, dict):
                json_results[key] = {k: str(v) for k, v in value.items()}
            else:
                json_results[key] = str(value)
        json.dump(json_results, f, indent=2)
    
    print(f"\n📄 Detailed results saved to: {output_file}")

if __name__ == "__main__":
    main()
