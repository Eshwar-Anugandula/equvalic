package com.company.cobolconversion.util.math;

import java.math.BigDecimal;
import java.math.RoundingMode;

/**
 * COBOL-compliant mathematical operations
 * Handles ROUNDED, ON SIZE ERROR, and intermediate precision
 */
public class CobolMath {
    
    private static final int DEFAULT_SCALE = 2;
    private static final int INTERMEDIATE_SCALE = 30;
    
    /**
     * COBOL-compliant division with rounding
     * 
     * @param dividend The dividend
     * @param divisor The divisor
     * @param rounded Whether ROUNDED clause was specified
     * @return Result with proper rounding
     * @throws ArithmeticException if divisor is zero (ON SIZE ERROR)
     */
    public static BigDecimal divide(BigDecimal dividend, BigDecimal divisor, boolean rounded) {
        if (divisor.compareTo(BigDecimal.ZERO) == 0) {
            throw new ArithmeticException("Division by zero (COBOL ON SIZE ERROR)");
        }
        
        RoundingMode mode = rounded ? RoundingMode.HALF_UP : RoundingMode.DOWN;
        
        return dividend.divide(divisor, INTERMEDIATE_SCALE, mode)
                      .setScale(DEFAULT_SCALE, mode);
    }
    
    /**
     * COBOL-compliant multiplication with intermediate precision
     */
    public static BigDecimal multiply(BigDecimal a, BigDecimal b, boolean rounded) {
        RoundingMode mode = rounded ? RoundingMode.HALF_UP : RoundingMode.DOWN;
        
        return a.multiply(b).setScale(DEFAULT_SCALE, mode);
    }
    
    /**
     * COBOL COMPUTE with ON SIZE ERROR handling
     */
    public static BigDecimal compute(BigDecimal value, int maxDigits) {
        String valueStr = value.abs().toPlainString().replace(".", "");
        if (valueStr.length() > maxDigits) {
            throw new ArithmeticException("Size error: value exceeds " + maxDigits + " digits");
        }
        return value;
    }
    
    /**
     * Safe comparison for BigDecimal (COBOL-style)
     */
    public static boolean equals(BigDecimal a, BigDecimal b) {
        return a.compareTo(b) == 0;
    }
    
    public static boolean greaterThan(BigDecimal a, BigDecimal b) {
        return a.compareTo(b) > 0;
    }
    
    public static boolean lessThan(BigDecimal a, BigDecimal b) {
        return a.compareTo(b) < 0;
    }
}