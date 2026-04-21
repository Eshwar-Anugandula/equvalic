package com.company.cobolconversion.exceptions;

/**
 * Exception for CICS program linkage errors
 */
public class CicsProgramException extends CicsOperationException {
    
    public CicsProgramException(String message) {
        super(message);
    }
    
    public CicsProgramException(String message, Throwable cause) {
        super(message, cause);
    }
}