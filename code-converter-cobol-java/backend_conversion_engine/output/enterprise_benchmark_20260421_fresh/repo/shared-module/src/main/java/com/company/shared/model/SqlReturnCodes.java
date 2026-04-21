package com.company.shared.model;

import lombok.Data;
import lombok.NoArgsConstructor;
import lombok.AllArgsConstructor;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.io.Serializable;

/**
 * SqlReturnCodes - Shared Data Transfer Object
 * 
 * Mapped from COBOL copybook: SQLCODES
 * This class represents the shared data structure used for inter-program communication.
 * 
 * COBOL Record: SQL-RETURN-CODES
 * 
 * Generated from COBOL to Java Conversion Engine
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
public class SqlReturnCodes implements Serializable {
    
    private static final long serialVersionUID = 1L;
    
    /**
     * COBOL: SQL-SUCCESS
     * PIC: S9 ( 4 )
     * Type: S9 ( 4 )
     */
    private Integer sqlSuccess;
    
    /**
     * COBOL: SQL-NOT-FOUND
     * PIC: S9 ( 4 )
     * Type: S9 ( 4 )
     */
    private Integer sqlNotFound;
    
    /**
     * COBOL: SQL-DUPLICATE
     * PIC: S9 ( 4 )
     * Type: S9 ( 4 )
     */
    private Integer sqlDuplicate;
    
    /**
     * COBOL: SQL-DEADLOCK
     * PIC: S9 ( 4 )
     * Type: S9 ( 4 )
     */
    private Integer sqlDeadlock;
    
    /**
     * COBOL: SQL-TIMEOUT
     * PIC: S9 ( 4 )
     * Type: S9 ( 4 )
     */
    private Integer sqlTimeout;
    
    /**
     * Initialize all fields to their default values (COBOL INITIALIZE equivalent)
     */
    public void initialize() {
        this.sqlSuccess = 0;
        this.sqlNotFound = 0;
        this.sqlDuplicate = 0;
        this.sqlDeadlock = 0;
        this.sqlTimeout = 0;
    }
}