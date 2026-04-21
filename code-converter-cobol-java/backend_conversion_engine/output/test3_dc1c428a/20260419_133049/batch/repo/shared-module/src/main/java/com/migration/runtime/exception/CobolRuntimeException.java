package com.migration.runtime.exception;

public abstract class CobolRuntimeException extends RuntimeException {

    public CobolRuntimeException() {
        super();
    }

    public CobolRuntimeException(String message) {
        super(message);
    }

    public CobolRuntimeException(String message, Throwable cause) {
        super(message, cause);
    }

}
