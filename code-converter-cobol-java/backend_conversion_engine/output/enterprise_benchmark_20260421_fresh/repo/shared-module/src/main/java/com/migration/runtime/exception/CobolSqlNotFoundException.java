package com.migration.runtime.exception;

public class CobolSqlNotFoundException extends CobolSqlException {

    public CobolSqlNotFoundException(int sqlCode) {
        super(sqlCode);
    }

    public CobolSqlNotFoundException(int sqlCode, String message) {
        super(sqlCode, message);
    }

    public CobolSqlNotFoundException(int sqlCode, String message, Throwable cause) {
        super(sqlCode, message, cause);
    }

}
