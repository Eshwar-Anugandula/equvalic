package com.company.shared.model;

import lombok.Data;
import lombok.NoArgsConstructor;
import lombok.AllArgsConstructor;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.io.Serializable;

/**
 * OrderStructure - Shared Data Transfer Object
 * 
 * Mapped from COBOL copybook: ORDSTRUC
 * This class represents the shared data structure used for inter-program communication.
 * 
 * COBOL Record: ORDER-STRUCTURE
 * 
 * Generated from COBOL to Java Conversion Engine
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class OrderStructure implements Serializable {
    
    private static final long serialVersionUID = 1L;
    
    /**
     * COBOL: OS-ORDER-ID
     * PIC: X ( 10 )
     * Type: X ( 10 )
     */
    private String osOrderId;
    
    /**
     * COBOL: OS-CUSTOMER-ID
     * PIC: X ( 10 )
     * Type: X ( 10 )
     */
    private String osCustomerId;
    
    /**
     * COBOL: OS-PRODUCT-ID
     * PIC: X ( 10 )
     * Type: X ( 10 )
     */
    private String osProductId;
    
    /**
     * COBOL: OS-QUANTITY
     * PIC: 9 ( 5 )
     * Type: 9 ( 5 )
     */
    private BigDecimal osQuantity;
    
    /**
     * COBOL: OS-ORDER-DATE
     * PIC: X ( 10 )
     * Type: X ( 10 )
     */
    private String osOrderDate;
    
    /**
     * COBOL: OS-ORDER-AMOUNT
     * PIC: 9 ( 7 ) V99
     * Type: 9 ( 7 ) V99
     */
    private BigDecimal osOrderAmount;
    
    /**
     * COBOL: OS-CURRENCY
     * PIC: X ( 3 )
     * Type: X ( 3 )
     */
    private String osCurrency;
    
    /**
     * COBOL: FILLER-2
     * PIC: X ( 143 )
     * Type: X ( 143 )
     */
    private String filler2;
    
    /**
     * Initialize all fields to their default values (COBOL INITIALIZE equivalent)
     */
    public void initialize() {
        this.osOrderId = "";
        this.osCustomerId = "";
        this.osProductId = "";
        this.osQuantity = java.math.BigDecimal.ZERO;
        this.osOrderDate = "";
        this.osOrderAmount = java.math.BigDecimal.ZERO;
        this.osCurrency = "";
        this.filler2 = "";
    }
}