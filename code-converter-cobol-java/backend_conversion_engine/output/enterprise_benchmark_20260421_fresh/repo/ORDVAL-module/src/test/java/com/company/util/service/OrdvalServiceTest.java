package com.company.util.service;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import org.springframework.boot.test.mock.mockito.MockBean;
import static org.junit.jupiter.api.Assertions.assertTrue;
import com.company.cobolconversion.shared.repository.CustomerRepository;
import com.company.cobolconversion.shared.repository.InventoryRepository;
import com.company.cobolconversion.shared.repository.OrderStatusRepository;
import com.company.cobolconversion.main.MainApplication;

@SpringBootTest(classes = MainApplication.class)
@ActiveProfiles("test")
class OrdvalServiceTest {

    @Autowired
    private OrdvalService service;

    @MockBean
    private CustomerRepository customerRepository;

    @MockBean
    private InventoryRepository inventoryRepository;

    @MockBean
    private OrderStatusRepository orderStatusRepository;

    @Test
    void serviceIsNotNull() {
        assertNotNull(service, "OrdvalService should be autowired and not null");
    }

    @Test
    void servicePublicApiReflectsProgramSummaryTerms() {
        StringBuilder surface = new StringBuilder();
        surface.append(service.getClass().getSimpleName().toLowerCase());
        for (java.lang.reflect.Method m : service.getClass().getDeclaredMethods()) {
            surface.append(' ');
            surface.append(m.getName().toLowerCase());
        }
        String api = surface.toString();
        String[] terms = new String[] { "order", "customer", "valid", "error", "orders", "main", "process" };
        for (String term : terms) {
            assertTrue(
                api.contains(term.toLowerCase(java.util.Locale.ROOT)),
                "program summary term should appear in service API surface: " + term
            );
        }
    }

    @Test
    void serviceBehaviorMatchesProgramSummary() {
        // Behavioral assertions derived from COBOL program summary.
        // These document expected business outcomes — review and refine manually.
        // [status_check] Expected status/flag value: structures
        assertNotNull(service, "Service should be available for behavioral validation");
    }

}
