"""
Static Data Service for Generation Module

Wraps StaticDataLifter to generate reference data loaders from COBOL static data patterns.
"""
import json
import logging
import sys
from pathlib import Path
from typing import Dict, Any, List

# Add parent directories to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))
from core.StaticDataLifter import StaticDataLifter

logger = logging.getLogger(__name__)


class StaticDataService:
    """Service for lifting static COBOL data into Java reference data loaders"""

    def __init__(self):
        self.logger = logger

    def lift_static_data(
        self,
        ir_path: Path,
        blueprint_path: Path,
        java_code_dir: Path,
    ) -> Dict[str, Any]:
        """
        Lift static data from COBOL IR and generate reference data loaders.

        Args:
            ir_path: Path to IR.json
            blueprint_path: Path to blueprint.json (contains config_classes)
            java_code_dir: Directory pointing to java_code (where src/main/java and src/main/resources are)

        Returns:
            {
                'success': bool,
                'generated_classes': List[str],
                'generated_files': List[str]
            }
        """
        if not ir_path.exists() or not blueprint_path.exists():
            return {
                'success': False,
                'generated_classes': [],
                'generated_files': []
            }

        try:
            # Load IR and blueprint
            with open(ir_path, 'r', encoding='utf-8') as f:
                ir_data = json.load(f)
            
            with open(blueprint_path, 'r', encoding='utf-8') as f:
                blueprint = json.load(f)

            # Check if config_classes exist
            config_classes = blueprint.get("config_classes", [])
            if not config_classes:
                self.logger.info("No config_classes found in blueprint, skipping static data lifting")
                return {
                    'success': True,
                    'generated_classes': [],
                    'generated_files': []
                }

            # Get base package from blueprint
            base_package = blueprint.get("base_package", "com.company.cobol")

            # Initialize lifter with java_code_dir as output
            lifter = StaticDataLifter(java_code_dir)
            
            # Lift static data
            generated_classes = lifter.lift_static_data(
                ir_data=ir_data,
                config_classes=config_classes,
                package_name=base_package
            )

            self.logger.info(
                f"Generated {len(generated_classes)} static data loader classes: {generated_classes}"
            )

            return {
                'success': True,
                'generated_classes': generated_classes,
                'generated_files': generated_classes  # For now, just return class names
            }

        except Exception as e:
            self.logger.error(f"Static data lifting failed: {e}", exc_info=True)
            return {
                'success': False,
                'generated_classes': [],
                'generated_files': [],
                'error': str(e)
            }

