package com.company.cobolconversion.shared.model;

import jakarta.persistence.*;
import lombok.Data;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalTime;
import java.time.LocalDateTime;

/**
 * Customer Entity
 * Generated from SQL table: CUSTOMER
 * 
 * This entity was automatically generated from SQL statements in the COBOL program.
 */
@Entity
@Table(name = "CUSTOMER")
@Data
public class Customer {
    
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    
    /**
     * Column: CUSTOMER_NAME
     * Type: String
     */
    @Column(name = "CUSTOMER_NAME", length = 255)
    private String customerName;
    
    /**
     * Column: STATUS
     * Type: String
     */
    @Column(name = "STATUS", length = 255)
    private String status;
    
    /**
     * Column: CUSTOMER_ID
     * Type: String
     */
    @Column(name = "CUSTOMER_ID", length = 255)
    private String customerId;
    
}