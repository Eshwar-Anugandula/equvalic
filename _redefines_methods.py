    def _generate_redefines_classes(self, file_section_entities: list):
        """Generate Java wrapper classes for COBOL REDEFINES constructs.

        Consumes ``redefines_interpretations`` from IR fields when available.
        For each field/record with a ``redefines_target``:
        - If ``redefines_interpretations`` is non-empty, generate a typed
          wrapper class with one getter/setter pair per interpretation entry
          using ``byte[]`` as the internal primary memory representation.
        - If ``redefines_interpretations`` is empty but ``redefines_target``
          is set, generate a ``getRawBytes()`` fallback accessor with a
          WARNING log.
        Falls back to the legacy ``RedefinesCodeGenerator`` path when no
        IR-level interpretations are found.
        """
        try:
            redefines_cfg = self.config.get('generation', {}).get('redefines_handling', {})
            if not redefines_cfg.get('enabled', True):
                logger.info("  [REDEFINES] Generation disabled by config")
                return

            entity_package = f"{self.config['project']['group_id']}.shared.model"

            # ------------------------------------------------------------------
            # NEW path: consume redefines_interpretations from enriched IR
            # ------------------------------------------------------------------
            ir_wrapper_count = 0
            legacy_records = []  # records without interpretations → legacy path

            for program_name, ir_data in self.ir_files.items():
                for section_key in ['working_storage', 'file_section']:
                    records = ir_data.get('data_division', {}).get(section_key, [])
                    for record in records:
                        if not isinstance(record, dict):
                            continue
                        # Collect REDEFINES fields from this record and children
                        count, legacy = self._collect_redefines_fields(
                            record, program_name, entity_package,
                        )
                        ir_wrapper_count += count
                        legacy_records.extend(legacy)

            if ir_wrapper_count:
                logger.info(
                    f"  [REDEFINES] Generated {ir_wrapper_count} IR-based wrapper class(es)"
                )

            # ------------------------------------------------------------------
            # LEGACY path: fall back to RedefinesCodeGenerator for records that
            # lack redefines_interpretations entirely.
            # ------------------------------------------------------------------
            if legacy_records:
                self._generate_redefines_classes_legacy(legacy_records, entity_package)

        except Exception as e:
            logger.warning(f"  [REDEFINES] Generation skipped: {e}")

    # ------------------------------------------------------------------
    # REDEFINES helper: collect fields with redefines from a node tree
    # ------------------------------------------------------------------

    def _collect_redefines_fields(
        self,
        node: dict,
        program_name: str,
        entity_package: str,
    ) -> tuple:
        """Walk a record/field node and its children, generating wrappers for
        any node that has ``redefines_target`` set.

        Returns ``(ir_wrapper_count, legacy_records)`` tuple.
        """
        ir_wrapper_count = 0
        legacy_records = []

        redefines_target = node.get('redefines_target') or node.get('redefines')
        if redefines_target:
            interpretations = node.get('redefines_interpretations', [])

            if interpretations:
                wrapper_code = self._generate_redefines_wrapper_class(
                    node, redefines_target, interpretations, entity_package,
                )
                if wrapper_code:
                    class_name = self._to_interpretation_pascal_case(
                        node.get('name', 'Unknown')
                    ) + "Redefines"
                    self.writer.write_java_class(
                        entity_package, class_name, wrapper_code,
                        module='shared-module',
                    )
                    ir_wrapper_count += 1
            elif redefines_target:
                fallback_code = self._generate_redefines_fallback_class(
                    node, redefines_target, entity_package,
                )
                if fallback_code:
                    class_name = self._to_interpretation_pascal_case(
                        node.get('name', 'Unknown')
                    ) + "Redefines"
                    self.writer.write_java_class(
                        entity_package, class_name, fallback_code,
                        module='shared-module',
                    )
                    ir_wrapper_count += 1
                else:
                    legacy_records.append((program_name, node))

        # Recurse into children
        for child in node.get('children', node.get('fields', [])):
            if isinstance(child, dict):
                child_count, child_legacy = self._collect_redefines_fields(
                    child, program_name, entity_package,
                )
                ir_wrapper_count += child_count
                legacy_records.extend(child_legacy)

        return ir_wrapper_count, legacy_records

    # ------------------------------------------------------------------
    # REDEFINES helper: PascalCase from interpretation_name
    # ------------------------------------------------------------------

    @staticmethod
    def _to_interpretation_pascal_case(name: str) -> str:
        """Convert an interpretation_name (or field name) to PascalCase.

        Splits on any non-alpha character, capitalises each part, and joins.
        Examples:
            "as_date"       → "AsDate"
            "as-numeric"    → "AsNumeric"
            "RAW_BYTES"     → "RawBytes"
            "AsDate"        → "AsDate"
        """
        parts = re.split(r'[^a-zA-Z]+', name)
        return ''.join(p.capitalize() for p in parts if p)

    # ------------------------------------------------------------------
    # REDEFINES helper: generate wrapper class with getter/setter pairs
    # ------------------------------------------------------------------

    def _generate_redefines_wrapper_class(
        self,
        record: dict,
        redefines_target: str,
        interpretations: list,
        package: str,
    ) -> str:
        """Generate a Java wrapper class for a REDEFINES block.

        Uses ``byte[]`` as the internal primary memory representation
        (per design Component 7 — avoids Java String immutability issues
        and directly mimics COBOL's contiguous memory model).
        One typed getter and one typed setter per interpretation entry.
        Setter methods write back to the primary field (``redefines_target``)
        to maintain overlay consistency matching COBOL memory overlay semantics.
        """
        class_name = self._to_interpretation_pascal_case(
            record.get('name', 'Unknown')
        ) + "Redefines"

        lines: list = []
        lines.append(f"package {package};")
        lines.append("")
        lines.append("import java.nio.ByteBuffer;")
        lines.append("import java.nio.charset.StandardCharsets;")
        lines.append("")
        lines.append("/**")
        lines.append(f" * REDEFINES wrapper for {record.get('name', 'UNKNOWN')}")
        lines.append(f" * redefines target: {redefines_target}")
        lines.append(f" * Auto-generated — do not edit.")
        lines.append(" */")
        lines.append(f"public class {class_name} {{")
        lines.append("")

        # Primary memory representation — byte[] backing the REDEFINES block
        camel_target = self._to_camel(redefines_target)
        lines.append("    /** Primary memory (byte[]) backing the REDEFINES block. */")
        lines.append(f"    private byte[] {camel_target};")
        lines.append("")

        # Constructor
        lines.append(f"    public {class_name}(byte[] rawBytes) {{")
        lines.append(f"        this.{camel_target} = rawBytes;")
        lines.append("    }")
        lines.append("")

        # Getter/setter per interpretation
        for interp in interpretations:
            interp_name = interp.get('interpretation_name', '')
            java_type = interp.get('java_type', 'byte[]')
            field_layout = interp.get('field_layout', '')

            pascal_name = self._to_interpretation_pascal_case(interp_name)

            # Getter — decodes from byte[]
            lines.append(f"    public {java_type} get{pascal_name}() {{")
            lines.append(f"        // Decode from byte[] — layout: {field_layout}")
            lines.append(f"        return decode{pascal_name}(this.{camel_target});")
            lines.append("    }")
            lines.append("")

            # Setter — encodes back into byte[] at correct offset/length
            lines.append(f"    public void set{pascal_name}({java_type} value) {{")
            lines.append(f"        // Encode back into byte[] — layout: {field_layout}")
            lines.append(f"        encode{pascal_name}(this.{camel_target}, value);")
            lines.append("    }")
            lines.append("")

        # Raw accessor
        lines.append("    public byte[] getRawBytes() {")
        lines.append(f"        return this.{camel_target};")
        lines.append("    }")
        lines.append("")

        # Private decode/encode stubs per interpretation
        for interp in interpretations:
            interp_name = interp.get('interpretation_name', '')
            java_type = interp.get('java_type', 'byte[]')
            pascal_name = self._to_interpretation_pascal_case(interp_name)

            lines.append(f"    private {java_type} decode{pascal_name}(byte[] data) {{")
            lines.append(f"        // TODO: implement decode logic for {interp_name}")
            lines.append(f'        throw new UnsupportedOperationException("decode{pascal_name} not yet implemented");')
            lines.append("    }")
            lines.append("")
            lines.append(f"    private void encode{pascal_name}(byte[] data, {java_type} value) {{")
            lines.append(f"        // TODO: implement encode logic for {interp_name}")
            lines.append(f'        throw new UnsupportedOperationException("encode{pascal_name} not yet implemented");')
            lines.append("    }")
            lines.append("")

        lines.append("}")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # REDEFINES helper: fallback when interpretations are empty
    # ------------------------------------------------------------------

    def _generate_redefines_fallback_class(
        self,
        record: dict,
        redefines_target: str,
        package: str,
    ) -> str:
        """Generate a fallback wrapper with ``getRawBytes()`` when
        ``redefines_interpretations`` is empty but ``redefines_target`` is set.
        Logs a WARNING about missing interpretations.
        """
        field_name = record.get('name', 'UNKNOWN')
        logger.warning(
            f"Field '{field_name}': redefines_target='{redefines_target}' "
            "but redefines_interpretations is empty — generating getRawBytes() fallback"
        )

        class_name = self._to_interpretation_pascal_case(field_name) + "Redefines"
        camel_target = self._to_camel(redefines_target)

        lines: list = []
        lines.append(f"package {package};")
        lines.append("")
        lines.append("/**")
        lines.append(f" * REDEFINES fallback wrapper for {field_name}")
        lines.append(f" * redefines target: {redefines_target}")
        lines.append(f" * WARNING: No redefines_interpretations available.")
        lines.append(" * Auto-generated — do not edit.")
        lines.append(" */")
        lines.append(f"public class {class_name} {{")
        lines.append("")
        lines.append(f"    private byte[] {camel_target};")
        lines.append("")
        lines.append(f"    public {class_name}(byte[] rawBytes) {{")
        lines.append(f"        this.{camel_target} = rawBytes;")
        lines.append("    }")
        lines.append("")
        lines.append("    public byte[] getRawBytes() {")
        lines.append(f"        return this.{camel_target};")
        lines.append("    }")
        lines.append("")
        lines.append("}")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # REDEFINES helper: simple camelCase for field names
    # ------------------------------------------------------------------

    @staticmethod
    def _to_camel(name: str) -> str:
        """Quick camelCase from a COBOL-style name (e.g. WS-DATE → wsDate)."""
        parts = re.split(r'[^a-zA-Z0-9]+', name)
        parts = [p for p in parts if p]
        if not parts:
            return "field"
        return parts[0].lower() + ''.join(p.capitalize() for p in parts[1:])

    # ------------------------------------------------------------------
    # REDEFINES legacy path (pre-IR-enrichment records)
    # ------------------------------------------------------------------

    def _generate_redefines_classes_legacy(self, legacy_records: list, entity_package: str):
        """Legacy REDEFINES generation via RedefinesCodeGenerator for records
        that lack ``redefines_interpretations``."""
        try:
            from core.advanced_ir_models import (
                RedefinesIR, RedefinesGroup, RedefinedField, UnionType,
                AccessPattern, UnionAccessType, MemoryLayout
            )
            from core.redefines_code_generator import ValidationStrategy

            redefines_cfg = self.config.get('generation', {}).get('redefines_handling', {})
            strategy_name = redefines_cfg.get('validation_strategy', 'runtime_check').upper()
            try:
                validation_strategy = ValidationStrategy[strategy_name]
            except KeyError:
                validation_strategy = ValidationStrategy.RUNTIME_CHECK

            all_redefines_groups = []

            for program_name, record in legacy_records:
                redefines_target = record.get('redefines')
                if not redefines_target:
                    continue

                logger.info(
                    f"  [REDEFINES] Legacy path for {program_name}: "
                    f"{record.get('name')} REDEFINES {redefines_target}"
                )

                try:
                    fields = []
                    for child in record.get('children', record.get('fields', [])):
                        if isinstance(child, dict):
                            fields.append(RedefinedField(
                                name=child.get('name', 'UNKNOWN'),
                                cobol_type=child.get('pic', child.get('type', 'X(10)')),
                                java_type=self._map_field_to_java_type(child),
                                offset=child.get('offset', 0),
                                length=child.get('length', 0),
                                pic_clause=child.get('pic', '')
                            ))

                    group = RedefinesGroup(
                        base_field=redefines_target,
                        redefining_field=record.get('name', 'UNKNOWN'),
                        fields=fields,
                        memory_layout=MemoryLayout(
                            total_bytes=record.get('length', 0),
                            field_offsets={f.name: f.offset for f in fields}
                        ),
                        union_type=UnionType(
                            type_name=self.naming.to_pascal_case(record.get('name', 'Unknown')),
                            variants=[f.name for f in fields],
                            discriminator=None
                        ),
                        access_patterns=[]
                    )
                    all_redefines_groups.append(group)
                except Exception as e:
                    logger.warning(f"  [REDEFINES] Could not build group for {record.get('name')}: {e}")

            if not all_redefines_groups:
                logger.debug("  [REDEFINES] No legacy REDEFINES constructs to generate")
                return

            redefines_ir = RedefinesIR(union_groups=all_redefines_groups)
            generated_files = self.redefines_generator.generate_code_for_redefines_ir(
                redefines_ir, validation_strategy
            )

            for file_name, code in generated_files.items():
                class_name = file_name.replace('.java', '')
                self.writer.write_java_class(
                    entity_package, class_name, code, module='shared-module'
                )

            logger.info(f"  [REDEFINES] Generated {len(generated_files)} legacy union-type class(es)")
        except Exception as e:
            logger.warning(f"  [REDEFINES] Legacy generation skipped: {e}")
