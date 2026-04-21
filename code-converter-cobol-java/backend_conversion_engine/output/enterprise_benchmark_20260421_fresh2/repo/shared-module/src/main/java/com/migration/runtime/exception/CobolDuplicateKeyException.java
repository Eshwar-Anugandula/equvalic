package com.migration.runtime.exception;

public class CobolDuplicateKeyException extends CobolSqlException {

    public CobolDuplicateKeyException(int sqlCode) {
        super(sqlCode);
    }

    public CobolDuplicateKeyException(int sqlCode, String message) {
        super(sqlCode, message);
    }

    public CobolDuplicateKeyException(int sqlCode, String message, Throwable cause) {
        super(sqlCode, message, cause);
    }

}
