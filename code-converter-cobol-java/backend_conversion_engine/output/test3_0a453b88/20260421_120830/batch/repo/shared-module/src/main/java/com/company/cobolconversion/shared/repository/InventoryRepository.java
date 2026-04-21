package com.company.cobolconversion.shared.repository;

import com.company.cobolconversion.shared.model.Inventory;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;
import java.util.Optional;

/**
 * Repository for Inventory
 * Generated from SQL operations in COBOL program
 */
@Repository
public interface InventoryRepository extends JpaRepository<Inventory, Long> {
    
    /**
     * Custom query method
     * Generated from SQL findByProductId
     */
    Optional<Inventory> findByProductId(String productId);
    
}