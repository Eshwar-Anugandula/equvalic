package com.migration.runtime.exception;

public class CobolSqlGenericException extends CobolSqlException {

    public CobolSqlGenericException(int sqlCode) {
        super(sqlCode);
    }

    public CobolSqlGenericException(int sqlCode, String message) {
        super(sqlCode, message);
    }

    public CobolSqlGenericException(int sqlCode, String message, Throwable cause) {
        super(sqlCode, message, cause);
    }

}
