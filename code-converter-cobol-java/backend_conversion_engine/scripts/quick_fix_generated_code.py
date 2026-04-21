#!/usr/bin/env python3
"""
Quick Fix Script for Already-Generated Code
Applies the fixes from manager feedback to existing generated output

Usage:
    python scripts/quick_fix_generated_code.py <output_directory>

Example:
    python scripts/quick_fix_generated_code.py output/code_wiki_artifacts_61204549-e18a-4e12-bdb4-ade132f9ff39_converted
"""

import sys
import re
from pathlib import Path
from typing import List, Tuple


class QuickFixer:
    """Applies quick fixes to generated Java code"""
    
    def __init__(self, output_dir: str):
        self.output_dir = Path(output_dir)
        if not self.output_dir.exists():
            raise ValueError(f"Output directory not found: {output_dir}")
        
        self.fixes_applied = []
    
    def apply_all_fixes(self):
        """Apply all quick fixes"""
        print("🔧 Starting quick fixes...")
        print(f"📁 Output directory: {self.output_dir}")
        print()
        
        # Fix #1: Add missing saleDate field to DailySales entity
        self.fix_daily_sales_entity()
        
        # Fix #2: Wire up method calls in service
        self.fix_service_method_calls()
        
        # Fix #3: Implement cursor iteration
        self.fix_cursor_iteration()
        
        # Fix #4: Add entry point (CommandLineRunner)
        self.fix_entry_point()
        
        # Fix #5: Fix error handling variable
        self.fix_error_handling()
        
        # Fix #6: Remove unused imports
        self.fix_unused_imports()
        
        print()
        print("="*70)
        print(f"✅ Applied {len(self.fixes_applied)} fixes")
        for fix in self.fixes_applied:
            print(f"  ✓ {fix}")
        print("="*70)
    
    def fix_daily_sales_entity(self):
        """Fix #1: Add missing saleDate field to DailySales entity"""
        print("🔧 Fix #1: Adding saleDate field to DailySales entity...")
        
        # Find DailySales.java
        daily_sales_files = list(self.output_dir.rglob("**/DailySales.java"))
        
        if not daily_sales_files:
            print("  ⚠️  DailySales.java not found, skipping")
            return
        
        for file_path in daily_sales_files:
            content = file_path.read_text()
            
            # Check if saleDate already exists
            if 'saleDate' in content:
                print(f"  ℹ️  saleDate already exists in {file_path.name}")
                continue
            
            # Find the last field before the closing brace
            # Insert saleDate field after saleAmount
            pattern = r'(private\s+java\.math\.BigDecimal\s+saleAmount;)'
            replacement = r'\1\n\n    @Column(name = "SALE_DATE")\n    private java.time.LocalDate saleDate;'
            
            new_content = re.sub(pattern, replacement, content)
            
            if new_content != content:
                file_path.write_text(new_content)
                print(f"  ✅ Added saleDate field to {file_path.name}")
                self.fixes_applied.append(f"Added saleDate to DailySales entity")
            else:
                print(f"  ⚠️  Could not find insertion point in {file_path.name}")
    
    def fix_service_method_calls(self):
        """Fix #2: Wire up method calls in mainRtn()"""
        print("🔧 Fix #2: Wiring up method calls in service...")
        
        # Find service files (e.g., DiscountFinalService.java)
        service_files = list(self.output_dir.rglob("**/*Service.java"))
        
        for file_path in service_files:
            content = file_path.read_text()
            
            # Find mainRtn method
            if 'public void mainRtn(' not in content:
                continue
            
            # Check if processCustomers is already called
            if 'processCustomers(ctx)' in content:
                print(f"  ℹ️  Method calls already wired in {file_path.name}")
                continue
            
            # Pattern: Find mainRtn method and add processCustomers call after connectDb
            pattern = r'(public void mainRtn\([^)]+\)\s*\{[^}]*connectDb\(ctx\);)'
            replacement = r'\1\n        processCustomers(ctx);'
            
            new_content = re.sub(pattern, replacement, content, flags=re.DOTALL)
            
            if new_content != content:
                file_path.write_text(new_content)
                print(f"  ✅ Added processCustomers() call to {file_path.name}")
                self.fixes_applied.append(f"Wired method calls in {file_path.name}")
    
    def fix_cursor_iteration(self):
        """Fix #3: Implement cursor iteration in fetchAndProcess()"""
        print("🔧 Fix #3: Implementing cursor iteration...")
        
        service_files = list(self.output_dir.rglob("**/*Service.java"))
        
        for file_path in service_files:
            content = file_path.read_text()
            
            # Find declareCursor method
            if 'public void declareCursor(' not in content:
                continue
            
            # Fix 3a: Store cursor results in context
            pattern = r'(log\.info\("DECLARE CURSOR C1 materialized: \{\} row\(s\)", rows\.size\(\)\);)'
            replacement = r'\1\n        ctx.setCustomerRows(rows);'
            
            new_content = re.sub(pattern, replacement, content)
            
            # Fix 3b: Implement fetchAndProcess iteration
            fetch_pattern = r'public void fetchAndProcess\([^)]+\)\s*\{\s*// Intentionally no-op[^}]*\}'
            fetch_replacement = '''public void fetchAndProcess(DiscountFinalProgramContext ctx) {
        List<CustomerResult> rows = ctx.getCustomerRows();
        if (rows != null && !rows.isEmpty()) {
            displayHeader(ctx);
            for (CustomerResult row : rows) {
                ctx.setHcustid(row.getCustomerId());
                ctx.setHname(row.getCustomerName());
                ctx.setHsales(row.getSaleAmount());
                
                calculateDiscount(ctx);
                insertDiscount(ctx);
                
                Integer count = ctx.getWsCustomerCount();
                ctx.setWsCustomerCount(count == null ? 1 : count + 1);
                Integer recCount = ctx.getWsRecordCount();
                ctx.setWsRecordCount(recCount == null ? 1 : recCount + 1);
            }
            displayTotals(ctx);
        }
    }'''
            
            new_content = re.sub(fetch_pattern, fetch_replacement, new_content, flags=re.DOTALL)
            
            if new_content != content:
                file_path.write_text(new_content)
                print(f"  ✅ Implemented cursor iteration in {file_path.name}")
                self.fixes_applied.append(f"Implemented cursor iteration in {file_path.name}")
    
    def fix_entry_point(self):
        """Fix #4: Add CommandLineRunner entry point"""
        print("🔧 Fix #4: Adding CommandLineRunner entry point...")
        
        # Find MainApplication.java
        main_app_files = list(self.output_dir.rglob("**/MainApplication.java"))
        
        if not main_app_files:
            print("  ⚠️  MainApplication.java not found, skipping")
            return
        
        for file_path in main_app_files:
            content = file_path.read_text()
            
            # Check if CommandLineRunner already implemented
            if 'implements CommandLineRunner' in content:
                print(f"  ℹ️  CommandLineRunner already implemented in {file_path.name}")
                continue
            
            # Find service files anywhere in the project (not just in same directory)
            service_files = list(self.output_dir.rglob("**/*Service.java"))
            if not service_files:
                print("  ⚠️  No service files found, cannot determine service name")
                continue
            
            # Filter out test files
            service_files = [f for f in service_files if '/test/' not in str(f)]
            if not service_files:
                print("  ⚠️  No non-test service files found")
                continue
            
            service_name = service_files[0].stem  # e.g., "DiscountFinalService"
            service_var = service_name[0].lower() + service_name[1:]  # e.g., "discountFinalService"
            context_class = service_name.replace("Service", "ProgramContext")
            
            # Add implements CommandLineRunner
            new_content = content.replace(
                'public class MainApplication {',
                'public class MainApplication implements CommandLineRunner {'
            )
            
            # Add service autowiring and run method before main method
            runner_code = f'''
    @Autowired
    private {service_name} {service_var};
    
    @Override
    public void run(String... args) throws Exception {{
        {context_class} ctx = new {context_class}();
        
        // Initialize context
        ctx.setDbname("coboldb");
        ctx.setUsername("sa");
        ctx.setPasswd("");
        ctx.setWsCustomerCount(0);
        ctx.setWsRecordCount(0);
        
        // Execute service
        {service_var}.execute(ctx);
        
        System.out.println("Execution completed successfully");
    }}
    
    '''
            
            new_content = new_content.replace(
                '    public static void main(String[] args) {',
                runner_code + '    public static void main(String[] args) {'
            )
            
            # Add imports
            if 'import org.springframework.boot.CommandLineRunner;' not in new_content:
                new_content = new_content.replace(
                    'import org.springframework.boot.SpringApplication;',
                    'import org.springframework.boot.SpringApplication;\nimport org.springframework.boot.CommandLineRunner;\nimport org.springframework.beans.factory.annotation.Autowired;'
                )
            
            # Add service and context imports
            # Find the service package by looking at the service file
            service_file = service_files[0]
            service_content = service_file.read_text()
            service_package_match = re.search(r'package\s+([^;]+);', service_content)
            if service_package_match:
                service_package = service_package_match.group(1)
                
                # Add service import
                if f'import {service_package}.{service_name};' not in new_content:
                    new_content = new_content.replace(
                        'import org.springframework.beans.factory.annotation.Autowired;',
                        f'import org.springframework.beans.factory.annotation.Autowired;\nimport {service_package}.{service_name};'
                    )
                
                # Add context import (usually in shared.dto package)
                context_import = f'import com.company.cobol.shared.dto.{context_class};'
                if context_import not in new_content:
                    new_content = new_content.replace(
                        f'import {service_package}.{service_name};',
                        f'import {service_package}.{service_name};\n{context_import}'
                    )
            
            if new_content != content:
                file_path.write_text(new_content)
                print(f"  ✅ Added CommandLineRunner to {file_path.name}")
                self.fixes_applied.append(f"Added CommandLineRunner entry point")
    
    def fix_error_handling(self):
        """Fix #6: Fix error handling to use correct variable"""
        print("🔧 Fix #5: Fixing error handling variables...")
        
        service_files = list(self.output_dir.rglob("**/*Service.java"))
        
        for file_path in service_files:
            content = file_path.read_text()
            
            # Find errorRtn method with wrong variable
            pattern = r'System\.out\.println\("SQL Error Message: " \+ ctx\.getUsername\(\)\);'
            replacement = 'System.out.println("SQL Error Message: " + ctx.getSqlerrmc());\n        System.out.println("SQL Code: " + ctx.getSqlCode());'
            
            new_content = re.sub(pattern, replacement, content)
            
            if new_content != content:
                file_path.write_text(new_content)
                print(f"  ✅ Fixed error handling in {file_path.name}")
                self.fixes_applied.append(f"Fixed error handling in {file_path.name}")
    
    def fix_unused_imports(self):
        """Fix #10: Remove unused imports"""
        print("🔧 Fix #6: Removing unused imports...")
        
        java_files = list(self.output_dir.rglob("**/*.java"))
        fixed_count = 0
        
        for file_path in java_files:
            content = file_path.read_text()
            
            # Find all imports
            import_pattern = r'import\s+([^;]+);'
            imports = re.findall(import_pattern, content)
            
            if not imports:
                continue
            
            # Check which imports are used
            used_imports = []
            for imp in imports:
                class_name = imp.split('.')[-1]
                # Remove import statements temporarily to check usage
                code_without_imports = re.sub(r'import\s+[^;]+;\s*', '', content)
                
                # Check if class name appears in code
                if class_name in code_without_imports:
                    used_imports.append(imp)
            
            # Rebuild import section
            if len(used_imports) < len(imports):
                import_section = '\n'.join([f'import {imp};' for imp in sorted(set(used_imports))])
                
                # Replace old imports with new imports
                new_content = re.sub(
                    r'(package\s+[^;]+;\s*\n)(import\s+[^;]+;\s*)+',
                    r'\1' + import_section + '\n\n',
                    content
                )
                
                if new_content != content:
                    file_path.write_text(new_content)
                    fixed_count += 1
        
        if fixed_count > 0:
            print(f"  ✅ Optimized imports in {fixed_count} files")
            self.fixes_applied.append(f"Optimized imports in {fixed_count} files")


def main():
    if len(sys.argv) < 2:
        print("Usage: python quick_fix_generated_code.py <output_directory>")
        print()
        print("Example:")
        print("  python scripts/quick_fix_generated_code.py output/code_wiki_artifacts_61204549-e18a-4e12-bdb4-ade132f9ff39_converted")
        sys.exit(1)
    
    output_dir = sys.argv[1]
    
    try:
        fixer = QuickFixer(output_dir)
        fixer.apply_all_fixes()
        print()
        print("✅ Quick fixes completed successfully!")
        print("📝 Next steps:")
        print("  1. Review the changes")
        print("  2. Run: cd <output_dir> && mvn clean compile")
        print("  3. Run: mvn spring-boot:run")
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()
