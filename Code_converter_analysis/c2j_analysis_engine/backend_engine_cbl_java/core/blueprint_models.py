"""
Pydantic Models for Blueprint Data Structures

Defines typed models for the core blueprint entities:
- BlueprintField: A field within an entity (regular or 88-level condition)
- BooleanMethod: An 88-level condition getter method
- BlueprintEntity: A domain entity with fields and boolean methods

Also provides normalization utilities to convert raw/mixed data (strings, dicts)
into validated structures. This prevents the 'str' object has no attribute 'get'
error class that occurs when LLM responses return field names as strings instead
of field dictionaries.

Usage:
    from core.blueprint_models import normalize_entity, normalize_field_list

    # Normalize an entity dict in-place (safe for downstream dict-based code)
    normalize_entity(entity)

    # Normalize a list of mixed field items
    clean_fields = normalize_field_list(raw_fields)

Incremental Adoption:
    These models can be adopted file-by-file. Existing dict-based code continues
    to work because normalize_*() functions produce plain dicts, not model instances.
    The models serve as the canonical schema definition and validation layer.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Union

try:
    from pydantic import BaseModel, ConfigDict, field_validator
    PYDANTIC_V2 = True
except ImportError:
    from pydantic import BaseModel, validator
    PYDANTIC_V2 = False


# =========================================================================
# Pydantic Models (canonical schema definitions)
# =========================================================================

if PYDANTIC_V2:
    class BlueprintField(BaseModel):
        """
        A field within a blueprint entity.

        Handles both regular data fields and 88-level condition fields.
        Uses extra='allow' to tolerate additional keys from LLM responses.
        """
        model_config = ConfigDict(extra='allow')

        name: str = "unnamed_field"
        type: str = "String"
        pic: Optional[str] = None
        cobol_name: Optional[str] = None
        mapped_from_ir_field: Optional[str] = None
        mapped_from_field: Optional[str] = None
        initial_value: Optional[Any] = None
        is_88_level: Optional[bool] = None
        parent_field: Optional[str] = None
        condition_values: Optional[List[Any]] = None
        condition_name: Optional[str] = None
        original_cobol_name: Optional[str] = None
        getter_name: Optional[str] = None
        parent_record: Optional[str] = None
        is_88_level_parent: Optional[bool] = None
        auto_generated: Optional[bool] = None
        reason: Optional[str] = None
        cobol_flag: Optional[bool] = None
        never_boolean: Optional[bool] = None

    class BooleanMethod(BaseModel):
        """
        A boolean getter method for an 88-level condition.
        """
        model_config = ConfigDict(extra='allow')

        name: str = "unnamed_method"
        condition_name: Optional[str] = None
        parent_field: Optional[str] = None
        condition_values: Optional[List[Any]] = None

    class BlueprintEntity(BaseModel):
        """
        A domain entity in the blueprint.

        ``fields`` and ``boolean_methods`` accept mixed input (strings, dicts,
        model instances) and auto-coerce them into validated
        ``BlueprintField`` / ``BooleanMethod`` instances on construction.
        """
        model_config = ConfigDict(extra='allow')

        name: str = "UnnamedEntity"
        package: Optional[str] = None
        fields: List[BlueprintField] = []
        mapped_from_record: Optional[str] = None
        boolean_methods: List[BooleanMethod] = []
        type: Optional[str] = None
        is_persistent: Optional[bool] = None
        classification_type: Optional[str] = None
        mapped_from: Optional[str] = None
        virtual_views: Optional[List[Dict[str, Any]]] = None

        @field_validator("fields", mode="before")
        @classmethod
        def _coerce_fields(cls, v: Any) -> List[Any]:
            if not isinstance(v, list):
                return []
            out: List[Any] = []
            for item in v:
                if item is None:
                    continue
                if isinstance(item, str):
                    out.append({"name": item, "type": "String"})
                elif isinstance(item, dict):
                    if "name" not in item or not item["name"]:
                        item["name"] = "unnamed_field"
                    out.append(item)
                else:
                    out.append(item)
            return out

        @field_validator("boolean_methods", mode="before")
        @classmethod
        def _coerce_methods(cls, v: Any) -> List[Any]:
            if not isinstance(v, list):
                return []
            out: List[Any] = []
            for item in v:
                if item is None:
                    continue
                if isinstance(item, str):
                    out.append({"name": item})
                elif isinstance(item, dict):
                    if "name" not in item or not item["name"]:
                        item["name"] = "unnamed_method"
                    out.append(item)
                else:
                    out.append(item)
            return out

else:
    class BlueprintField(BaseModel):  # type: ignore[no-redef]
        """A field within a blueprint entity (Pydantic v1 compat)."""
        name: str = "unnamed_field"
        type: str = "String"
        pic: Optional[str] = None
        cobol_name: Optional[str] = None
        mapped_from_ir_field: Optional[str] = None
        mapped_from_field: Optional[str] = None
        initial_value: Optional[Any] = None
        is_88_level: Optional[bool] = None
        parent_field: Optional[str] = None
        condition_values: Optional[List[Any]] = None
        condition_name: Optional[str] = None
        original_cobol_name: Optional[str] = None
        getter_name: Optional[str] = None
        parent_record: Optional[str] = None
        is_88_level_parent: Optional[bool] = None
        auto_generated: Optional[bool] = None
        reason: Optional[str] = None
        cobol_flag: Optional[bool] = None
        never_boolean: Optional[bool] = None

        class Config:
            extra = "allow"

    class BooleanMethod(BaseModel):  # type: ignore[no-redef]
        """A boolean getter method for an 88-level condition (Pydantic v1 compat)."""
        name: str = "unnamed_method"
        condition_name: Optional[str] = None
        parent_field: Optional[str] = None
        condition_values: Optional[List[Any]] = None

        class Config:
            extra = "allow"

    class BlueprintEntity(BaseModel):  # type: ignore[no-redef]
        """A domain entity in the blueprint (Pydantic v1 compat)."""
        name: str = "UnnamedEntity"
        package: Optional[str] = None
        fields: List[BlueprintField] = []
        mapped_from_record: Optional[str] = None
        boolean_methods: List[BooleanMethod] = []
        type: Optional[str] = None
        is_persistent: Optional[bool] = None
        classification_type: Optional[str] = None
        mapped_from: Optional[str] = None
        virtual_views: Optional[List[Dict[str, Any]]] = None

        class Config:
            extra = "allow"

        @validator("fields", pre=True, each_item=False, always=True)
        @classmethod
        def _coerce_fields(cls, v: Any) -> List[Any]:
            if not isinstance(v, list):
                return []
            out: List[Any] = []
            for item in v:
                if item is None:
                    continue
                if isinstance(item, str):
                    out.append({"name": item, "type": "String"})
                elif isinstance(item, dict):
                    if "name" not in item or not item["name"]:
                        item["name"] = "unnamed_field"
                    out.append(item)
                else:
                    out.append(item)
            return out

        @validator("boolean_methods", pre=True, each_item=False, always=True)
        @classmethod
        def _coerce_methods(cls, v: Any) -> List[Any]:
            if not isinstance(v, list):
                return []
            out: List[Any] = []
            for item in v:
                if item is None:
                    continue
                if isinstance(item, str):
                    out.append({"name": item})
                elif isinstance(item, dict):
                    if "name" not in item or not item["name"]:
                        item["name"] = "unnamed_method"
                    out.append(item)
                else:
                    out.append(item)
            return out


# =========================================================================
# Normalization Utilities
# =========================================================================

def _coerce_field_item(item: Any) -> Dict[str, Any]:
    """
    Coerce a single field item into a dict with at least a 'name' key.

    Handles:
    - str → {"name": str, "type": "String"}
    - dict → passed through (with 'name' default if missing)
    - BlueprintField → model_dump() / dict()
    - other → {"name": str(item), "type": "String"}
    """
    if isinstance(item, BlueprintField):
        try:
            return item.model_dump(exclude_none=True)
        except AttributeError:
            return item.dict(exclude_none=True)
    if isinstance(item, str):
        return {"name": item, "type": "String"}
    if isinstance(item, dict):
        if "name" not in item or not item["name"]:
            item["name"] = "unnamed_field"
        return item
    return {"name": str(item), "type": "String"}


def _coerce_boolean_method_item(item: Any) -> Dict[str, Any]:
    """
    Coerce a single boolean method item into a dict with at least a 'name' key.

    Handles:
    - str → {"name": str}
    - dict → passed through (with 'name' default if missing)
    - BooleanMethod → model_dump() / dict()
    - other → {"name": str(item)}
    """
    if isinstance(item, BooleanMethod):
        try:
            return item.model_dump(exclude_none=True)
        except AttributeError:
            return item.dict(exclude_none=True)
    if isinstance(item, str):
        return {"name": item}
    if isinstance(item, dict):
        if "name" not in item or not item["name"]:
            item["name"] = "unnamed_method"
        return item
    return {"name": str(item)}


def normalize_field_list(fields: Any) -> List[Dict[str, Any]]:
    """
    Normalize a list of mixed field items into a list of proper field dicts.

    This is the primary utility for preventing 'str' object has no attribute 'get'
    errors. Call this on any field list before iterating with .get() calls.

    Args:
        fields: List that may contain strings, dicts, BlueprintField instances, or None

    Returns:
        List of normalized field dictionaries, each guaranteed to have at least 'name'

    Example:
        >>> normalize_field_list(["WS-FLAG", {"name": "wsMode", "type": "String"}, None])
        [{"name": "WS-FLAG", "type": "String"}, {"name": "wsMode", "type": "String"}]
    """
    if not isinstance(fields, list):
        return []
    return [_coerce_field_item(item) for item in fields if item is not None]


def normalize_boolean_method_list(methods: Any) -> List[Dict[str, Any]]:
    """
    Normalize a list of mixed boolean method items into proper dicts.

    Args:
        methods: List that may contain strings, dicts, BooleanMethod instances, or None

    Returns:
        List of normalized boolean method dictionaries
    """
    if not isinstance(methods, list):
        return []
    return [_coerce_boolean_method_item(item) for item in methods if item is not None]


def normalize_entity(entity: Dict[str, Any]) -> Dict[str, Any]:
    """
    Normalize an entity dictionary in-place.

    Ensures that entity["fields"] and entity["boolean_methods"] contain only
    proper dictionaries (never raw strings). Modifies the entity dict in-place
    and also returns it for convenience.

    This is the recommended entry-point function. Call it once on each entity
    before iterating over its fields or boolean_methods.

    Args:
        entity: Entity dictionary from a blueprint

    Returns:
        The same entity dictionary, modified in-place with normalized fields
    """
    if not isinstance(entity, dict):
        return entity

    if "fields" in entity:
        entity["fields"] = normalize_field_list(entity["fields"])

    if "boolean_methods" in entity:
        entity["boolean_methods"] = normalize_boolean_method_list(entity["boolean_methods"])

    return entity


def normalize_blueprint_entities(blueprint: Dict[str, Any]) -> Dict[str, Any]:
    """
    Normalize all entities in a blueprint dictionary.

    Iterates over blueprint["entities"] and normalizes each entity's fields
    and boolean_methods. Modifies the blueprint in-place.

    Args:
        blueprint: Blueprint dictionary containing an "entities" list

    Returns:
        The same blueprint dictionary, modified in-place
    """
    if not isinstance(blueprint, dict):
        return blueprint

    for entity in blueprint.get("entities", []):
        if isinstance(entity, dict):
            normalize_entity(entity)

    return blueprint
