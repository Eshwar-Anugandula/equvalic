"""
Maven Dependency Manager

Manages Maven dependencies for generated projects to ensure all required
dependencies are included in the pom.xml file.
"""

from typing import List, Dict, Any
import logging

logger = logging.getLogger(__name__)

class MavenDependencyManager:
    """Manages Maven dependencies for generated projects."""
    
    def __init__(self):
        self.required_dependencies = [
            {
                'groupId': 'org.springframework.boot',
                'artifactId': 'spring-boot-starter',
                'version': None  # Use Spring Boot BOM version
            },
            {
                'groupId': 'org.springframework.boot',
                'artifactId': 'spring-boot-starter-data-jpa',
                'version': None
            },
            {
                'groupId': 'org.projectlombok',
                'artifactId': 'lombok',
                'version': '1.18.30',
                'scope': 'provided'
            },
            {
                'groupId': 'org.springframework.boot',
                'artifactId': 'spring-boot-starter-test',
                'version': None,
                'scope': 'test'
            }
        ]
    
    def get_required_dependencies(self) -> List[Dict[str, Any]]:
        """Get the list of required dependencies for generated projects."""
        return self.required_dependencies.copy()
    
    def add_dependency(self, group_id: str, artifact_id: str, version: str = None, scope: str = None):
        """Add a new required dependency."""
        dependency = {
            'groupId': group_id,
            'artifactId': artifact_id
        }
        
        if version:
            dependency['version'] = version
        if scope:
            dependency['scope'] = scope
        
        self.required_dependencies.append(dependency)
        logger.info(f"Added dependency: {group_id}:{artifact_id}")
    
    def generate_pom_dependencies_section(self) -> str:
        """Generate the dependencies section for pom.xml."""
        lines = ['    <dependencies>']
        
        for dep in self.required_dependencies:
            lines.append('        <dependency>')
            lines.append(f'            <groupId>{dep["groupId"]}</groupId>')
            lines.append(f'            <artifactId>{dep["artifactId"]}</artifactId>')
            
            if dep.get('version'):
                lines.append(f'            <version>{dep["version"]}</version>')
            
            if dep.get('scope'):
                lines.append(f'            <scope>{dep["scope"]}</scope>')
            
            lines.append('        </dependency>')
        
        lines.append('    </dependencies>')
        return '\n'.join(lines)
