package com.company.shared.model;

import lombok.Data;
import lombok.NoArgsConstructor;
import lombok.AllArgsConstructor;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.io.Serializable;

/**
 * InventoryStructure - Shared Data Transfer Object
 * 
 * Mapped from COBOL copybook: INVSTRUC
 * This class represents the shared data structure used for inter-program communication.
 * 
 * COBOL Record: INVENTORY-STRUCTURE
 * 
 * Generated from COBOL to Java Conversion Engine
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class InventoryStructure implements Serializable {
    
    private static final long serialVersionUID = 1L;
    
    /**
     * COBOL: INV-PRODUCT-ID
     * PIC: X ( 10 )
     * Type: X ( 10 )
     */
    private String invProductId;
    
    /**
     * COBOL: INV-PRODUCT-NAME
     * PIC: X ( 50 )
     * Type: X ( 50 )
     */
    private String invProductName;
    
    /**
     * COBOL: INV-AVAILABLE-QTY
     * PIC: 9 ( 7 )
     * Type: 9 ( 7 )
     */
    private BigDecimal invAvailableQty;
    
    /**
     * COBOL: INV-RESERVED-QTY
     * PIC: 9 ( 7 )
     * Type: 9 ( 7 )
     */
    private BigDecimal invReservedQty;
    
    /**
     * COBOL: INV-REORDER-LEVEL
     * PIC: 9 ( 5 )
     * Type: 9 ( 5 )
     */
    private BigDecimal invReorderLevel;
    
    /**
     * COBOL: INV-UNIT-PRICE
     * PIC: 9 ( 7 ) V99
     * Type: 9 ( 7 ) V99
     */
    private BigDecimal invUnitPrice;
    
    /**
     * COBOL: FILLER-3
     * PIC: X ( 108 )
     * Type: X ( 108 )
     */
    private String filler3;
    
    /**
     * Initialize all fields to their default values (COBOL INITIALIZE equivalent)
     */
    public void initialize() {
        this.invProductId = "";
        this.invProductName = "";
        this.invAvailableQty = java.math.BigDecimal.ZERO;
        this.invReservedQty = java.math.BigDecimal.ZERO;
        this.invReorderLevel = java.math.BigDecimal.ZERO;
        this.invUnitPrice = java.math.BigDecimal.ZERO;
        this.filler3 = "";
    }
}