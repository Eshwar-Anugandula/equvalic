package com.company.cobolconversion.exceptions;

/**
 * Exception for CICS transaction control errors
 */
public class CicsTransactionException extends CicsOperationException {
    
    public CicsTransactionException(String message) {
        super(message);
    }
    
    public CicsTransactionException(String message, Throwable cause) {
        super(message, cause);
    }
}