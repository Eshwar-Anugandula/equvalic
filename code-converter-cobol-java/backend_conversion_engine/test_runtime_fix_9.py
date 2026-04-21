"""
Test for Runtime Fix #9: Component Scanning Configuration
Tests that MainApplication includes scanBasePackages for multi-module project
"""

import pytest
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from generators.config_generator import ConfigGenerator
from core.template_renderer import TemplateRenderer


def test_main_application_has_component_scanning():
    """Test that MainApplication includes scanBasePackages"""
    config = {
        'project': {
            'group_id': 'com.company.cobol',
            'name': 'cobol-conversion'
        }
    }
    
    templates_dir = os.path.join(os.path.dirname(__file__), 'templates')
    template_renderer = TemplateRenderer(templates_dir)
    generator = ConfigGenerator(template_renderer, config)
    
    app_content = generator.generate_main_application('com.company.cobol.main')
    
    # Assertions
    assert 'scanBasePackages' in app_content, \
        "MainApplication should have scanBasePackages attribute"
    assert 'com.company.cobol.main' in app_content, \
        "Should scan main package"
    assert 'com.company.cobol.util.service' in app_content, \
        "Should scan util.service package"
    assert 'com.company.cobol.shared' in app_content, \
        "Should scan shared package"
    assert '@EntityScan' in app_content, \
        "Should have @EntityScan annotation"
    assert '@EnableJpaRepositories' in app_content, \
        "Should have @EnableJpaRepositories annotation"
    
    print("✅ Fix #9: MainApplication includes component scanning")


def test_scan_packages_array_format():
    """Test that scanBasePackages uses array format"""
    config = {
        'project': {
            'group_id': 'com.company.cobol',
            'name': 'cobol-conversion'
        }
    }
    
    templates_dir = os.path.join(os.path.dirname(__file__), 'templates')
    template_renderer = TemplateRenderer(templates_dir)
    generator = ConfigGenerator(template_renderer, config)
    
    app_content = generator.generate_main_application('com.company.cobol.main')
    
    # Should have array format with curly braces
    assert 'scanBasePackages = {' in app_content, \
        "scanBasePackages should use array format with curly braces"
    assert '}' in app_content, "Array should be closed with curly brace"
    
    # Should have multiple packages separated by commas
    scan_section = app_content[app_content.index('scanBasePackages'):app_content.index('@EntityScan')]
    assert scan_section.count('"') >= 6, \
        "Should have at least 3 packages (6 quotes)"
    
    print("✅ Fix #9: scanBasePackages uses correct array format")


def test_annotation_order():
    """Test that annotations are in correct order"""
    config = {
        'project': {
            'group_id': 'com.company.cobol',
            'name': 'cobol-conversion'
        }
    }
    
    templates_dir = os.path.join(os.path.dirname(__file__), 'templates')
    template_renderer = TemplateRenderer(templates_dir)
    generator = ConfigGenerator(template_renderer, config)
    
    app_content = generator.generate_main_application('com.company.cobol.main')
    
    # Check order
    spring_boot_app_index = app_content.index('@SpringBootApplication')
    entity_scan_index = app_content.index('@EntityScan')
    enable_jpa_index = app_content.index('@EnableJpaRepositories')
    
    assert spring_boot_app_index < entity_scan_index, \
        "@SpringBootApplication should come before @EntityScan"
    assert entity_scan_index < enable_jpa_index, \
        "@EntityScan should come before @EnableJpaRepositories"
    
    print("✅ Fix #9: Annotations are in correct order")


def test_different_base_packages():
    """Test that different base packages work correctly"""
    test_cases = [
        'com.company.cobol',
        'com.example.app',
        'org.mycompany.system'
    ]
    
    for base_package in test_cases:
        config = {
            'project': {
                'group_id': base_package,
                'name': 'test-app'
            }
        }
        
        templates_dir = os.path.join(os.path.dirname(__file__), 'templates')
        template_renderer = TemplateRenderer(templates_dir)
        generator = ConfigGenerator(template_renderer, config)
        
        app_content = generator.generate_main_application(f'{base_package}.main')
        
        # Check that base package is used correctly
        assert f'{base_package}.main' in app_content
        assert f'{base_package}.util.service' in app_content
        assert f'{base_package}.shared' in app_content
        assert f'{base_package}.shared.model' in app_content
        assert f'{base_package}.shared.repository' in app_content
    
    print("✅ Fix #9: Works with different base packages")


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
