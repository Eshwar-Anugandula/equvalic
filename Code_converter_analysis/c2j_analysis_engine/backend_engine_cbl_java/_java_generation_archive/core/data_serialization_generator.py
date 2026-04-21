"""
Data Serialization Generator
----------------------------

Generates DAO classes plus supporting serialization glue so COBOL data layouts
can be interpreted safely inside generated Java projects. The generator reads
the COBOL IR (records + fields) and emits:

* DAO classes per record under `<base_package>.dao`
* Utility metadata (offsets/lengths) honoring REDEFINES and OCCURS
* High level load/serialize helpers that call DataSerializationUtils
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Set
import re
from utils.system_logging import SystemLogger

try:
    # When running as part of the backend package
    from .ir_conversion import extract_precision_and_scale
except ImportError:
    # Fallback for standalone scripts/tests that use absolute imports
    from backend_engine_cbl_java.core.ir_conversion import extract_precision_and_scale

logger = SystemLogger("core.data_serialization_generator")


@dataclass
class FieldLayout:
    name: str
    java_type: str
    offset: int
    length: int
    precision: Optional[int]
    scale: Optional[int]
    usage: Optional[str]
    redefines: Optional[str]
    pic: Optional[str] = None  # Added for type conversion

    @property
    def is_comp3(self) -> bool:
        usage = (self.usage or "").upper()
        return "COMP-3" in usage or "PACKED-DECIMAL" in usage

    @property
    def needs_big_decimal(self) -> bool:
        if self.is_comp3:
            return True
        java_type = self.java_type.lower()
        return "bigdecimal" in java_type


@dataclass
class OccursLayout:
    name: str
    offset: int
    item_length: int
    occurs: int
    item_layout: List[FieldLayout]
    redefines: Optional[str]


class DataSerializationGenerator:
    """Generates DAO classes + serialization helper for COBOL data layouts."""

    def __init__(self, base_package: str, serialization_package_suffix: str = "serialization"):
        self.base_package = base_package or "com.company.cobol"
        self.dao_package = f"{self.base_package}.dao"
        self.serialization_package = f"{self.base_package}.{serialization_package_suffix}"

    # --------------------------------------------------------------------- API
    def generate(self, ir_program: Dict[str, Any], output_dir: Path, blueprint: Dict[str, Any] = None) -> Dict[str, str]:
        """
        Generate DAO classes + serialization utility file.

        Args:
            ir_program: Loaded IR JSON (dict)
            output_dir: Path to src/main/java root
            blueprint: Optional blueprint to check which entities exist (FIX #18)

        Returns:
            Dictionary mapping java-relative paths to generated source code
        """
        generated_files: Dict[str, str] = {}
        records: List[Dict[str, Any]] = (
            ir_program.get("data_model", {}).get("records", [])
        )
        if not records:
            logger.info("DataSerializationGenerator: no records found in IR; skipping DAO generation")
            return generated_files

        # FIX #18: Build set of entity names that exist in blueprint (after merging)
        existing_entities = set()
        if blueprint:
            for entity in blueprint.get("entities", []):
                entity_name = entity.get("name", "")
                mapped_from = entity.get("mapped_from_record", "")
                if entity_name:
                    existing_entities.add(entity_name)
                if mapped_from:
                    existing_entities.add(mapped_from)

        dao_dir = self._package_dir(output_dir, self.dao_package)
        dao_dir.mkdir(parents=True, exist_ok=True)

        for record in records:
            record_name = record.get("name", "")
            
            # FIX #18: Skip DAO generation if entity was removed during merging
            if blueprint and existing_entities:
                sanitized_name = self._sanitize_class_name(record_name)
                if record_name not in existing_entities and sanitized_name not in existing_entities:
                    logger.info(f"Skipping DAO generation for '{record_name}' - entity was merged/removed")
                    continue
            
            # FIX: Use entity name from blueprint instead of COBOL record name for DAO class name
            # This ensures consistency between service imports and DAO file names
            entity_name = self._find_entity_name_for_record(record_name, blueprint)
            
            layout, occurs_blocks, record_length = self._build_layout(record)
            if not layout and not occurs_blocks:
                continue
            code = self._render_record(record, layout, occurs_blocks, record_length, entity_name)
            file_path = dao_dir / f"{self._sanitize_class_name(entity_name)}Dao.java"
            file_path.write_text(code, encoding="utf-8")
            generated_files[str(file_path)] = code
            logger.debug(f"Generated DAO class {file_path}")

        # Generate shared utils helper
        utils_dir = self._package_dir(output_dir, self.serialization_package)
        utils_dir.mkdir(parents=True, exist_ok=True)
        utils_code = self._render_utils_class()
        utils_path = utils_dir / "DataSerializationUtils.java"
        if not utils_path.exists():
            utils_path.write_text(utils_code, encoding="utf-8")
            generated_files[str(utils_path)] = utils_code
        else:
            # overwrite to ensure latest helpers (safe because deterministic)
            utils_path.write_text(utils_code, encoding="utf-8")
            generated_files[str(utils_path)] = utils_code

        return generated_files

    # --------------------------------------------------------------- Generators
    def _render_record(
        self,
        record: Dict[str, Any],
        layout: List[FieldLayout],
        occurs_blocks: List[OccursLayout],
        record_length: int,
        entity_name: str = None
    ) -> str:
        # Use entity_name if provided, otherwise fall back to record name
        name_to_use = entity_name if entity_name else record['name']
        class_name = f"{self._sanitize_class_name(name_to_use)}Dao"
        domain_class_name = self._sanitize_class_name(name_to_use)
        package_line = f"package {self.dao_package};"

        imports = [
            "import java.math.BigDecimal;",
            "import java.util.Objects;",
            "import java.util.ArrayList;",
            "import java.util.List;",
            "import java.util.Iterator;",
            "import org.springframework.stereotype.Repository;",
            f"import {self.serialization_package}.DataSerializationUtils;",
            f"import {self.base_package}.domain.{domain_class_name};",
        ]
        
        # DAO DOMAIN SEPARATION FIX: Use Domain object as context, not direct fields
        body_lines: List[str] = []
        body_lines.append(f"    // Domain vs DAO Separation: DAO owns and loads working-storage")
        body_lines.append(f"    private final {domain_class_name} context = new {domain_class_name}();")
        body_lines.append("")

        inner_classes: List[str] = []
        for occurs in occurs_blocks:
            item_class = f"{self._sanitize_class_name(occurs.name)}Item"
            inner_classes.append(self._render_inner_item_class(item_class, occurs.item_layout))
        
        # File Reading Support Fields
        body_lines.append("    // File Reading Support Fields")
        body_lines.append("    private List<byte[]> recordBuffer;")
        body_lines.append("    private Iterator<byte[]> recordIterator;")

        load_method = self._render_load_method(layout, occurs_blocks)
        serialize_method = self._render_serialize_method(layout, occurs_blocks, record_length)

        # MANDATORY METHOD SIGNATURE ENFORCEMENT
        # getContext() method signature is NON-OPTIONAL
        get_context_method = f'''    /**
     * MANDATORY DAO METHOD: Return the domain object context.
     * Method signature: {domain_class_name} getContext()
     * This signature is NON-OPTIONAL per DAO/Domain separation pattern.
     * 
     * DAOs must NEVER be returned as data - always return the Domain context.
     */
    public {domain_class_name} getContext() {{
        return context;
    }}'''

        layout_comment = "\n".join(
            [
                "    // COBOL Layout Metadata:",
                *[
                    f"    // - {f.name} @ offset {f.offset} len {f.length} usage={f.usage or 'DISPLAY'}"
                    + (f" redefines {f.redefines}" if f.redefines else "")
                    for f in layout
                ],
            ]
        )

        # MANDATORY METHOD SIGNATURE ENFORCEMENT
        # These method signatures are NON-OPTIONAL and MUST be present
        load_from_bytes_method = f'''    /**
     * MANDATORY DAO METHOD: Load data from COBOL byte array.
     * Method signature: void loadFromBytes(byte[] cobolBytes)
     * This signature is NON-OPTIONAL per DAO/Domain separation pattern.
     */
    public void loadFromBytes(byte[] cobolBytes) {{
        Objects.requireNonNull(cobolBytes, "cobolBytes cannot be null");
{load_method}
    }}'''
        
        to_cobol_bytes_method = f'''    /**
     * Serialize domain object back to COBOL byte array.
     */
    public byte[] toCobolBytes() {{
{serialize_method}
    }}'''
        
        return "\n".join(
            [
                package_line,
                "",
                *imports,
                "",
                "@Repository",
                f"public class {class_name} {{",
                layout_comment,
                "",
                "\n".join(body_lines),
                "",
                load_from_bytes_method,
                "",
                to_cobol_bytes_method,
                "",
                get_context_method,
                "",
                self._render_file_reading_methods(record),
                "",
                *inner_classes,
                "}",
            ]
        )

    def _render_load_method(self, layout: List[FieldLayout], occurs_blocks: List[OccursLayout]) -> str:
        statements: List[str] = []
        # DAO DOMAIN SEPARATION FIX: Populate context Domain object, not DAO fields
        statements.extend(self._render_load_block(layout, target_prefix="context."))

        for occurs in occurs_blocks:
            item_class = f"{self._sanitize_class_name(occurs.name)}Item"
            list_name = self._camel_case(occurs.name, lower=True)
            if not list_name.endswith("s"):
                list_name = f"{list_name}s"
            statements.append(f"        List<{item_class}> {list_name} = new ArrayList<>();")
            statements.append(f"        for (int i = 0; i < {occurs.occurs}; i++) {{")
            statements.append(
                f"            byte[] itemSlice = DataSerializationUtils.slice(cobolBytes, {occurs.offset} + i * {occurs.item_length}, {occurs.item_length});"
            )
            statements.append(f"            {item_class} item = new {item_class}();")
            statements.extend(
                ["            " + line for line in self._render_load_block(occurs.item_layout, target_prefix="item.")]
            )
            statements.append(f"            {list_name}.add(item);")
            statements.append("        }")
            # Set the list on the context Domain object
            method_name = self._camel_case(list_name, lower=False)
            statements.append(f"        context.set{method_name}({list_name});")
        return "\n".join(statements)

    def _render_serialize_method(
        self,
        layout: List[FieldLayout],
        occurs_blocks: List[OccursLayout],
        record_length: int
    ) -> str:
        statements = ["        byte[] buffer = new byte[%s];" % record_length]

        # DAO DOMAIN SEPARATION FIX: Read from context Domain object, not DAO fields
        statements.extend(self._render_serialize_block(layout, source_prefix="context.", buffer_var="buffer"))

        for occurs in occurs_blocks:
            item_class = f"{self._sanitize_class_name(occurs.name)}Item"
            list_name = self._camel_case(occurs.name, lower=True)
            if not list_name.endswith("s"):
                list_name = f"{list_name}s"
            method_name = self._camel_case(list_name, lower=False)
            statements.append(f"        List<{item_class}> {list_name} = context.get{method_name}();")
            statements.append(f"        for (int i = 0; i < {occurs.occurs}; i++) {{")
            statements.append(f"            {item_class} item = ({list_name} != null && i < {list_name}.size()) ? {list_name}.get(i) : null;")
            statements.append(f"            byte[] itemBuffer = new byte[{occurs.item_length}];")
            statements.append(f"            if (item != null) {{")
            statements.extend(
                ["                " + line for line in self._render_serialize_block(occurs.item_layout, source_prefix="item.", buffer_var="itemBuffer")]
            )
            statements.append("            }")
            statements.append(
                f"            System.arraycopy(itemBuffer, 0, buffer, {occurs.offset} + i * {occurs.item_length}, Math.min({occurs.item_length}, itemBuffer.length));"
            )
            statements.append("        }")

        statements.append("        return buffer;")
        return "\n".join(statements)

    def _render_getter_setter(self, field: FieldLayout) -> str:
        """
        Generate explicit getter and setter methods.
        
        NO HIDDEN DEPENDENCIES:
        - No Lombok annotations
        - No reflection
        - All methods explicitly defined
        """
        camel = self._camel_case(field.name, lower=True)
        method_name = self._camel_case(field.name, lower=False)
        
        # Use 'is' prefix for boolean getters
        getter_prefix = "is" if field.java_type.lower() == "boolean" else "get"
        
        return "\n".join(
            [
                f"    /**",
                f"     * Explicit getter for {field.name} field.",
                f"     * No hidden dependencies - explicitly defined.",
                f"     */",
                f"    public {field.java_type} {getter_prefix}{method_name}() {{",
                f"        return {camel};",
                "    }",
                "",
                f"    /**",
                f"     * Explicit setter for {field.name} field.",
                f"     * No hidden dependencies - explicitly defined.",
                f"     */",
                f"    public void set{method_name}({field.java_type} {camel}) {{",
                f"        this.{camel} = {camel};",
                "    }",
            ]
        )

    def _render_occurs_getter_setter(self, occurs: OccursLayout) -> str:
        list_name = self._camel_case(occurs.name, lower=True)
        if not list_name.endswith("s"):
            list_name = f"{list_name}s"
        item_class = f"{self._sanitize_class_name(occurs.name)}Item"
        method_name = self._camel_case(list_name, lower=False)
        return "\n".join(
            [
                f"    public List<{item_class}> get{method_name}() {{",
                f"        return {list_name};",
                "    }",
                "",
                f"    public void set{method_name}(List<{item_class}> {list_name}) {{",
                f"        this.{list_name} = {list_name};",
                "    }",
            ]
        )

    def _render_inner_item_class(self, class_name: str, layout: List[FieldLayout]) -> str:
        fields = "\n".join([f"        private {fld.java_type} {self._camel_case(fld.name, lower=True)};" for fld in layout])
        getters = "\n\n".join(
            [
                f"        public {fld.java_type} get{self._camel_case(fld.name, lower=False)}() {{\n"
                f"            return {self._camel_case(fld.name, lower=True)};\n"
                f"        }}\n\n"
                f"        public void set{self._camel_case(fld.name, lower=False)}({fld.java_type} {self._camel_case(fld.name, lower=True)}) {{\n"
                f"            this.{self._camel_case(fld.name, lower=True)} = {self._camel_case(fld.name, lower=True)};\n"
                f"        }}\n"
            ]
            for fld in layout
        )
        return "\n".join(
            [
                f"    public static class {class_name} {{",
                fields,
                "",
                getters,
                "    }",
            ]
        )

    def _render_load_block(self, layout: List[FieldLayout], target_prefix: str) -> List[str]:
        stmts: List[str] = []
        for field in layout:
            camel = self._camel_case(field.name, lower=True)
            method_name = self._camel_case(field.name, lower=False)
            start = field.offset
            stmts.append(
                f"byte[] {camel}Slice = DataSerializationUtils.slice(cobolBytes, {start}, {field.length});"
            )
            if field.is_comp3:
                precision = field.precision or field.length * 2
                scale = field.scale or 0
                # FIX #11: Use setter instead of direct field access
                stmts.append(
                    f"BigDecimal {camel}Value = DataSerializationUtils.unpackComp3({camel}Slice, {precision}, {scale});"
                )
                # TYPE CONVERSION: Convert BigDecimal to domain type if needed
                conversion_code = self._get_dao_to_domain_conversion(field, f"{camel}Value")
                stmts.append(
                    f"{target_prefix}set{method_name}({conversion_code});"
                )
            elif field.needs_big_decimal:
                scale = field.scale or 0
                stmts.append(
                    f"String {camel}Raw = DataSerializationUtils.ebcdicToAscii({camel}Slice).trim();"
                )
                # FIX #11: Use setter instead of direct field access
                stmts.append(
                    f"BigDecimal {camel}Value = DataSerializationUtils.parseDisplayNumeric({camel}Raw, {scale});"
                )
                # TYPE CONVERSION: Convert BigDecimal to domain type if needed
                conversion_code = self._get_dao_to_domain_conversion(field, f"{camel}Value")
                stmts.append(
                    f"{target_prefix}set{method_name}({conversion_code});"
                )
            else:
                # FIX #11: Use setter instead of direct field access
                stmts.append(
                    f"String {camel}Value = DataSerializationUtils.ebcdicToAscii({camel}Slice).trim();"
                )
                stmts.append(
                    f"{target_prefix}set{method_name}({camel}Value);"
                )
        return [("        " + s) for s in stmts]

    def _render_serialize_block(self, layout: List[FieldLayout], source_prefix: str, buffer_var: str) -> List[str]:
        stmts: List[str] = []
        for field in layout:
            camel = self._camel_case(field.name, lower=True)
            method_name = self._camel_case(field.name, lower=False)
            start = field.offset
            if field.is_comp3:
                precision = field.precision or field.length * 2
                scale = field.scale or 0
                # FIX #11: Use getter instead of direct field access
                # TYPE CONVERSION: Convert domain type to BigDecimal if needed
                getter_code = f"{source_prefix}get{method_name}()"
                conversion_code = self._get_domain_to_dao_conversion(field, getter_code)
                stmts.append(
                    f"BigDecimal {camel}Value = {conversion_code};"
                )
                stmts.append(
                    f"byte[] {camel}Packed = DataSerializationUtils.packComp3({camel}Value, {precision}, {scale});"
                )
                stmts.append(
                    f"System.arraycopy({camel}Packed, 0, {buffer_var}, {start}, Math.min({field.length}, {camel}Packed.length));"
                )
            elif field.needs_big_decimal:
                scale = field.scale or 0
                # FIX #11: Use getter instead of direct field access
                # TYPE CONVERSION: Convert domain type to BigDecimal if needed
                getter_code = f"{source_prefix}get{method_name}()"
                conversion_code = self._get_domain_to_dao_conversion(field, getter_code)
                stmts.append(
                    f"BigDecimal {camel}Value = {conversion_code};"
                )
                stmts.append(
                    f"String {camel}Text = DataSerializationUtils.formatDisplayNumeric({camel}Value, {field.length}, {scale});"
                )
                stmts.append(
                    f"byte[] {camel}Bytes = DataSerializationUtils.asciiToEbcdic({camel}Text);"
                )
                stmts.append(
                    f"System.arraycopy({camel}Bytes, 0, {buffer_var}, {start}, Math.min({field.length}, {camel}Bytes.length));"
                )
            else:
                # FIX #11: Use getter instead of direct field access
                stmts.append(
                    f"String {camel}Value = {source_prefix}get{method_name}();"
                )
                stmts.append(
                    f"byte[] {camel}Bytes = DataSerializationUtils.asciiToEbcdic(DataSerializationUtils.padRight({camel}Value, {field.length}));"
                )
                stmts.append(
                    f"System.arraycopy({camel}Bytes, 0, {buffer_var}, {start}, Math.min({field.length}, {camel}Bytes.length));"
                )
        return ["        " + s for s in stmts]

    def _render_utils_class(self) -> str:
        package_line = f"package {self.serialization_package};"
        return "\n".join(
            [
                package_line,
                "",
                "import java.math.BigDecimal;",
                "import java.math.RoundingMode;",
                "import java.nio.charset.Charset;",
                "",
                "public final class DataSerializationUtils {",
                "    private static final Charset EBCDIC = Charset.forName(\"Cp1047\");",
                "",
                "    private DataSerializationUtils() {}",
                "",
                "    public static byte[] slice(byte[] data, int offset, int length) {",
                "        if (data == null) {",
                "            return new byte[length];",
                "        }",
                "        int safeOffset = Math.max(0, offset);",
                "        int safeEnd = Math.min(data.length, safeOffset + length);",
                "        byte[] slice = new byte[length];",
                "        System.arraycopy(data, safeOffset, slice, 0, Math.max(0, safeEnd - safeOffset));",
                "        return slice;",
                "    }",
                "",
                "    public static String ebcdicToAscii(byte[] ebcdicBytes) {",
                "        return new String(ebcdicBytes, EBCDIC);",
                "    }",
                "",
                "    public static byte[] asciiToEbcdic(String ascii) {",
                "        return ascii == null ? new byte[0] : ascii.getBytes(EBCDIC);",
                "    }",
                "",
                "    public static String padRight(String value, int length) {",
                "        String safe = value == null ? \"\" : value;",
                "        if (safe.length() >= length) {",
                "            return safe.substring(0, length);",
                "        }",
                "        StringBuilder builder = new StringBuilder(length);",
                "        builder.append(safe);",
                "        while (builder.length() < length) {",
                "            builder.append(' ');",
                "        }",
                "        return builder.toString();",
                "    }",
                "",
                "    public static BigDecimal parseDisplayNumeric(String raw, int scale) {",
                "        if (raw == null || raw.isBlank()) {",
                "            return BigDecimal.ZERO.setScale(scale, RoundingMode.HALF_UP);",
                "        }",
                "        String sanitized = raw.replace('+', ' ').trim();",
                "        if (sanitized.isEmpty()) {",
                "            return BigDecimal.ZERO.setScale(scale, RoundingMode.HALF_UP);",
                "        }",
                "        BigDecimal value = new BigDecimal(sanitized);",
                "        return value.setScale(scale, RoundingMode.HALF_UP);",
                "    }",
                "",
                "    public static String formatDisplayNumeric(BigDecimal value, int length, int scale) {",
                "        BigDecimal safe = value == null ? BigDecimal.ZERO : value;",
                "        BigDecimal scaled = safe.setScale(scale, RoundingMode.HALF_UP);",
                "        String digits = scaled.abs().movePointRight(scale).toPlainString();",
                "        if (digits.length() > length) {",
                "            digits = digits.substring(digits.length() - length);",
                "        }",
                "        while (digits.length() < length) {",
                "            digits = \"0\" + digits;",
                "        }",
                "        return digits;",
                "    }",
                "",
                "    public static BigDecimal unpackComp3(byte[] packed, int precision, int scale) {",
                "        if (packed == null || packed.length == 0) {",
                "            return BigDecimal.ZERO.setScale(scale, RoundingMode.HALF_UP);",
                "        }",
                "        StringBuilder digits = new StringBuilder();",
                "        for (int i = 0; i < packed.length; i++) {",
                "            int high = (packed[i] & 0xF0) >>> 4;",
                "            int low = packed[i] & 0x0F;",
                "            if (i < packed.length - 1) {",
                "                digits.append(high);",
                "                digits.append(low);",
                "            } else {",
                "                digits.append(high);",
                "                char signNibble = Character.forDigit(low, 16);",
                "                boolean negative = signNibble == 'd' || signNibble == 'D' || signNibble == 'b' || signNibble == 'B';",
                "                BigDecimal value = new BigDecimal(digits.toString());",
                "                value = value.movePointLeft(scale);",
                "                return negative ? value.negate() : value;",
                "            }",
                "        }",
                "        BigDecimal value = new BigDecimal(digits.toString());",
                "        value = value.movePointLeft(scale);",
                "        return value;",
                "    }",
                "",
                "    public static byte[] packComp3(BigDecimal value, int precision, int scale) {",
                "        BigDecimal safe = value == null ? BigDecimal.ZERO : value;",
                "        BigDecimal scaled = safe.setScale(scale, RoundingMode.HALF_UP);",
                "        String digits = scaled.abs().movePointRight(scale).toPlainString();",
                "        if (digits.length() < precision) {",
                "            digits = \"0\".repeat(precision - digits.length()) + digits;",
                "        } else if (digits.length() > precision) {",
                "            digits = digits.substring(digits.length() - precision);",
                "        }",
                "        boolean negative = scaled.signum() < 0;",
                "        int byteLen = comp3Length(precision);",
                "        byte[] result = new byte[byteLen];",
                "        int digitIndex = digits.length() - 1;",
                "        for (int i = byteLen - 1; i >= 0; i--) {",
                "            int low = digitIndex >= 0 ? Character.digit(digits.charAt(digitIndex--), 10) : 0;",
                "            int high = digitIndex >= 0 ? Character.digit(digits.charAt(digitIndex--), 10) : 0;",
                "            int valueByte = (high << 4) | low;",
                "            if (i == byteLen - 1) {",
                "                valueByte = (high << 4) | (negative ? 0x0D : 0x0C);",
                "            }",
                "            result[i] = (byte) valueByte;",
                "        }",
                "        return result;",
                "    }",
                "",
                "    public static int comp3Length(int precision) {",
                "        return (precision + 2) / 2;",
                "    }",
                "",
                "    /**",
                "     * Parse Julian date (CYYDDD format) to LocalDate",
                "     * Format: CYYDDD where C=century (0=1900s, 1=2000s, 2=2100s), YY=year, DDD=day of year",
                "     * Example: 2025359 = December 25, 2025 (359th day of 2025)",
                "     */",
                "    public static java.time.LocalDate parseJulianDate(String julianStr) {",
                "        if (julianStr == null || julianStr.trim().isEmpty()) {",
                "            return null;",
                "        }",
                "        String trimmed = julianStr.trim();",
                "        if (trimmed.length() != 7) {",
                "            throw new IllegalArgumentException(\"Julian date must be 7 digits (CYYDDD), got: \" + trimmed);",
                "        }",
                "        int century = Integer.parseInt(trimmed.substring(0, 1));",
                "        int yearInCentury = Integer.parseInt(trimmed.substring(1, 3));",
                "        int dayOfYear = Integer.parseInt(trimmed.substring(3, 7));",
                "        int fullYear = (century * 100) + 1900 + yearInCentury;",
                "        return java.time.LocalDate.ofYearDay(fullYear, dayOfYear);",
                "    }",
                "",
                "    /**",
                "     * Format LocalDate to Julian date (CYYDDD format)",
                "     */",
                "    public static String formatJulianDate(java.time.LocalDate date) {",
                "        if (date == null) {",
                "            return \"0000000\";",
                "        }",
                "        int year = date.getYear();",
                "        int century = (year - 1900) / 100;",
                "        int yearInCentury = (year - 1900) % 100;",
                "        int dayOfYear = date.getDayOfYear();",
                "        return String.format(\"%d%02d%03d\", century, yearInCentury, dayOfYear);",
                "    }",
                "}",
            ]
        )

    # --------------------------------------------------------------- Layout API
    def _build_layout(self, record: Dict[str, Any]) -> Tuple[List[FieldLayout], List[OccursLayout], int]:
        """
        Build flat field layout plus occurs blocks (recursive arrays).
        Returns (flat_fields, occurs_blocks, total_length)
        """
        fields = record.get("fields", [])
        layout: List[FieldLayout] = []
        occurs_blocks: List[OccursLayout] = []
        offsets: Dict[str, FieldLayout] = {}
        current_offset = 0
        
        # FIX #12: Track seen field names to avoid duplicates
        seen_fields: Set[str] = set()

        for field in fields:
            field_name = field.get("name")
            
            # FIX #12: Skip duplicate fields
            if field_name in seen_fields:
                continue
            seen_fields.add(field_name)
            
            occurs = field.get("occurs") or 0
            has_children = bool(field.get("children"))
            length, precision, scale = self._derive_lengths(field)
            redefines = (field.get("metadata") or {}).get("redefines")

            if occurs and occurs > 1 and has_children:
                # Build item layout for the occurs element
                item_layout, _, item_length = self._build_child_layout(field.get("children", []))
                start = offsets[redefines].offset if redefines and redefines in offsets else current_offset
                occurs_blocks.append(
                    OccursLayout(
                        name=field["name"],
                        offset=start,
                        item_length=item_length,
                        occurs=occurs,
                        item_layout=item_layout,
                        redefines=redefines,
                    )
                )
                if not redefines:
                    current_offset = start + (item_length * occurs)
                continue

            if not length:
                continue

            if redefines and redefines in offsets:
                start = offsets[redefines].offset
            else:
                start = current_offset

            java_type = self._infer_java_type(field)
            fl = FieldLayout(
                name=field["name"],
                java_type=java_type,
                offset=start,
                length=length,
                precision=precision,
                scale=scale,
                usage=field.get("usage"),
                redefines=redefines,
                pic=field.get("pic"),  # Added for type conversion
            )
            layout.append(fl)
            offsets[field["name"]] = fl
            if not redefines:
                current_offset = start + length

        total_len_candidates = [f.offset + f.length for f in layout] + [
            occ.offset + occ.item_length * occ.occurs for occ in occurs_blocks
        ]
        total_length = max(total_len_candidates) if total_len_candidates else 0
        return layout, occurs_blocks, total_length

    def _build_child_layout(self, children: List[Dict[str, Any]]) -> Tuple[List[FieldLayout], List[OccursLayout], int]:
        layout: List[FieldLayout] = []
        occurs_blocks: List[OccursLayout] = []
        offsets: Dict[str, FieldLayout] = {}
        current_offset = 0
        for child in children:
            occurs = child.get("occurs") or 0
            has_children = bool(child.get("children"))
            length, precision, scale = self._derive_lengths(child)
            redefines = (child.get("metadata") or {}).get("redefines")

            if occurs and occurs > 1 and has_children:
                item_layout, _, item_length = self._build_child_layout(child.get("children", []))
                start = offsets[redefines].offset if redefines and redefines in offsets else current_offset
                occurs_blocks.append(
                    OccursLayout(
                        name=child["name"],
                        offset=start,
                        item_length=item_length,
                        occurs=occurs,
                        item_layout=item_layout,
                        redefines=redefines,
                    )
                )
                if not redefines:
                    current_offset = start + (item_length * occurs)
                continue

            if not length:
                continue
            if redefines and redefines in offsets:
                start = offsets[redefines].offset
            else:
                start = current_offset

            java_type = self._infer_java_type(child)
            fl = FieldLayout(
                name=child["name"],
                java_type=java_type,
                offset=start,
                length=length,
                precision=precision,
                scale=scale,
                usage=child.get("usage"),
                redefines=redefines,
                pic=child.get("pic"),  # Added for type conversion
            )
            layout.append(fl)
            offsets[child["name"]] = fl
            if not redefines:
                current_offset = start + length

        total_len_candidates = [f.offset + f.length for f in layout] + [
            occ.offset + occ.item_length * occ.occurs for occ in occurs_blocks
        ]
        total_length = max(total_len_candidates) if total_len_candidates else 0
        return layout, occurs_blocks, total_length

    def _derive_lengths(self, field: Dict[str, Any]) -> Tuple[int, Optional[int], Optional[int]]:
        pic = (field.get("pic") or "").upper()
        precision = field.get("precision")
        scale = field.get("scale")
        if not precision or scale is None:
            precision_pic, scale_pic = extract_precision_and_scale(field.get("pic"))
            precision = precision or precision_pic
            scale = scale if scale is not None else scale_pic
        usage = (field.get("usage") or "").upper()
        if "COMP-3" in usage or "PACKED-DECIMAL" in usage:
            digits = precision or self._count_digits(pic)
            byte_len = (digits + 2) // 2 if digits else 1
            return byte_len, digits, scale or 0
        # display data measured in bytes = digits or chars
        length = self._count_display_length(pic)
        if length == 0:
            length = max(1, field.get("level", 1))
        return length, precision, scale

    # -------------------------------------------------------------- Type helper
    def _infer_java_type(self, field: Dict[str, Any]) -> str:
        usage = (field.get("usage") or "").upper()
        field_type = (field.get("type") or "").upper()
        pic = (field.get("pic") or "").upper()
        
        # FIX #14: Check for editing characters in PIC clause
        # Editing characters indicate display/output fields, not computational
        # Common editing characters: Z (zero suppression), * (check protection),
        # $ (currency), + - (sign), CR DB (credit/debit), comma, period (when not V)
        editing_chars = ['Z', '*', '$', '+', '-', 'CR', 'DB', ',', '.']
        has_editing = any(char in pic for char in editing_chars if char in pic and 'PIC' in pic)
        
        # If has editing characters, it's a display field → String
        if has_editing:
            return "String"
        
        # Otherwise, check for computational types
        if "COMP-3" in usage or "COMP" in usage or "DECIMAL" in field_type or "INTEGER" in field_type:
            return "BigDecimal"
        if pic.startswith("9"):
            return "BigDecimal"
        return "String"
    
    # -------------------------------------------------------------- Type Conversion Helpers (NEW)
    def _get_dao_to_domain_conversion(self, field: FieldLayout, value_var: str) -> str:
        """
        Get conversion code from DAO type (BigDecimal) to Domain type (Integer/Long/etc.)
        
        Args:
            field: FieldLayout with field information
            value_var: Variable name containing the BigDecimal value
            
        Returns:
            Conversion code string (e.g., "value.intValue()" or just "value")
        """
        try:
            from core.type_mapper import TypeMapper, CobolField
            
            # Create CobolField from FieldLayout
            pic = getattr(field, 'pic', '') or ''
            cobol_field = CobolField(
                name=field.name,
                pic_clause=pic,
                length=field.length,
                decimals=field.scale or 0,
                usage="COMP-3" if field.is_comp3 else (field.usage if hasattr(field, 'usage') else None)
            )
            
            # Get type mapping
            mapper = TypeMapper()
            mapping = mapper.get_type_mapping(cobol_field)
            
            # If domain type is different from DAO type, add conversion
            if mapping.domain_type != mapping.dao_type:
                # Use null-safe conversion
                return mapping.dao_to_domain_null_safe.replace("{value}", value_var)
            else:
                return value_var
                
        except Exception as e:
            # Fallback: no conversion
            logger.debug(f"TypeMapper conversion failed for {field.name}: {e}")
            return value_var
    
    def _get_domain_to_dao_conversion(self, field: FieldLayout, value_var: str) -> str:
        """
        Get conversion code from Domain type (Integer/Long) to DAO type (BigDecimal)
        
        Args:
            field: FieldLayout with field information
            value_var: Variable name containing the domain value
            
        Returns:
            Conversion code string (e.g., "BigDecimal.valueOf(value)" or just "value")
        """
        try:
            from core.type_mapper import TypeMapper, CobolField
            
            # Create CobolField from FieldLayout
            pic = getattr(field, 'pic', '') or ''
            cobol_field = CobolField(
                name=field.name,
                pic_clause=pic,
                length=field.length,
                decimals=field.scale or 0,
                usage="COMP-3" if field.is_comp3 else (field.usage if hasattr(field, 'usage') else None)
            )
            
            # Get type mapping
            mapper = TypeMapper()
            mapping = mapper.get_type_mapping(cobol_field)
            
            # If domain type is different from DAO type, add conversion
            if mapping.domain_type != mapping.dao_type:
                # Use null-safe conversion
                return mapping.domain_to_dao_null_safe.replace("{value}", value_var)
            else:
                return value_var
                
        except Exception as e:
            # Fallback: no conversion
            logger.debug(f"TypeMapper conversion failed for {field.name}: {e}")
            return value_var

    # -------------------------------------------------------------- Math helper
    def _count_digits(self, pic: str) -> int:
        if not pic:
            return 0
        digits = 0
        for match in re.finditer(r'9\((\d+)\)', pic):
            digits += int(match.group(1))
        digits += pic.count("9") - len(re.findall(r'9\(\d+\)', pic))
        return digits

    def _count_display_length(self, pic: str) -> int:
        if not pic:
            return 0
        pic = pic.replace(" ", "")
        length = 0
        for match in re.finditer(r'[XAB]\((\d+)\)', pic):
            length += int(match.group(1))
        for match in re.finditer(r'9\((\d+)\)', pic):
            length += int(match.group(1))
        # individual characters
        length += sum(pic.count(ch) for ch in ("X", "A", "B", "9"))
        return length

    # --------------------------------------------------------------- Util funcs
    def _find_entity_name_for_record(self, record_name: str, blueprint: Dict[str, Any] = None) -> str:
        """
        Find the entity name from blueprint that maps to the given COBOL record name.
        This ensures DAO class names match the entity names used in services.
        
        Args:
            record_name: COBOL record name (e.g., "WS-TEMPS-VARS")
            blueprint: Blueprint JSON containing entity mappings
            
        Returns:
            Entity name if found in blueprint, otherwise the record name
        """
        if not blueprint:
            return record_name
            
        entities = blueprint.get("entities", [])
        for entity in entities:
            mapped_from = entity.get("mapped_from_record", "")
            # Check if this entity maps from the given record
            if mapped_from == record_name:
                return entity.get("name", record_name)
        
        # Fallback: return the record name if no mapping found
        return record_name
    
    def _sanitize_class_name(self, name: str) -> str:
        # If name is already in PascalCase (starts with uppercase, has mixed case), keep it as-is
        if name and name[0].isupper() and any(c.isupper() for c in name[1:]) and any(c.islower() for c in name):
            return name
        
        # Otherwise, sanitize by splitting on delimiters
        tokens = re.split(r'[-_\s]', name)
        cleaned = "".join(token.capitalize() for token in tokens if token)
        return cleaned or "CobolRecord"

    def _camel_case(self, name: str, lower: bool = False) -> str:
        cleaned = self._sanitize_class_name(name)
        if lower and cleaned:
            return cleaned[0].lower() + cleaned[1:]
        return cleaned

    def _package_dir(self, output_dir: Path, package: str) -> Path:
        return output_dir / Path(package.replace(".", "/"))
    
    def _render_file_reading_methods(self, record: Dict[str, Any]) -> str:
        """
        Fix 3: Standard DAO Methods (Generic)
        
        Adds hasNext() and next() methods for file reading patterns.
        These are commonly needed when services read records sequentially.
        """
        record_type_name = self._sanitize_class_name(record.get("name", "Record"))
        
        return f"""    // File Reading Support Methods (for sequential record processing)
    /**
     * Initialize record iterator from a list of byte arrays.
     * Call this before using hasNext()/next() for sequential reading.
     */
    public void initializeIterator(List<byte[]> records) {{
        this.recordBuffer = records != null ? new ArrayList<>(records) : new ArrayList<>();
        this.recordIterator = this.recordBuffer.iterator();
    }}
    
    /**
     * Check if there are more records to read.
     * Returns true if iterator has been initialized and has more elements.
     */
    public boolean hasNext() {{
        return recordIterator != null && recordIterator.hasNext();
    }}
    
    /**
     * Get the next record as byte array.
     * Loads the record into this DAO and returns the byte array.
     * Returns null if no more records.
     */
    public byte[] next() {{
        if (recordIterator == null || !recordIterator.hasNext()) {{
            return null;
        }}
        byte[] nextRecord = recordIterator.next();
        if (nextRecord != null) {{
            loadFromBytes(nextRecord);
        }}
        return nextRecord;
    }}
    
    /**
     * Read next record from a file input stream (if file-based).
     * This is a placeholder - implement based on actual file reading requirements.
     */
    public byte[] readNextRecord() {{
        // TODO: Implement file reading logic based on COBOL file structure
        // This should read the next record from the input file
        // For now, returns null to indicate end of file
        return null;
    }}"""


