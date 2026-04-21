package com.company.cobolconversion.shared.dto;

import lombok.Data;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;

/**
 * Program context for ORDVAL
 * Contains all WORKING-STORAGE variables (stateless service pattern)
 * 
 * CRITICAL: Spring @Service classes are Singletons.
 * All program state MUST be in this context object, NOT in service fields.
 */
@Data
public class OrdvalProgramContext {
    
    /**
     * COBOL: OS-ORDER-ID PIC X ( 10 )
     * Original COBOL: OS-ORDER-ID (PIC X ( 10 ))
     */
    private String osOrderId;
    
    /**
     * COBOL: OS-CUSTOMER-ID PIC X ( 10 )
     * Original COBOL: OS-CUSTOMER-ID (PIC X ( 10 ))
     */
    private String osCustomerId;
    
    /**
     * COBOL: OS-PRODUCT-ID PIC X ( 10 )
     * Original COBOL: OS-PRODUCT-ID (PIC X ( 10 ))
     */
    private String osProductId;
    
    /**
     * COBOL: OS-QUANTITY PIC 9 ( 5 )
     * Original COBOL: OS-QUANTITY (PIC 9 ( 5 ))
     */
    private Integer osQuantity;
    
    /**
     * COBOL: OS-ORDER-DATE PIC X ( 10 )
     * Original COBOL: OS-ORDER-DATE (PIC X ( 10 ))
     */
    private Integer osOrderDate;
    
    /**
     * COBOL: OS-ORDER-AMOUNT PIC 9 ( 7 ) V99
     * Original COBOL: OS-ORDER-AMOUNT (PIC 9 ( 7 ) V99)
     */
    private BigDecimal osOrderAmount;
    
    /**
     * COBOL: OS-CURRENCY PIC X ( 3 )
     * Original COBOL: OS-CURRENCY (PIC X ( 3 ))
     */
    private String osCurrency;
    
    /**
     * COBOL: FILLER-2 PIC X ( 143 )
     * Original COBOL: FILLER-2 (PIC X ( 143 ))
     */
    private String filler2;
    
    /**
     * COBOL: INV-PRODUCT-ID PIC X ( 10 )
     * Original COBOL: INV-PRODUCT-ID (PIC X ( 10 ))
     */
    private String invProductId;
    
    /**
     * COBOL: INV-PRODUCT-NAME PIC X ( 50 )
     * Original COBOL: INV-PRODUCT-NAME (PIC X ( 50 ))
     */
    private String invProductName;
    
    /**
     * COBOL: INV-AVAILABLE-QTY PIC 9 ( 7 )
     * Original COBOL: INV-AVAILABLE-QTY (PIC 9 ( 7 ))
     */
    private Integer invAvailableQty;
    
    /**
     * COBOL: INV-RESERVED-QTY PIC 9 ( 7 )
     * Original COBOL: INV-RESERVED-QTY (PIC 9 ( 7 ))
     */
    private Integer invReservedQty;
    
    /**
     * COBOL: INV-REORDER-LEVEL PIC 9 ( 5 )
     * Original COBOL: INV-REORDER-LEVEL (PIC 9 ( 5 ))
     */
    private Integer invReorderLevel;
    
    /**
     * COBOL: INV-UNIT-PRICE PIC 9 ( 7 ) V99
     * Original COBOL: INV-UNIT-PRICE (PIC 9 ( 7 ) V99)
     */
    private BigDecimal invUnitPrice;
    
    /**
     * COBOL: FILLER-3 PIC X ( 108 )
     * Original COBOL: FILLER-3 (PIC X ( 108 ))
     */
    private String filler3;
    
    /**
     * COBOL: WS-ORDER-STATUS PIC XX
     * Original COBOL: WS-ORDER-STATUS (PIC XX)
     */
    private String wsOrderStatus;
    
    /**
     * COBOL: WS-VALID-STATUS PIC XX
     * Original COBOL: WS-VALID-STATUS (PIC XX)
     */
    private String wsValidStatus;
    
    /**
     * COBOL: WS-ERROR-STATUS PIC XX
     * Original COBOL: WS-ERROR-STATUS (PIC XX)
     */
    private String wsErrorStatus;
    
    /**
     * COBOL: WS-ORDERS-READ PIC 9 ( 7 )
     * Original COBOL: WS-ORDERS-READ (PIC 9 ( 7 ))
     */
    private Integer wsOrdersRead;
    
    /**
     * COBOL: WS-ORDERS-VALID PIC 9 ( 7 )
     * Original COBOL: WS-ORDERS-VALID (PIC 9 ( 7 ))
     */
    private Integer wsOrdersValid;
    
    /**
     * COBOL: WS-ORDERS-ERROR PIC 9 ( 7 )
     * Original COBOL: WS-ORDERS-ERROR (PIC 9 ( 7 ))
     */
    private Integer wsOrdersError;
    
    /**
     * COBOL: WS-EOF-FLAG PIC X
     * Original COBOL: WS-EOF-FLAG (PIC X)
     */
    private String wsEofFlag;
    
    /**
     * COBOL: WS-CUSTOMER-FOUND PIC X
     * Original COBOL: WS-CUSTOMER-FOUND (PIC X)
     */
    private String wsCustomerFound;
    
    /**
     * COBOL: SQL-CUSTOMER-ID PIC X ( 10 )
     * Original COBOL: SQL-CUSTOMER-ID (PIC X ( 10 ))
     */
    private String sqlCustomerId;
    
    /**
     * COBOL: SQL-CUSTOMER-NAME PIC X ( 50 )
     * Original COBOL: SQL-CUSTOMER-NAME (PIC X ( 50 ))
     */
    private String sqlCustomerName;
    
    /**
     * COBOL: SQL-CUSTOMER-STATUS PIC X ( 1 )
     * Original COBOL: SQL-CUSTOMER-STATUS (PIC X ( 1 ))
     */
    private String sqlCustomerStatus;
    
    /**
     * SQL return code (0 = success, non-zero = error)
     * Original COBOL: SQLCODE (PIC S9(9) COMP)
     */
    private Integer sqlCode;
    
    /**
     * SQL error message text
     * Original COBOL: SQLERRMC (PIC X(70))
     */
    private String sqlerrmc;
    
    /**
     * Constructor - HIGH PRIORITY FIX #7: Initialize fields to prevent NullPointerException
     * 
     * Initializes:
     * - Numeric fields to 0 (Integer, Long) or ZERO (BigDecimal)
     * - String fields to empty string ""
     * - Collection fields to empty ArrayList
     * - Date/Time fields to null (will be set explicitly)
     */
    public OrdvalProgramContext() {
        this.osOrderId = "";
        this.osCustomerId = "";
        this.osProductId = "";
        this.osQuantity = 0;
        this.osOrderDate = 0;
        this.osOrderAmount = BigDecimal.ZERO;
        this.osCurrency = "";
        this.filler2 = "";
        this.invProductId = "";
        this.invProductName = "";
        this.invAvailableQty = 0;
        this.invReservedQty = 0;
        this.invReorderLevel = 0;
        this.invUnitPrice = BigDecimal.ZERO;
        this.filler3 = "";
        this.wsOrderStatus = "";
        this.wsValidStatus = "";
        this.wsErrorStatus = "";
        this.wsOrdersRead = 0;
        this.wsOrdersValid = 0;
        this.wsOrdersError = 0;
        this.wsEofFlag = "";
        this.wsCustomerFound = "";
        this.sqlCustomerId = "";
        this.sqlCustomerName = "";
        this.sqlCustomerStatus = "";
        this.sqlCode = 0;
        this.sqlerrmc = "";
    }
    
}