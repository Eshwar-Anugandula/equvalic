"""
JSON Schema definitions for IR-based artifacts.

Defines schemas for:
- program_summary.json
- blueprint.json

Used for validation and ensuring outputs conform to expected structure.
"""

from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field


@dataclass
class ProgramSummarySchema:
    """Schema definition for program_summary.json"""
    
    @staticmethod
    def get_schema() -> Dict[str, Any]:
        """Get JSON schema for program summary"""
        return {
            "type": "object",
            "required": ["program_name", "purpose", "overview"],
            "properties": {
                "program_name": {"type": "string"},
                "purpose": {"type": "string"},
                "overview": {"type": "string"},
                "data_structures": {
                    "type": "object",
                    "properties": {
                        "records": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "name": {"type": "string"},
                                    "description": {"type": "string"},
                                    "fields": {
                                        "type": "array",
                                        "items": {
                                            "type": "object",
                                            "properties": {
                                                "name": {"type": "string"},
                                                "type": {"type": "string"},
                                                "description": {"type": "string"}
                                            }
                                        }
                                    }
                                }
                            }
                        },
                        "variables": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "name": {"type": "string"},
                                    "type": {"type": "string"},
                                    "description": {"type": "string"}
                                }
                            }
                        }
                    }
                },
                "control_flow": {
                    "type": "object",
                    "properties": {
                        "entry_point": {"type": "string"},
                        "paragraphs": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "name": {"type": "string"},
                                    "description": {"type": "string"},
                                    "statements": {"type": "array"}
                                }
                            }
                        },
                        "flow_description": {"type": "string"}
                    }
                },
                "io_operations": {
                    "type": "object",
                    "properties": {
                        "files": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "name": {"type": "string"},
                                    "role": {"type": "string"},
                                    "description": {"type": "string"}
                                }
                            }
                        },
                        "operations": {"type": "array", "items": {"type": "string"}}
                    }
                },
                "dependencies": {
                    "type": "object",
                    "properties": {
                        "called_programs": {"type": "array", "items": {"type": "string"}},
                        "file_dependencies": {"type": "array", "items": {"type": "string"}},
                        "external_dependencies": {"type": "array", "items": {"type": "string"}}
                    }
                },
                "key_business_logic": {"type": "array", "items": {"type": "string"}},
                "complexity": {
                    "type": "object",
                    "properties": {
                        "level": {"type": "string", "enum": ["Low", "Medium", "High"]},
                        "factors": {"type": "array", "items": {"type": "string"}}
                    }
                },
                "conversion_notes": {"type": "array", "items": {"type": "string"}},
                "metadata": {
                    "type": "object",
                    "properties": {
                        "conversion_id": {"type": "string"},
                        "timestamp": {"type": "string"},
                        "processing_time": {"type": "number"}
                    }
                }
            }
        }
    
    @staticmethod
    def validate(data: Dict[str, Any]) -> tuple[bool, List[str]]:
        """
        Validate program summary against schema.
        
        Returns:
            Tuple of (is_valid, list_of_errors)
        """
        errors = []
        schema = ProgramSummarySchema.get_schema()
        
        # Check required fields
        required = schema.get("required", [])
        for field in required:
            if field not in data:
                errors.append(f"Missing required field: {field}")
        
        # Check program_name
        if "program_name" in data and not isinstance(data["program_name"], str):
            errors.append("program_name must be a string")
        
        # Check purpose
        if "purpose" in data and not isinstance(data["purpose"], str):
            errors.append("purpose must be a string")
        
        # Check overview
        if "overview" in data and not isinstance(data["overview"], str):
            errors.append("overview must be a string")
        
        # Check data_structures
        if "data_structures" in data:
            ds = data["data_structures"]
            if not isinstance(ds, dict):
                errors.append("data_structures must be an object")
            else:
                if "records" in ds and not isinstance(ds["records"], list):
                    errors.append("data_structures.records must be an array")
                if "variables" in ds and not isinstance(ds["variables"], list):
                    errors.append("data_structures.variables must be an array")
        
        # Check control_flow
        if "control_flow" in data:
            cf = data["control_flow"]
            if not isinstance(cf, dict):
                errors.append("control_flow must be an object")
            else:
                if "paragraphs" in cf and not isinstance(cf["paragraphs"], list):
                    errors.append("control_flow.paragraphs must be an array")
        
        # Check complexity level
        if "complexity" in data:
            comp = data["complexity"]
            if isinstance(comp, dict) and "level" in comp:
                level = comp["level"]
                if level not in ["Low", "Medium", "High"]:
                    errors.append(f"complexity.level must be one of: Low, Medium, High (got: {level})")
        
        return len(errors) == 0, errors


