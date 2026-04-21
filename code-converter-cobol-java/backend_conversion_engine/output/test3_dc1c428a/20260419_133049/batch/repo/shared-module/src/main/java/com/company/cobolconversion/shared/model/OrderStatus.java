package com.company.cobolconversion.shared.model;

import jakarta.persistence.*;
import lombok.Data;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalTime;
import java.time.LocalDateTime;

/**
 * OrderStatus Entity
 * Generated from SQL table: ORDER_STATUS
 * 
 * This entity was automatically generated from SQL statements in the COBOL program.
 */
@Entity
@Table(name = "ORDER_STATUS")
@Data
public class OrderStatus {
    
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    
    /**
     * Column: ORDER_ID
     * Type: String
     */
    @Column(name = "ORDER_ID", length = 255)
    private String orderId;
    
    /**
     * Column: STATUS
     * Type: String
     */
    @Column(name = "STATUS", length = 255)
    private String status;
    
    /**
     * Column: PROCESS_DATE
     * Type: String
     */
    @Column(name = "PROCESS_DATE", length = 255)
    private String processDate;
    
    /**
     * Column: QUANTITY
     * Type: java.math.BigDecimal
     */
    @Column(name = "QUANTITY")
    private java.math.BigDecimal quantity;
    
}