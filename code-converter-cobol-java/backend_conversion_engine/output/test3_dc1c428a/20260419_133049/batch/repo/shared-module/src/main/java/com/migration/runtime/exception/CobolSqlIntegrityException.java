package com.migration.runtime.exception;

public class CobolSqlIntegrityException extends CobolSqlException {

    public CobolSqlIntegrityException(int sqlCode) {
        super(sqlCode);
    }

    public CobolSqlIntegrityException(int sqlCode, String message) {
        super(sqlCode, message);
    }

    public CobolSqlIntegrityException(int sqlCode, String message, Throwable cause) {
        super(sqlCode, message, cause);
    }

}
