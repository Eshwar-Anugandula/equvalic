"""
Test for Runtime Fix #8: Spring Boot Plugin Configuration
Tests that main-module POM includes Spring Boot plugin with mainClass configuration
"""

import pytest
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from generators.pom_generator import PomGenerator
from core.template_renderer import TemplateRenderer


def test_main_module_has_spring_boot_plugin():
    """Test that main-module POM includes Spring Boot plugin"""
    config = {
        'project': {
            'group_id': 'com.company.cobol',
            'name': 'cobol-conversion',
            'version': '1.0.0-SNAPSHOT'
        },
        'generation': {'use_lombok': True}
    }
    
    templates_dir = os.path.join(os.path.dirname(__file__), 'templates')
    template_renderer = TemplateRenderer(templates_dir)
    generator = PomGenerator(template_renderer, config)
    
    module = {
        'name': 'main-module',
        'dependencies': []
    }
    
    pom_content = generator.generate_module_pom(module)
    
    # Assertions
    assert '<build>' in pom_content, "main-module POM should have <build> section"
    assert '<artifactId>spring-boot-maven-plugin</artifactId>' in pom_content, \
        "main-module POM should include Spring Boot plugin"
    assert '<mainClass>com.company.cobol.main.MainApplication</mainClass>' in pom_content, \
        "main-module POM should specify mainClass"
    assert '<configuration>' in pom_content, "Plugin should have configuration section"
    
    print("✅ Fix #8: main-module POM includes Spring Boot plugin")


def test_other_modules_no_spring_boot_plugin():
    """Test that non-main modules don't include Spring Boot plugin"""
    config = {
        'project': {
            'group_id': 'com.company.cobol',
            'name': 'cobol-conversion',
            'version': '1.0.0-SNAPSHOT'
        },
        'generation': {'use_lombok': True}
    }
    
    templates_dir = os.path.join(os.path.dirname(__file__), 'templates')
    template_renderer = TemplateRenderer(templates_dir)
    generator = PomGenerator(template_renderer, config)
    
    for module_name in ['shared-module', 'util-module']:
        module = {
            'name': module_name,
            'dependencies': []
        }
        
        pom_content = generator.generate_module_pom(module)
        
        # Should NOT have Spring Boot plugin mainClass
        assert '<mainClass>' not in pom_content, \
            f"{module_name} should NOT have Spring Boot plugin mainClass"
    
    print("✅ Fix #8: Other modules don't include Spring Boot plugin")


def test_plugin_configuration_format():
    """Test that plugin configuration has correct format"""
    config = {
        'project': {
            'group_id': 'com.company.cobol',
            'name': 'cobol-conversion',
            'version': '1.0.0-SNAPSHOT'
        },
        'generation': {'use_lombok': True}
    }
    
    templates_dir = os.path.join(os.path.dirname(__file__), 'templates')
    template_renderer = TemplateRenderer(templates_dir)
    generator = PomGenerator(template_renderer, config)
    
    module = {
        'name': 'main-module',
        'dependencies': []
    }
    
    pom_content = generator.generate_module_pom(module)
    
    # Check structure
    assert pom_content.count('<build>') == 1, "Should have exactly one <build> section"
    assert pom_content.count('</build>') == 1, "Should close <build> section"
    assert pom_content.count('<plugins>') == 1, "Should have exactly one <plugins> section"
    assert pom_content.count('</plugins>') == 1, "Should close <plugins> section"
    
    # Check order
    build_index = pom_content.index('<build>')
    dependencies_index = pom_content.index('</dependencies>')
    assert build_index > dependencies_index, "<build> should come after </dependencies>"
    
    print("✅ Fix #8: Plugin configuration has correct format")


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
