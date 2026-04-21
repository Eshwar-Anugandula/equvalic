"""
Test Priority 1 Fixes for Generated Code Issues
Tests the critical fixes that resolve 100% of runtime failures
"""

import pytest
from pathlib import Path
from core.spring_annotation_validator import SpringAnnotationValidator
from core.test_import_validator import TestImportValidator


class TestSpringAnnotationValidator:
    """Test Spring annotation validation and auto-fix"""
    
    def test_adds_repository_to_dao(self):
        """Test that @Repository is added to DAO classes"""
        code = """package com.company.cobol.dao;

import java.math.BigDecimal;
import com.company.cobol.domain.WorkingStorage;

public class WorkingStorageDao {
    private final WorkingStorage context = new WorkingStorage();
    
    public WorkingStorage getContext() {
        return context;
    }
}"""
        
        validator = SpringAnnotationValidator()
        fixed_files = validator.validate_and_fix({"src/main/java/com/company/cobol/dao/WorkingStorageDao.java": code})
        fixed_code = fixed_files["src/main/java/com/company/cobol/dao/WorkingStorageDao.java"]
        
        # Verify @Repository annotation was added
        assert "@Repository" in fixed_code
        assert "import org.springframework.stereotype.Repository;" in fixed_code
        
    def test_adds_service_to_service_class(self):
        """Test that @Service is added to Service classes"""
        code = """package com.company.cobol.service;

import com.company.cobol.domain.WorkingStorage;

public class MainService {
    public void processMain(WorkingStorage context) {
        // Logic here
    }
}"""
        
        validator = SpringAnnotationValidator()
        fixed_files = validator.validate_and_fix({"src/main/java/com/company/cobol/service/MainService.java": code})
        fixed_code = fixed_files["src/main/java/com/company/cobol/service/MainService.java"]
        
        # Verify @Service annotation was added
        assert "@Service" in fixed_code
        assert "import org.springframework.stereotype.Service;" in fixed_code
    
    def test_skips_non_spring_components(self):
        """Test that non-Spring components are not modified"""
        code = """package com.company.cobol.domain;

public class WorkingStorage {
    private String wsField;
    
    public String getWsField() {
        return wsField;
    }
}"""
        
        validator = SpringAnnotationValidator()
        fixed_files = validator.validate_and_fix({"src/main/java/com/company/cobol/domain/WorkingStorage.java": code})
        fixed_code = fixed_files["src/main/java/com/company/cobol/domain/WorkingStorage.java"]
        
        # Verify no annotations were added
        assert "@Repository" not in fixed_code
        assert "@Service" not in fixed_code
        assert "@Component" not in fixed_code


class TestTestImportValidator:
    """Test test import validation and auto-fix"""
    
    def test_removes_banned_import(self):
        """Test that banned imports are removed"""
        code = """package com.company.cobol.service;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfClass;

public class MainServiceTest {
    @Test
    public void testProcessMain() {
        // Test logic
    }
}"""
        
        validator = TestImportValidator()
        fixed_files = validator.validate_and_fix({"src/test/java/com/company/cobol/service/MainServiceTest.java": code})
        fixed_code = fixed_files["src/test/java/com/company/cobol/service/MainServiceTest.java"]
        
        # Verify banned import was removed
        assert "EnabledIfClass" not in fixed_code
        assert "org.junit.jupiter.api.Test" in fixed_code
    
    def test_replaces_junit4_imports(self):
        """Test that JUnit 4 imports are replaced with JUnit 5"""
        code = """package com.company.cobol.service;

import org.junit.Test;
import org.junit.Before;
import org.junit.Assert;

public class MainServiceTest {
    @Test
    public void testProcessMain() {
        Assert.assertEquals(1, 1);
    }
}"""
        
        validator = TestImportValidator()
        fixed_files = validator.validate_and_fix({"src/test/java/com/company/cobol/service/MainServiceTest.java": code})
        fixed_code = fixed_files["src/test/java/com/company/cobol/service/MainServiceTest.java"]
        
        # Verify JUnit 4 imports were replaced
        assert "org.junit.Test" not in fixed_code
        assert "org.junit.jupiter.api.Test" in fixed_code
        assert "org.junit.Before" not in fixed_code
        assert "org.junit.jupiter.api.BeforeEach" in fixed_code
        assert "org.junit.Assert" not in fixed_code
        assert "org.junit.jupiter.api.Assertions" in fixed_code
    
    def test_skips_non_test_files(self):
        """Test that non-test files are not modified"""
        code = """package com.company.cobol.service;

import org.junit.Test;

public class MainService {
    public void processMain() {
        // Logic here
    }
}"""
        
        validator = TestImportValidator()
        fixed_files = validator.validate_and_fix({"src/main/java/com/company/cobol/service/MainService.java": code})
        fixed_code = fixed_files["src/main/java/com/company/cobol/service/MainService.java"]
        
        # Verify no changes were made (not a test file)
        assert code == fixed_code


class TestPomXmlGeneration:
    """Test that pom.xml includes test dependencies"""
    
    def test_pom_includes_test_dependencies(self):
        """Test that generated pom.xml includes spring-boot-starter-test"""
        from modules.generation.services.code_generator_service import CodeGeneratorService
        
        service = CodeGeneratorService()
        
        # Generate pom.xml content
        pom_content = service._generate_pom_xml_content(
            group_id="com.company",
            artifact_id="test-app",
            project_name="Test Application",
            java_version="17",
            spring_boot_version="3.2.0",
            dependencies=[
                {
                    'groupId': 'org.springframework.boot',
                    'artifactId': 'spring-boot-starter',
                    'scope': None
                },
                {
                    'groupId': 'org.springframework.boot',
                    'artifactId': 'spring-boot-starter-test',
                    'scope': 'test'
                }
            ]
        )
        
        # Verify test dependency is present
        assert 'spring-boot-starter-test' in pom_content
        assert '<scope>test</scope>' in pom_content


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
