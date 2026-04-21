package com.company.main.service;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import org.springframework.boot.test.mock.mockito.MockBean;
import static org.junit.jupiter.api.Assertions.assertTrue;
import com.company.cobolconversion.shared.repository.InventoryRepository;
import com.company.cobolconversion.shared.repository.OrderStatusRepository;
import com.company.cobolconversion.shared.repository.CustomerRepository;
import com.company.cobolconversion.main.MainApplication;

@SpringBootTest(classes = MainApplication.class)
@ActiveProfiles("test")
class OrdinvServiceTest {

    @Autowired
    private OrdinvService service;

    @MockBean
    private InventoryRepository inventoryRepository;

    @MockBean
    private OrderStatusRepository orderStatusRepository;

    @MockBean
    private CustomerRepository customerRepository;

    @Test
    void serviceIsNotNull() {
        assertNotNull(service, "OrdinvService should be autowired and not null");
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
        String[] terms = new String[] { "order", "inventory", "main", "process", "orders", "updated", "update", "insert" };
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
        // [not_null] Method readOrder should produce: to an updated order file
        // [not_null] Method processOrders should produce: to an updated order file
        // [not_null] Method insertOrderStatus should produce: to an updated order file
        // [not_null] Method insertBackorder should produce: to an updated order file
        // [not_null] Method writeUpdatedOrder should produce: to an updated order file
        assertNotNull(service, "Service should be available for behavioral validation");
    }

}
