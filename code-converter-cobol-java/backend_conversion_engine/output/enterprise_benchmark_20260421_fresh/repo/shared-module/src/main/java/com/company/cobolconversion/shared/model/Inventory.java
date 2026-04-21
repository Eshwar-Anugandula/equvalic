package com.company.cobolconversion.shared.model;

import jakarta.persistence.*;
import lombok.Data;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalTime;
import java.time.LocalDateTime;

/**
 * Inventory Entity
 * Generated from SQL table: INVENTORY
 * 
 * This entity was automatically generated from SQL statements in the COBOL program.
 */
@Entity
@Table(name = "INVENTORY")
@Data
public class Inventory {
    
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    
    /**
     * Column: AVAILABLE_QTY
     * Type: String
     */
    @Column(name = "AVAILABLE_QTY", length = 255)
    private String availableQty;
    
    /**
     * Column: PRODUCT_ID
     * Type: String
     */
    @Column(name = "PRODUCT_ID", length = 255)
    private String productId;
    
    /**
     * Column: LAST_UPDATE
     * Type: String
     */
    @Column(name = "LAST_UPDATE", length = 255)
    private String lastUpdate;
    
}