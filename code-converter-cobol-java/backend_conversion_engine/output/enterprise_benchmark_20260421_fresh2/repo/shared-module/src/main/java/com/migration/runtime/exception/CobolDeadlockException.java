package com.migration.runtime.exception;

public class CobolDeadlockException extends CobolSqlException {

    public CobolDeadlockException(int sqlCode) {
        super(sqlCode);
    }

    public CobolDeadlockException(int sqlCode, String message) {
        super(sqlCode, message);
    }

    public CobolDeadlockException(int sqlCode, String message, Throwable cause) {
        super(sqlCode, message, cause);
    }

}
