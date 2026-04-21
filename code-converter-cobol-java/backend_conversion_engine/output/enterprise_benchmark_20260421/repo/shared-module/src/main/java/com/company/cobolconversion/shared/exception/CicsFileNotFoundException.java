package com.company.cobolconversion.exceptions;

/**
 * Exception for CICS file not found conditions
 */
public class CicsFileNotFoundException extends CicsOperationException {
    
    public CicsFileNotFoundException(String message) {
        super(message);
    }
}