@dataclass
class BlueprintSchema:
    """Schema definition for blueprint.json"""
    
    @staticmethod
    def get_schema() -> Dict[str, Any]:
        """Get JSON schema for blueprint"""
        return {
            "type": "object",
            "required": ["artifact_type", "base_package", "packages"],
            "properties": {
                "artifact_type": {
                    "type": "string",
                    "enum": ["SPRING_BATCH_JOB", "REST_SERVICE", "CLI_APP", "SPRING_BOOT_APP"]
                },
                "base_package": {"type": "string"},
                "packages": {
                    "type": "object",
                    "required": ["domain", "service"],
                    "properties": {
                        "domain": {"type": "string"},
                        "batch": {"type": "string"},
                        "config": {"type": "string"},
                        "service": {"type": "string"},
                        "controller": {"type": "string"}
                    }
                },
                "entities": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "package": {"type": "string"},
                            "fields": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "name": {"type": "string"},
                                        "type": {"type": "string"},
                                        "mapped_from_ir_field": {"type": "string"}
                                    }
                                }
                            }
                        }
                    }
                },
                "services": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "package": {"type": "string"},
                            "methods": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "name": {"type": "string"},
                                        "params": {"type": "array", "items": {"type": "string"}},
                                        "return_type": {"type": "string"},
                                        "mapped_from_paragraph": {"type": "string"}
                                    }
                                }
                            }
                        }
                    }
                },
                "batch_jobs": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "steps": {"type": "array"}
                        }
                    }
                },
                "rest_endpoints": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "controller_name": {"type": "string"},
                            "path": {"type": "string"},
                            "method": {"type": "string"},
                            "handler": {"type": "string"},
                            "request_body": {"type": "object"},
                            "response_body": {"type": "object"}
                        }
                    }
                },
                "metadata": {
                    "type": "object",
                    "properties": {
                        "conversion_id": {"type": "string"},
                        "timestamp": {"type": "string"},
                        "processing_time": {"type": "number"}
                    }
                }
            }
        }
    
    @staticmethod
    def validate(data: Dict[str, Any]) -> tuple[bool, List[str]]:
        """
        Validate blueprint against schema.
        
        Returns:
            Tuple of (is_valid, list_of_errors)
        """
        errors = []
        schema = BlueprintSchema.get_schema()
        
        # Check required fields
        required = schema.get("required", [])
        for field in required:
            if field not in data:
                errors.append(f"Missing required field: {field}")
        
        # Check artifact_type
        if "artifact_type" in data:
            at = data["artifact_type"]
            valid_types = ["SPRING_BATCH_JOB", "REST_SERVICE", "CLI_APP", "SPRING_BOOT_APP"]
            if at not in valid_types:
                errors.append(f"artifact_type must be one of: {valid_types} (got: {at})")
        
        # Check base_package
        if "base_package" in data and not isinstance(data["base_package"], str):
            errors.append("base_package must be a string")
        
        # Check packages
        if "packages" in data:
            pkgs = data["packages"]
            if not isinstance(pkgs, dict):
                errors.append("packages must be an object")
            else:
                required_packages = ["domain", "service"]
                for pkg in required_packages:
                    if pkg not in pkgs:
                        errors.append(f"packages.{pkg} is required")
                    elif not isinstance(pkgs[pkg], str):
                        errors.append(f"packages.{pkg} must be a string")
        
        # Check arrays
        array_fields = ["entities", "services", "batch_jobs", "rest_endpoints"]
        for field in array_fields:
            if field in data and not isinstance(data[field], list):
                errors.append(f"{field} must be an array")
        
        return len(errors) == 0, errors


def validate_program_summary(data: Dict[str, Any]) -> tuple[bool, List[str]]:
    """Validate program summary data"""
    return ProgramSummarySchema.validate(data)


def validate_blueprint(data: Dict[str, Any]) -> tuple[bool, List[str]]:
    """Validate blueprint data"""
    return BlueprintSchema.validate(data)

