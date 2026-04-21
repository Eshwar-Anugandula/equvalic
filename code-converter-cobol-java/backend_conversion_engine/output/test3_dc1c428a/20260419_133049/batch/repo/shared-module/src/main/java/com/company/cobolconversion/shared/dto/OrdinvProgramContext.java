package com.company.cobolconversion.shared.dto;

import lombok.Data;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;

/**
 * Program context for ORDINV
 * Contains all WORKING-STORAGE variables (stateless service pattern)
 * 
 * CRITICAL: Spring @Service classes are Singletons.
 * All program state MUST be in this context object, NOT in service fields.
 */
@Data
public class OrdinvProgramContext {
    
    /**
     * COBOL: SQL-SUCCESS PIC S9 ( 4 )
     * Original COBOL: SQL-SUCCESS (PIC S9 ( 4 ))
     */
    private Integer sqlSuccess;
    
    /**
     * COBOL: SQL-NOT-FOUND PIC S9 ( 4 )
     * Original COBOL: SQL-NOT-FOUND (PIC S9 ( 4 ))
     */
    private Integer sqlNotFound;
    
    /**
     * COBOL: SQL-DUPLICATE PIC S9 ( 4 )
     * Original COBOL: SQL-DUPLICATE (PIC S9 ( 4 ))
     */
    private Integer sqlDuplicate;
    
    /**
     * COBOL: SQL-DEADLOCK PIC S9 ( 4 )
     * Original COBOL: SQL-DEADLOCK (PIC S9 ( 4 ))
     */
    private Integer sqlDeadlock;
    
    /**
     * COBOL: SQL-TIMEOUT PIC S9 ( 4 )
     * Original COBOL: SQL-TIMEOUT (PIC S9 ( 4 ))
     */
    private Integer sqlTimeout;
    
    /**
     * COBOL: WS-VALID-STATUS PIC XX
     * Original COBOL: WS-VALID-STATUS (PIC XX)
     */
    private String wsValidStatus;
    
    /**
     * COBOL: WS-UPDATE-STATUS PIC XX
     * Original COBOL: WS-UPDATE-STATUS (PIC XX)
     */
    private String wsUpdateStatus;
    
    /**
     * COBOL: WS-ORDERS-PROC PIC 9 ( 7 )
     * Original COBOL: WS-ORDERS-PROC (PIC 9 ( 7 ))
     */
    private Integer wsOrdersProc;
    
    /**
     * COBOL: WS-ORDERS-SUCCESS PIC 9 ( 7 )
     * Original COBOL: WS-ORDERS-SUCCESS (PIC 9 ( 7 ))
     */
    private Integer wsOrdersSuccess;
    
    /**
     * COBOL: WS-ORDERS-FAILED PIC 9 ( 7 )
     * Original COBOL: WS-ORDERS-FAILED (PIC 9 ( 7 ))
     */
    private Integer wsOrdersFailed;
    
    /**
     * COBOL: WS-EOF-FLAG PIC X
     * Original COBOL: WS-EOF-FLAG (PIC X)
     */
    private String wsEofFlag;
    
    /**
     * COBOL: WS-CURR-YEAR PIC 9 ( 4 )
     * Original COBOL: WS-CURR-YEAR (PIC 9 ( 4 ))
     */
    private Integer wsCurrYear;
    
    /**
     * COBOL: WS-CURR-MONTH PIC 9 ( 2 )
     * Original COBOL: WS-CURR-MONTH (PIC 9 ( 2 ))
     */
    private Integer wsCurrMonth;
    
    /**
     * COBOL: WS-CURR-DAY PIC 9 ( 2 )
     * Original COBOL: WS-CURR-DAY (PIC 9 ( 2 ))
     */
    private Integer wsCurrDay;
    
    /**
     * COBOL: WS-FORMATTED-DATE PIC X ( 10 )
     * Original COBOL: WS-FORMATTED-DATE (PIC X ( 10 ))
     */
    private Integer wsFormattedDate;
    
    /**
     * COBOL: SQL-ORDER-ID PIC X ( 10 )
     * Original COBOL: SQL-ORDER-ID (PIC X ( 10 ))
     */
    private String sqlOrderId;
    
    /**
     * COBOL: SQL-PRODUCT-ID PIC X ( 10 )
     * Original COBOL: SQL-PRODUCT-ID (PIC X ( 10 ))
     */
    private String sqlProductId;
    
    /**
     * COBOL: SQL-QUANTITY PIC S9 ( 5 )
     * Original COBOL: SQL-QUANTITY (PIC S9 ( 5 ))
     */
    private Integer sqlQuantity;
    
    /**
     * COBOL: SQL-AVAILABLE-QTY PIC S9 ( 5 )
     * Original COBOL: SQL-AVAILABLE-QTY (PIC S9 ( 5 ))
     */
    private Integer sqlAvailableQty;
    
    /**
     * COBOL: SQL-ORDER-STATUS PIC X ( 10 )
     * Original COBOL: SQL-ORDER-STATUS (PIC X ( 10 ))
     */
    private String sqlOrderStatus;
    
    /**
     * COBOL: SQL-PROCESS-DATE PIC X ( 10 )
     * Original COBOL: SQL-PROCESS-DATE (PIC X ( 10 ))
     */
    private Integer sqlProcessDate;
    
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
    public OrdinvProgramContext() {
        this.sqlSuccess = 0;
        this.sqlNotFound = 0;
        this.sqlDuplicate = 0;
        this.sqlDeadlock = 0;
        this.sqlTimeout = 0;
        this.wsValidStatus = "";
        this.wsUpdateStatus = "";
        this.wsOrdersProc = 0;
        this.wsOrdersSuccess = 0;
        this.wsOrdersFailed = 0;
        this.wsEofFlag = "";
        this.wsCurrYear = 0;
        this.wsCurrMonth = 0;
        this.wsCurrDay = 0;
        this.wsFormattedDate = 0;
        this.sqlOrderId = "";
        this.sqlProductId = "";
        this.sqlQuantity = 0;
        this.sqlAvailableQty = 0;
        this.sqlOrderStatus = "";
        this.sqlProcessDate = 0;
        this.sqlCode = 0;
        this.sqlerrmc = "";
    }
    
}