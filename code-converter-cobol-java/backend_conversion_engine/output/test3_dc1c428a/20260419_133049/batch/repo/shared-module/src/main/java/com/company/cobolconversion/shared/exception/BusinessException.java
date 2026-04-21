package com.company.cobolconversion.shared.exception;

/**
 * Base exception for all business exceptions
 * Generated from COBOL error patterns
 */
public class BusinessException extends RuntimeException {
    
    public BusinessException(String message) {
        super(message);
    }
    
    public BusinessException(String message, Throwable cause) {
        super(message, cause);
    }
}