package com.migration.runtime.exception;

public abstract class CobolSqlException extends CobolRuntimeException {

    private final int sqlCode;

    public CobolSqlException(int sqlCode) {
        super();
        this.sqlCode = sqlCode;
    }

    public CobolSqlException(int sqlCode, String message) {
        super(message);
        this.sqlCode = sqlCode;
    }

    public CobolSqlException(int sqlCode, String message, Throwable cause) {
        super(message, cause);
        this.sqlCode = sqlCode;
    }

    public int getSqlCode() {
        return this.sqlCode;
    }

}
