"""Unit tests for PromptBuilder._build_jpa_mapping_section (Task 8.4).

Validates: R4.1, R4.2, R4.3, R4.4, R4.5, R4.6, R4.9, R4.10, R4.11, R4.12
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils.prompt_builder import PromptBuilder


def _sql_stmt(sql_type, original_sql, parsed_sql=None):
    """Build a minimal IR SQL statement dict."""
    return {
        "stype": "SQL",
        "data": {
            "sql_type": sql_type,
            "original_sql": original_sql,
            "parsed_sql": parsed_sql or {},
        },
    }


def _entity_def(name, table_name, pk_fields, pk_columns, fields=None):
    """Build a minimal entity definition dict."""
    return {
        "name": name,
        "table_name": table_name,
        "primary_key_fields": pk_fields,
        "primary_key_columns": pk_columns,
        "fields": fields or [],
    }


def _method(method_name, return_type, params, entity_name,
            sql_type, original_sql="", is_locked=False,
            update_classification=None):
    """Build a minimal sql_derived_method dict."""
    return {
        "method_name": method_name,
        "return_type": return_type,
        "parameters": params,
        "entity_name": entity_name,
        "sql_type": sql_type,
        "original_sql": original_sql,
        "is_locked": is_locked,
        "update_classification": update_classification,
    }


class TestBuildJpaMappingSectionHeader:
    """R4.1: Section header and basic structure."""

    def setup_method(self):
        self.pb = PromptBuilder()

    def test_header_present(self):
        ir = [_sql_stmt("SELECT", "SELECT COL1 FROM ORDERS WHERE ORDER_ID = :OID")]
        catalog = [_entity_def("Order", "ORDERS", ["orderId"], ["ORDER_ID"])]
        methods = [_method("findByOrderId", "Optional<Order>",
                           [{"name": "orderId", "type": "Long"}],
                           "Order", "SELECT")]
        result = self.pb._build_jpa_mapping_section(ir, [], methods, catalog, {})
        assert "## SQL → JPA MAPPING" in result
        assert "Authoritative" in result

    def test_empty_ir_returns_empty(self):
        """R4.8: No SQL statements → omit block."""
        result = self.pb._build_jpa_mapping_section([], [], [], [], {})
        assert result == ""

    def test_no_sql_stmts_in_ir_returns_empty(self):
        ir = [{"stype": "MOVE", "data": {}}]
        result = self.pb._build_jpa_mapping_section(ir, [], [], [], {})
        assert result == ""


class TestBuildJpaMappingSectionSelect:
    """R4.1, R4.2, R4.4, R4.9, R4.11: SELECT rendering."""

    def setup_method(self):
        self.pb = PromptBuilder()
        self.entity = _entity_def(
            "Order", "ORDERS", ["orderId"], ["ORDER_ID"],
            fields=[
                {"name": "orderId", "type": "Long", "column_name": "ORDER_ID", "nullable": False},
                {"name": "status", "type": "String", "column_name": "STATUS", "nullable": True},
            ],
        )

    def test_select_optional_renders_sqlcode(self):
        """R4.4: SQLCODE handling for Optional<Entity> SELECTs."""
        sql = "SELECT ORDER_ID, STATUS INTO :SQL-ORDER-ID, :SQL-STATUS FROM ORDERS WHERE ORDER_ID = :OID"
        ir = [_sql_stmt("SELECT", sql)]
        methods = [_method("findByOrderId", "Optional<Order>",
                           [{"name": "orderId", "type": "Long"}],
                           "Order", "SELECT", original_sql=sql)]
        result = self.pb._build_jpa_mapping_section(
            ir, [], methods, [self.entity], {},
        )
        assert "ctx.setSqlCode(100)" in result
        assert "ctx.setSqlCode(0)" in result
        assert "result.isEmpty()" in result
        assert "result.get()" in result

    def test_select_list_no_sqlcode(self):
        sql = "SELECT * FROM ORDERS WHERE STATUS = :S"
        ir = [_sql_stmt("SELECT", sql)]
        methods = [_method("findByStatus", "List<Order>",
                           [{"name": "status", "type": "String"}],
                           "Order", "SELECT", original_sql=sql)]
        result = self.pb._build_jpa_mapping_section(
            ir, [], methods, [self.entity], {},
        )
        assert "List<Order> results" in result
        assert "setSqlCode" not in result

    def test_original_sql_as_comment(self):
        """R4.9: Original SQL included as comment."""
        sql = "SELECT COL1 FROM ORDERS WHERE ORDER_ID = :OID"
        ir = [_sql_stmt("SELECT", sql)]
        methods = [_method("findByOrderId", "Optional<Order>",
                           [{"name": "orderId", "type": "Long"}],
                           "Order", "SELECT", original_sql=sql)]
        result = self.pb._build_jpa_mapping_section(
            ir, [], methods, [self.entity], {},
        )
        assert f"-- Original: {sql}" in result

    def test_entity_and_repository_rendered(self):
        sql = "SELECT COL1 FROM ORDERS WHERE ORDER_ID = :OID"
        ir = [_sql_stmt("SELECT", sql)]
        methods = [_method("findByOrderId", "Optional<Order>",
                           [{"name": "orderId", "type": "Long"}],
                           "Order", "SELECT", original_sql=sql)]
        result = self.pb._build_jpa_mapping_section(
            ir, [], methods, [self.entity], {},
        )
        assert "Entity: Order" in result
        assert "Repository: orderRepository" in result

    def test_method_signature_rendered(self):
        sql = "SELECT COL1 FROM ORDERS WHERE ORDER_ID = :OID"
        ir = [_sql_stmt("SELECT", sql)]
        methods = [_method("findByOrderId", "Optional<Order>",
                           [{"name": "orderId", "type": "Long"}],
                           "Order", "SELECT", original_sql=sql)]
        result = self.pb._build_jpa_mapping_section(
            ir, [], methods, [self.entity], {},
        )
        assert "Method: Optional<Order> findByOrderId(Long orderId)" in result

    def test_pk_basis_rendered(self):
        """R4.11: PK basis line present for SELECT."""
        sql = "SELECT COL1 INTO :HV FROM ORDERS WHERE ORDER_ID = :OID"
        ir = [_sql_stmt("SELECT", sql)]
        methods = [_method("findByOrderId", "Optional<Order>",
                           [{"name": "orderId", "type": "Long"}],
                           "Order", "SELECT", original_sql=sql)]
        result = self.pb._build_jpa_mapping_section(
            ir, [], methods, [self.entity], {},
        )
        assert "**PK basis**:" in result


class TestBuildJpaMappingSectionSelectAssignments:
    """R4.3: Projected-column-to-host-variable assignments with null-guard."""

    def setup_method(self):
        self.pb = PromptBuilder()
        self.entity = _entity_def(
            "Inventory", "INVENTORY", ["inventoryId"], ["INVENTORY_ID"],
            fields=[
                {"name": "inventoryId", "type": "Long", "column_name": "INVENTORY_ID", "nullable": False},
                {"name": "availableQty", "type": "Integer", "column_name": "AVAILABLE_QTY", "nullable": True},
            ],
        )

    def test_null_guard_for_nullable_primitive(self):
        """R4.3: Nullable field + primitive setter → null-guard."""
        sql = "SELECT AVAILABLE_QTY INTO :SQL-AVAILABLE-QTY FROM INVENTORY WHERE INVENTORY_ID = :IID"
        ir = [_sql_stmt("SELECT", sql)]
        methods = [_method("findByInventoryId", "Optional<Inventory>",
                           [{"name": "inventoryId", "type": "Long"}],
                           "Inventory", "SELECT", original_sql=sql)]
        host_reg = {"SQL-AVAILABLE-QTY": {"java_type": "int"}}
        result = self.pb._build_jpa_mapping_section(
            ir, [], methods, [self.entity], host_reg,
        )
        assert "!= null" in result
        assert ": 0);" in result

    def test_direct_form_for_non_nullable(self):
        """R4.3: Non-nullable field → direct form."""
        sql = "SELECT INVENTORY_ID INTO :SQL-INVENTORY-ID FROM INVENTORY WHERE INVENTORY_ID = :IID"
        ir = [_sql_stmt("SELECT", sql)]
        methods = [_method("findByInventoryId", "Optional<Inventory>",
                           [{"name": "inventoryId", "type": "Long"}],
                           "Inventory", "SELECT", original_sql=sql)]
        host_reg = {"SQL-INVENTORY-ID": {"java_type": "long"}}
        result = self.pb._build_jpa_mapping_section(
            ir, [], methods, [self.entity], host_reg,
        )
        # inventoryId is not nullable, so direct form
        assert "ctx.setSqlInventoryId(entity.getInventoryId());" in result


class TestBuildJpaMappingSectionUpdate:
    """R4.5, R4.12: UPDATE fetch-mutate-save and performance note."""

    def setup_method(self):
        self.pb = PromptBuilder()
        self.entity = _entity_def(
            "Inventory", "INVENTORY", ["inventoryId"], ["INVENTORY_ID"],
        )

    def test_targeted_update_fetch_mutate_save(self):
        """R4.5: Targeted UPDATE renders fetch-mutate-save."""
        sql = "UPDATE INVENTORY SET AVAILABLE_QTY = :NEW_QTY WHERE INVENTORY_ID = :IID"
        ir = [_sql_stmt("UPDATE", sql)]
        methods = [_method("findByInventoryId", "Optional<Inventory>",
                           [{"name": "inventoryId", "type": "Long"}],
                           "Inventory", "UPDATE", original_sql=sql,
                           update_classification="targeted")]
        result = self.pb._build_jpa_mapping_section(
            ir, [], methods, [self.entity], {},
        )
        assert "save(entity)" in result
        assert "**Performance note**" not in result

    def test_bulk_update_performance_note(self):
        """R4.12: Bulk UPDATE renders performance note."""
        sql = "UPDATE INVENTORY SET REORDER_FLAG = 'Y' WHERE LAST_REVIEW_DT < :CUTOFF"
        ir = [_sql_stmt("UPDATE", sql)]
        methods = [_method("findByLastReviewDtLessThan", "List<Inventory>",
                           [{"name": "lastReviewDt", "type": "LocalDate"}],
                           "Inventory", "UPDATE", original_sql=sql,
                           update_classification="bulk")]
        result = self.pb._build_jpa_mapping_section(
            ir, [], methods, [self.entity], {},
        )
        assert "**Performance note**:" in result
        assert "O(N)" in result
        assert "save(entity)" in result


class TestBuildJpaMappingSectionInsert:
    """R4.6: INSERT construct-save pattern."""

    def setup_method(self):
        self.pb = PromptBuilder()
        self.entity = _entity_def(
            "Order", "ORDERS", ["orderId"], ["ORDER_ID"],
        )

    def test_insert_construct_save(self):
        sql = "INSERT INTO ORDERS (ORDER_ID, STATUS) VALUES (:OID, :STAT)"
        ir = [_sql_stmt("INSERT", sql)]
        methods = [_method("save", "Order", [], "Order", "INSERT", original_sql=sql)]
        result = self.pb._build_jpa_mapping_section(
            ir, [], methods, [self.entity], {},
        )
        assert "new Order()" in result
        assert "save(entity)" in result


class TestBuildJpaMappingSectionLocking:
    """R4.10: FOR UPDATE → Locking line."""

    def setup_method(self):
        self.pb = PromptBuilder()
        self.entity = _entity_def(
            "Order", "ORDERS", ["orderId"], ["ORDER_ID"],
        )

    def test_locking_line_for_for_update(self):
        sql = "SELECT COL1 FROM ORDERS WHERE ORDER_ID = :OID FOR UPDATE"
        ir = [_sql_stmt("SELECT", sql)]
        methods = [_method("findByOrderId", "Optional<Order>",
                           [{"name": "orderId", "type": "Long"}],
                           "Order", "SELECT", original_sql=sql,
                           is_locked=True)]
        result = self.pb._build_jpa_mapping_section(
            ir, [], methods, [self.entity], {},
        )
        assert "**Locking**:" in result
        assert "PESSIMISTIC_WRITE" in result

    def test_no_locking_line_without_for_update(self):
        sql = "SELECT COL1 FROM ORDERS WHERE ORDER_ID = :OID"
        ir = [_sql_stmt("SELECT", sql)]
        methods = [_method("findByOrderId", "Optional<Order>",
                           [{"name": "orderId", "type": "Long"}],
                           "Order", "SELECT", original_sql=sql,
                           is_locked=False)]
        result = self.pb._build_jpa_mapping_section(
            ir, [], methods, [self.entity], {},
        )
        assert "**Locking**" not in result


class TestBuildJpaMappingSectionMultipleStatements:
    """Multiple SQL statements rendered in source order."""

    def setup_method(self):
        self.pb = PromptBuilder()

    def test_two_statements_numbered(self):
        entity = _entity_def("Order", "ORDERS", ["orderId"], ["ORDER_ID"])
        sql1 = "SELECT COL1 FROM ORDERS WHERE ORDER_ID = :OID"
        sql2 = "UPDATE ORDERS SET STATUS = :S WHERE ORDER_ID = :OID"
        ir = [_sql_stmt("SELECT", sql1), _sql_stmt("UPDATE", sql2)]
        methods = [
            _method("findByOrderId", "Optional<Order>",
                    [{"name": "orderId", "type": "Long"}],
                    "Order", "SELECT", original_sql=sql1),
            _method("findByOrderId", "Optional<Order>",
                    [{"name": "orderId", "type": "Long"}],
                    "Order", "UPDATE", original_sql=sql2,
                    update_classification="targeted"),
        ]
        result = self.pb._build_jpa_mapping_section(
            ir, [], methods, [entity], {},
        )
        assert "--- SQL Statement #1 ---" in result
        assert "--- SQL Statement #2 ---" in result


class TestBuildJpaMappingSectionEdgeCases:
    """Edge cases and graceful degradation."""

    def setup_method(self):
        self.pb = PromptBuilder()

    def test_unresolved_entity_skipped(self):
        """Entity not in catalog → statement skipped gracefully."""
        ir = [_sql_stmt("SELECT", "SELECT COL1 FROM UNKNOWN_TABLE WHERE ID = :ID")]
        result = self.pb._build_jpa_mapping_section(ir, [], [], [], {})
        assert result == ""

    def test_no_matching_method_renders_minimal(self):
        entity = _entity_def("Order", "ORDERS", ["orderId"], ["ORDER_ID"])
        ir = [_sql_stmt("SELECT", "SELECT COL1 FROM ORDERS WHERE ORDER_ID = :OID")]
        result = self.pb._build_jpa_mapping_section(
            ir, [], [], [entity], {},
        )
        assert "Entity: Order" in result
        assert "no derived method" in result

    def test_parsed_sql_tables_used_when_available(self):
        entity = _entity_def("Order", "ORDERS", ["orderId"], ["ORDER_ID"])
        ir = [_sql_stmt("SELECT", "SELECT COL1 FROM ORDERS WHERE ORDER_ID = :OID",
                         parsed_sql={"tables": ["ORDERS"]})]
        methods = [_method("findByOrderId", "Optional<Order>",
                           [{"name": "orderId", "type": "Long"}],
                           "Order", "SELECT")]
        result = self.pb._build_jpa_mapping_section(
            ir, [], methods, [entity], {},
        )
        assert "Entity: Order" in result
