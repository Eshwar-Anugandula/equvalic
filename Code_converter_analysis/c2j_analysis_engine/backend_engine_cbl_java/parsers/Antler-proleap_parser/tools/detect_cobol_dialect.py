#!/usr/bin/env python3
"""
COBOL Dialect Detector
Analyzes COBOL files to identify version and vendor dialect
"""
import re
from pathlib import Path
from typing import Dict, List, Set
from collections import defaultdict

class CobolDialectDetector:
    def __init__(self):
        # Feature patterns for different versions/dialects
        self.patterns = {
            # COBOL-85 features
            'COBOL-85': [
                (r'\bEND-IF\b', 'END-IF scope terminator'),
                (r'\bEND-PERFORM\b', 'END-PERFORM scope terminator'),
                (r'\bEVALUATE\b', 'EVALUATE statement'),
                (r'\bCONTINUE\b', 'CONTINUE statement'),
                (r'\bGLOBAL\b', 'GLOBAL clause'),
                (r'\bEXTERNAL\b', 'EXTERNAL clause'),
            ],
            
            # COBOL-2002 features
            'COBOL-2002': [
                (r'\bCLASS-ID\b', 'Object-oriented class'),
                (r'\bMETHOD-ID\b', 'Object-oriented method'),
                (r'\bINVOKE\b', 'Object invocation'),
                (r'\bTRY\b', 'Exception handling'),
                (r'\bCATCH\b', 'Exception handling'),
                (r'\bFUNCTION\s+TRIM\b', 'Intrinsic function'),
                (r'\bFUNCTION\s+UPPER-CASE\b', 'Intrinsic function'),
            ],
            
            # COBOL-2014 features
            'COBOL-2014': [
                (r'\bJSON\s+GENERATE\b', 'JSON support'),
                (r'\bJSON\s+PARSE\b', 'JSON support'),
                (r'\bDYNAMIC\s+LENGTH\b', 'Dynamic tables'),
            ],
            
            # IBM Mainframe extensions
            'IBM-MAINFRAME': [
                (r'EXEC\s+SQL', 'Embedded SQL'),
                (r'EXEC\s+CICS', 'CICS transaction processing'),
                (r'EXEC\s+SQLIMS', 'IMS database'),
                (r'\bVSAM\b', 'VSAM file system'),
                (r'\bRETURN-CODE\b', 'IBM special register'),
                (r'\bSORT-RETURN\b', 'IBM special register'),
            ],
            
            # Micro Focus extensions
            'MICRO-FOCUS': [
                (r'\$SET\b', 'Compiler directive'),
                (r'\bACCEPT\s+.*\s+FROM\s+CONSOLE\b', 'Screen handling'),
                (r'\bDISPLAY\s+.*\s+UPON\s+CONSOLE\b', 'Screen handling'),
                (r'\bCALL\s+"JAVA"\b', 'Java interop'),
                (r'\bCALL\s+"C\$', 'C library calls'),
                (r'SOURCEFORMAT', 'Compiler directive'),
            ],
            
            # GnuCOBOL extensions
            'GNUCOBOL': [
                (r'\bACCEPT\s+.*\s+FROM\s+ENVIRONMENT\b', 'Environment variables'),
                (r'\bCALL\s+"system"\b', 'System calls'),
                (r'\bFUNCTION\s+CONCATENATE\b', 'Extended functions'),
            ],
        }
    
    def detect_file(self, file_path: str) -> Dict:
        """Detect dialect of a single COBOL file"""
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
        
        return self.detect_code(content, file_path)
    
    def detect_code(self, cobol_code: str, source_name: str = "unknown") -> Dict:
        """Detect dialect from COBOL code"""
        results = {
            'file': source_name,
            'base_version': 'COBOL-74',  # Default
            'dialects': [],
            'features': defaultdict(list),
            'confidence': {}
        }
        
        # Check for each dialect's features
        for dialect, patterns in self.patterns.items():
            matches = []
            for pattern, description in patterns:
                if re.search(pattern, cobol_code, re.IGNORECASE):
                    matches.append(description)
            
            if matches:
                results['dialects'].append(dialect)
                results['features'][dialect] = matches
                results['confidence'][dialect] = len(matches)
        
        # Determine base version
        if 'COBOL-2014' in results['dialects']:
            results['base_version'] = 'COBOL-2014'
        elif 'COBOL-2002' in results['dialects']:
            results['base_version'] = 'COBOL-2002'
        elif 'COBOL-85' in results['dialects']:
            results['base_version'] = 'COBOL-85'
        
        # Determine primary dialect
        if results['confidence']:
            primary = max(results['confidence'].items(), key=lambda x: x[1])
            results['primary_dialect'] = primary[0]
            results['primary_confidence'] = primary[1]
        else:
            results['primary_dialect'] = 'COBOL-74'
            results['primary_confidence'] = 0
        
        return results
    
    def detect_directory(self, directory: str, pattern: str = "*.cbl") -> Dict:
        """Detect dialects in all COBOL files in a directory"""
        dir_path = Path(directory)
        
        # Find all COBOL files
        cobol_files = list(dir_path.glob(f"**/{pattern}"))
        cobol_files.extend(dir_path.glob("**/*.cob"))
        cobol_files.extend(dir_path.glob("**/*.CBL"))
        
        results = {
            'total_files': len(cobol_files),
            'files': [],
            'summary': defaultdict(int),
            'dialect_distribution': defaultdict(int),
            'feature_usage': defaultdict(int)
        }
        
        for cobol_file in cobol_files:
            file_result = self.detect_file(str(cobol_file))
            results['files'].append(file_result)
            
            # Update summary
            results['summary'][file_result['base_version']] += 1
            results['dialect_distribution'][file_result['primary_dialect']] += 1
            
            # Update feature usage
            for dialect, features in file_result['features'].items():
                for feature in features:
                    results['feature_usage'][f"{dialect}: {feature}"] += 1
        
        return results
    
    def print_file_report(self, result: Dict):
        """Print detection report for a single file"""
        print(f"\n{'='*70}")
        print(f"File: {Path(result['file']).name}")
        print(f"{'='*70}")
        print(f"Base Version: {result['base_version']}")
        print(f"Primary Dialect: {result['primary_dialect']} (confidence: {result['primary_confidence']})")
        
        if result['dialects']:
            print(f"\nDetected Dialects:")
            for dialect in result['dialects']:
                features = result['features'][dialect]
                print(f"  {dialect}:")
                for feature in features:
                    print(f"    - {feature}")
        else:
            print("\nNo specific dialect features detected (pure COBOL-74)")
    
    def print_directory_report(self, results: Dict):
        """Print detection report for a directory"""
        print(f"\n{'='*70}")
        print(f"COBOL DIALECT ANALYSIS REPORT")
        print(f"{'='*70}")
        print(f"\nTotal Files Analyzed: {results['total_files']}")
        
        # Base version distribution
        print(f"\n{'='*70}")
        print("BASE VERSION DISTRIBUTION")
        print(f"{'='*70}")
        for version, count in sorted(results['summary'].items(), key=lambda x: x[1], reverse=True):
            percentage = (count / results['total_files']) * 100
            bar = '█' * int(percentage / 2)
            print(f"{version:15} {count:3} files ({percentage:5.1f}%) {bar}")
        
        # Dialect distribution
        print(f"\n{'='*70}")
        print("DIALECT DISTRIBUTION")
        print(f"{'='*70}")
        for dialect, count in sorted(results['dialect_distribution'].items(), key=lambda x: x[1], reverse=True):
            percentage = (count / results['total_files']) * 100
            bar = '█' * int(percentage / 2)
            print(f"{dialect:15} {count:3} files ({percentage:5.1f}%) {bar}")
        
        # Top features
        print(f"\n{'='*70}")
        print("TOP 10 FEATURES USED")
        print(f"{'='*70}")
        top_features = sorted(results['feature_usage'].items(), key=lambda x: x[1], reverse=True)[:10]
        for feature, count in top_features:
            print(f"{count:3}x {feature}")
        
        # Recommendations
        print(f"\n{'='*70}")
        print("RECOMMENDATIONS")
        print(f"{'='*70}")
        
        # Determine primary target
        primary_version = max(results['summary'].items(), key=lambda x: x[1])[0]
        primary_dialect = max(results['dialect_distribution'].items(), key=lambda x: x[1])[0]
        
        print(f"\n1. Target Base Version: {primary_version}")
        print(f"   Reason: {results['summary'][primary_version]} files ({results['summary'][primary_version]/results['total_files']*100:.1f}%)")
        
        print(f"\n2. Primary Dialect: {primary_dialect}")
        print(f"   Reason: {results['dialect_distribution'][primary_dialect]} files ({results['dialect_distribution'][primary_dialect]/results['total_files']*100:.1f}%)")
        
        # Check for IBM features
        ibm_count = results['dialect_distribution'].get('IBM-MAINFRAME', 0)
        if ibm_count > 0:
            print(f"\n3. ⚠️  IBM Mainframe Extensions Detected")
            print(f"   {ibm_count} files use IBM-specific features")
            print(f"   Action: Handle EXEC SQL and EXEC CICS statements")
        
        # Check for Micro Focus features
        mf_count = results['dialect_distribution'].get('MICRO-FOCUS', 0)
        if mf_count > 0:
            print(f"\n4. ⚠️  Micro Focus Extensions Detected")
            print(f"   {mf_count} files use Micro Focus-specific features")
            print(f"   Action: Handle compiler directives and screen handling")
        
        print(f"\n{'='*70}")


def main():
    import sys
    
    if len(sys.argv) < 2:
        print("COBOL Dialect Detector")
        print("="*70)
        print("\nUsage:")
        print("  python detect_cobol_dialect.py <file_or_directory>")
        print("\nExamples:")
        print("  python detect_cobol_dialect.py samples/division-service.cbl")
        print("  python detect_cobol_dialect.py samples/")
        print("  python detect_cobol_dialect.py cobol-enterprise-math/")
        sys.exit(1)
    
    target = sys.argv[1]
    detector = CobolDialectDetector()
    
    if Path(target).is_file():
        # Analyze single file
        result = detector.detect_file(target)
        detector.print_file_report(result)
    elif Path(target).is_dir():
        # Analyze directory
        results = detector.detect_directory(target)
        detector.print_directory_report(results)
    else:
        print(f"Error: {target} is not a valid file or directory")
        sys.exit(1)


if __name__ == "__main__":
    main()
