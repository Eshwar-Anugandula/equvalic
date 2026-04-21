package com.company.cobolconversion.shared.repository;

import com.company.cobolconversion.shared.model.OrderStatus;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

/**
 * Repository for OrderStatus
 * Generated from SQL operations in COBOL program
 */
@Repository
public interface OrderStatusRepository extends JpaRepository<OrderStatus, Long> {
    
}