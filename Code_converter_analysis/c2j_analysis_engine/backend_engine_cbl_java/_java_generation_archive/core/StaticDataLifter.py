import json
import re
from typing import Dict, Any, List
from pathlib import Path

class StaticDataLifter:
    """
    Lifts hardcoded COBOL 'REDEFINES' tables into external JSON configuration
    and generates Java Reference Data Loaders.
    """

    def __init__(self, output_dir: Path):
        self.output_dir = output_dir

    def lift_static_data(self, ir_data: Dict[str, Any], config_classes: List[Dict[str, Any]], package_name: str) -> List[str]:
        """
        Main entry point.
        
        Args:
            ir_data: COBOL IR data
            config_classes: List of config class definitions from blueprint (each has 'name' and 'mapped_from_ir_record')
            package_name: Base package name for generated classes
            
        Returns:
            List of generated Java class names.
        """
        generated_classes = []
        
        if not config_classes:
            return generated_classes
        
        records = {r['name']: r for r in ir_data.get("data_model", {}).get("records", [])}
        
        for config_class in config_classes:
            # Get the IR record name that this config class maps to
            ir_record_name = config_class.get("mapped_from_ir_record") or config_class.get("name")
            if not ir_record_name:
                continue
            
            # The 'Container' record (e.g., WS-PRODUCT-DATA) holds the VALUE string
            container_rec = records.get(ir_record_name)
            
            # The 'Structure' record (e.g., WS-PRODUCT-TABLE) defines the layout
            # We need to find the record that REDEFINES this container
            structure_rec = self._find_redefining_record(ir_record_name, records)
            
            if container_rec and structure_rec:
                # A. Extract Data to JSON
                extracted_data = self._extract_data(container_rec, structure_rec)
                json_filename = f"{self._to_kebab_case(ir_record_name)}.json"
                self._write_json_resource(json_filename, extracted_data, package_name)
                
                # B. Generate Java Loader
                class_name = config_class.get("name") or f"{self._to_pascal_case(ir_record_name)}Loader"
                java_code = self._generate_java_loader(class_name, structure_rec, json_filename, package_name)
                self._write_java_source(class_name, java_code, package_name)
                
                generated_classes.append(class_name)

        return generated_classes

    def _find_redefining_record(self, target_name: str, records: Dict) -> Any:
        """Finds the record that has 'redefines': target_name"""
        for rec in records.values():
            if rec.get("redefines") == target_name:
                return rec
        return None

    def _extract_data(self, container_rec: Dict, structure_rec: Dict) -> List[Dict]:
        """
        Parses the raw COBOL VALUE string into structured dictionaries.
        """
        # 1. Get the Raw String
        # In COBOL IR, values might be split across multiple '05 FILLER' children
        raw_string = ""
        if container_rec.get("children"):
            for child in container_rec["children"]:
                 # Basic cleanup of COBOL string literals
                val = child.get("value", "").replace("'", "").strip()
                # Determine padding if necessary (simplified logic)
                raw_string += val
        else:
            raw_string = container_rec.get("value", "").replace("'", "")

        # 2. Get the Layout (The OCCURS clause)
        # Assuming the structure record is the array itself (WS-PROD-ENTRY)
        # or contains the array.
        array_def = structure_rec.get("children", [])[0] # The item that OCCURS
        occur_count = array_def.get("occurs", 1)
        
        # 3. Calculate Item Layout
        fields = array_def.get("children", [])
        # Simplify: Calculate offsets based on PIC length
        item_layout = []
        current_offset = 0
        for f in fields:
            length = self._get_pic_length(f.get("picture", ""))
            item_layout.append({
                "name": self._to_camel_case(f["name"]),
                "start": current_offset,
                "length": length,
                "type": "decimal" if "V" in f.get("picture", "") else "string"
            })
            current_offset += length
            
        total_item_length = current_offset
        
        # 4. Slice the String
        data_rows = []
        for i in range(occur_count):
            start_pos = i * total_item_length # Note: In real COBOL, might be padded to FILLER length
            chunk = raw_string[start_pos : start_pos + total_item_length]
            
            # If we ran out of data, stop
            if len(chunk) < total_item_length:
                break
                
            row = {}
            for field in item_layout:
                raw_val = chunk[field["start"] : field["start"] + field["length"]]
                if field["type"] == "decimal":
                    # Convert "015.00" or "01500" to JSON number
                    row[field["name"]] = float(raw_val.strip()) if raw_val.strip() else 0.0
                else:
                    row[field["name"]] = raw_val.strip()
            data_rows.append(row)
            
        return data_rows

    def _generate_java_loader(self, class_name: str, structure_rec: Dict, json_file: str, package: str) -> str:
        """Generates the Java Singleton Code"""
        
        item_class_name = class_name.replace("Loader", "Item")
        
        # Generate Item class fields from structure_rec
        array_def = structure_rec.get("children", [])[0] if structure_rec.get("children") else {}
        fields = array_def.get("children", [])
        
        item_fields = []
        item_getters = []
        first_field_name = None
        
        for f in fields:
            field_name = self._to_camel_case(f.get("name", ""))
            if not first_field_name:
                first_field_name = field_name
            
            pic = f.get("picture", "").upper()
            java_type = "BigDecimal" if "V" in pic else "String"
            
            capitalized_name = field_name[0].upper() + field_name[1:] if field_name else ""
            
            if java_type == "BigDecimal":
                item_fields.append(f"    private {java_type} {field_name};")
                getter_setter = f"""
    public {java_type} get{capitalized_name}() {{
        return {field_name};
    }}
    
    public void set{capitalized_name}({java_type} {field_name}) {{
        this.{field_name} = {field_name};
    }}"""
                item_getters.append(getter_setter)
            else:
                item_fields.append(f"    private {java_type} {field_name};")
                getter_setter = f"""
    public {java_type} get{capitalized_name}() {{
        return {field_name};
    }}
    
    public void set{capitalized_name}({java_type} {field_name}) {{
        this.{field_name} = {field_name};
    }}"""
                item_getters.append(getter_setter)
        
        # Generate getId() method (use first field as ID)
        id_method = ""
        if first_field_name:
            id_method = f"""
    public String getId() {{
        return {first_field_name};
    }}"""
        
        fields_code = "\n".join(item_fields) if item_fields else "    // No fields defined"
        getters_code = "\n".join(item_getters) if item_getters else ""
        
        # Fix package path for resource
        package_path = package.replace('.', '/')
        structure_name = structure_rec.get('name', 'N/A')
        
        return f"""package {package}.reference;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.stereotype.Service;
import javax.annotation.PostConstruct;
import java.io.InputStream;
import java.math.BigDecimal;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;

/**
 * Auto-generated Reference Data Loader.
 * Lifts static COBOL data ({structure_name}) into a memory cache.
 */
@Service
public class {class_name} {{

    private Map<String, {item_class_name}> cache;

    @PostConstruct
    public void init() {{
        try (InputStream is = getClass().getResourceAsStream("/{package_path}/reference/{json_file}")) {{
            ObjectMapper mapper = new ObjectMapper();
            List<{item_class_name}> items = mapper.readValue(is, new TypeReference<List<{item_class_name}>>() {{}});
            
            // Use first field as the key
            this.cache = items.stream().collect(Collectors.toMap(
                {item_class_name}::getId,
                Function.identity()
            ));
        }} catch (Exception e) {{
            throw new RuntimeException("Failed to load reference data: {json_file}", e);
        }}
    }}

    public {item_class_name} get(String key) {{
        return cache.get(key);
    }}

    public List<{item_class_name}> getAll() {{
        return Collections.unmodifiableList(List.copyOf(cache.values()));
    }}

    // Inner POJO for the data item
    public static class {item_class_name} {{
{fields_code}
{id_method}
{getters_code}
    }}
}}
"""

    # --- Helpers ---
    def _get_pic_length(self, pic: str) -> int:
        # Simplified parser: count Xs and 9s
        # Real impl needs to handle (5), V, etc.
        expanded = pic.upper().replace("V", "").replace(".", "")
        if "(" in expanded:
            # Expand X(5) -> XXXXX
            base = expanded.split("(")[0][-1]
            count = int(expanded.split("(")[1].split(")")[0])
            return count
        return len(expanded)

    def _to_camel_case(self, s: str) -> str:
        parts = s.lower().replace("-", "_").split("_")
        return parts[0] + "".join(p.capitalize() for p in parts[1:])
        
    def _to_pascal_case(self, s: str) -> str:
        return "".join(word.capitalize() for word in s.lower().replace("-", "_").split("_"))
        
    def _to_kebab_case(self, s: str) -> str:
        return s.lower().replace("_", "-")

    def _write_json_resource(self, filename: str, data: List[Dict], package: str):
        """
        Write JSON data file to src/main/resources/{package}/reference/
        """
        # Convert package to directory path
        package_path = package.replace(".", "/")
        resources_dir = self.output_dir / "src" / "main" / "resources" / package_path / "reference"
        resources_dir.mkdir(parents=True, exist_ok=True)
        
        json_path = resources_dir / filename
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        
        return json_path

    def _write_java_source(self, classname: str, code: str, package: str):
        """
        Write Java source file to src/main/java/{package}/reference/
        """
        # Convert package to directory path
        package_path = package.replace(".", "/")
        java_dir = self.output_dir / "src" / "main" / "java" / package_path / "reference"
        java_dir.mkdir(parents=True, exist_ok=True)
        
        java_path = java_dir / f"{classname}.java"
        java_path.write_text(code, encoding='utf-8')
        
        return java_path