package com.company.cobolconversion.util;

import java.nio.charset.StandardCharsets;

/**
 * Utility class for converting between String and byte[] for CICS queue data.
 * Uses UTF-8 encoding for all conversions.
 */
public class QueueDataSerializer {

    private QueueDataSerializer() {
        // Utility class — not instantiable
    }

    /**
     * Convert a String to byte[] using UTF-8 encoding.
     */
    public static byte[] toBytes(String s) {
        if (s == null) {
            return new byte[0];
        }
        return s.getBytes(StandardCharsets.UTF_8);
    }

    /**
     * Convert a byte[] to String using UTF-8 encoding.
     */
    public static String fromBytes(byte[] data) {
        if (data == null) {
            return "";
        }
        return new String(data, StandardCharsets.UTF_8);
    }
}