from core.testing_orchestrator import TestingOrchestrator


def test_extract_import_lookup_maps_simple_names():
    service_code = """
    package com.company.util.service;

    import com.company.cobolconversion.shared.repository.CustomerRepository;
    import com.company.cobolconversion.shared.dto.OrdvalProgramContext;

    public class OrdvalService {}
    """

    lookup = TestingOrchestrator._extract_import_lookup(service_code)

    assert lookup["CustomerRepository"] == "com.company.cobolconversion.shared.repository.CustomerRepository"
    assert lookup["OrdvalProgramContext"] == "com.company.cobolconversion.shared.dto.OrdvalProgramContext"


def test_build_test_template_defaults_to_no_bean_overrides():
    orchestrator = TestingOrchestrator()

    template = orchestrator._build_test_template(
        package="com.company.util.service",
        class_name="OrdvalService",
        test_class_name="OrdvalServiceTest",
        main_application_fqn="com.company.cobolconversion.main.MainApplication",
    )

    assert "@MockitoBean" not in template
    assert "MockBean" not in template
    assert "CustomerRepository" not in template


def test_build_test_template_uses_exact_service_imports_and_mockitobean_when_enabled():
    orchestrator = TestingOrchestrator()

    template = orchestrator._build_test_template(
        package="com.company.util.service",
        class_name="OrdvalService",
        test_class_name="OrdvalServiceTest",
        main_application_fqn="com.company.cobolconversion.main.MainApplication",
        bean_override_strategy="mockito",
        bean_override_fields=[
            ("CustomerRepository", "customerRepository"),
            ("InventoryRepository", "inventoryRepository"),
        ],
        import_lookup={
            "CustomerRepository": "com.company.cobolconversion.shared.repository.CustomerRepository",
            "InventoryRepository": "com.company.cobolconversion.shared.repository.InventoryRepository",
        },
    )

    assert "import org.springframework.test.context.bean.override.mockito.MockitoBean;" in template
    assert "import org.springframework.boot.test.mock.mockito.MockBean;" not in template
    assert "import org.springframework.boot.test.mock.bean.MockBean;" not in template
    assert "import com.company.cobolconversion.shared.repository.CustomerRepository;" in template
    assert "import com.company.cobolconversion.shared.repository.InventoryRepository;" in template
    assert "import com.company.shared.repository.CustomerRepository;" not in template
    assert "@MockitoBean" in template


def test_resolve_test_double_fields_defaults_to_none():
    orchestrator = TestingOrchestrator()
    service_code = """
    public class OrdvalService {
        @Autowired
        private CustomerRepository customerRepository;
    }
    """

    assert orchestrator._bean_override_strategy() == "none"
    assert orchestrator._resolve_test_double_fields(service_code) == []


def test_resolve_test_double_fields_uses_mockito_strategy_when_enabled():
    orchestrator = TestingOrchestrator({"bean_override_strategy": "mockito"})
    service_code = """
    public class OrdvalService {
        @Autowired
        private CustomerRepository customerRepository;
    }
    """

    assert orchestrator._bean_override_strategy() == "mockito"
    assert orchestrator._resolve_test_double_fields(service_code) == [
        ("CustomerRepository", "customerRepository"),
    ]
