package com.company.cobolconversion.shared.repository;

import com.company.cobolconversion.shared.model.Customer;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;
import java.util.Optional;

/**
 * Repository for Customer
 * Generated from SQL operations in COBOL program
 */
@Repository
public interface CustomerRepository extends JpaRepository<Customer, Long> {
    
    /**
     * Custom query method
     * Generated from SQL findByCustomerId
     */
    Optional<Customer> findByCustomerId(String customerId);
    
}