package com.company.cobolconversion.exceptions;

/**
 * Exception for CICS terminal I/O errors
 */
public class CicsTerminalException extends CicsOperationException {
    
    public CicsTerminalException(String message) {
        super(message);
    }
    
    public CicsTerminalException(String message, Throwable cause) {
        super(message, cause);
    }
}