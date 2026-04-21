package com.migration.runtime.exception;

public class CobolSqlConnectionException extends CobolSqlException {

    public CobolSqlConnectionException(int sqlCode) {
        super(sqlCode);
    }

    public CobolSqlConnectionException(int sqlCode, String message) {
        super(sqlCode, message);
    }

    public CobolSqlConnectionException(int sqlCode, String message, Throwable cause) {
        super(sqlCode, message, cause);
    }

}
