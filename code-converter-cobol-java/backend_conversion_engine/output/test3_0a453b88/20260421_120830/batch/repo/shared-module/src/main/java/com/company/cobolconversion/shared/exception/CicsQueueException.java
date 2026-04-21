package com.company.cobolconversion.exceptions;

/**
 * Exception for CICS queue operation errors (TS and TD queues)
 * Carries a responseCode corresponding to CICS RESP values (QIDERR, ITEMERR, NOSPACE).
 */
public class CicsQueueException extends CicsOperationException {

    private final String responseCode;

    public CicsQueueException(String message, String responseCode) {
        super(message);
        this.responseCode = responseCode;
    }

    public String getResponseCode() {
        return responseCode;
    }
}