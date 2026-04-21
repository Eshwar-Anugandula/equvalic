package com.company.cobolconversion.exceptions;

/**
 * CICS Response Codes utility class
 */
public class CicsResponseCodes {
    
    public static final String NORMAL = "00";
    public static final String NOTFND = "01";
    public static final String DUPKEY = "02";
    public static final String INVREQ = "16";
    public static final String IOERR = "17";
    public static final String NOSPACE = "18";
    public static final String NOTOPEN = "19";
    public static final String ITEMERR = "26";
    public static final String QIDERR = "44";
    
    public static String getErrorCode(Exception e) {
        if (e instanceof CicsFileNotFoundException) {
            return NOTFND;
        } else if (e instanceof CicsProgramException) {
            return INVREQ;
        } else if (e instanceof CicsTerminalException) {
            return IOERR;
        } else if (e instanceof CicsTransactionException) {
            return INVREQ;
        } else if (e instanceof CicsQueueException) {
            return ((CicsQueueException) e).getResponseCode();
        } else {
            return IOERR;  // Generic error
        }
    }
}