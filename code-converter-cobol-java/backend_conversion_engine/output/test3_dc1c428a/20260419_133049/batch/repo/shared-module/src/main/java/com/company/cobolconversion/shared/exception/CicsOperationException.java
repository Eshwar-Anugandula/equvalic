package com.company.cobolconversion.exceptions;

/**
 * Base exception for CICS operations
 */
public class CicsOperationException extends RuntimeException {
    
    public CicsOperationException(String message) {
        super(message);
    }
    
    public CicsOperationException(String message, Throwable cause) {
        super(message, cause);
    }
}