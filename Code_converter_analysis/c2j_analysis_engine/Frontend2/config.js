// Frontend Configuration - Environment-based API routing
// This file allows the frontend to work with different backends dynamically

// Get API base URL from environment or use default
const getApiBaseUrl = () => {
    // Check for environment variable (set at build/runtime)
    if (window.API_BASE_URL) {
        return window.API_BASE_URL;
    }
    
    // Check for config in window (injected by nginx/server)
    if (window.APP_CONFIG && window.APP_CONFIG.API_BASE_URL) {
        return window.APP_CONFIG.API_BASE_URL;
    }
    
    // Default fallback - use relative path so nginx routes correctly
    // In Docker, this will be /api/v1 (routed by nginx)
    // For local dev, can use http://localhost:8000/api/v1
    return '/api/v1';
};

// Conversion type configuration - COBOL to Java only
const CONVERSION_TYPES = {
    'cobol-java': {
        id: 'cobol-java',
        name: 'COBOL to Java',
        description: 'Convert COBOL programs to Java code',
        fileExtensions: ['.cob', '.cbl', '.cobol', '.jcl', '.cpy', '.ccp', '.sqb', '.pco'],
        apiPrefix: '/cobol',  // Routes to /api/v1/cobol/...
        icon: '☕',
        color: '#F89820'
    }
};

// Get current conversion type from localStorage or default
const getCurrentConversionType = () => {
    const saved = localStorage.getItem('conversion_type');
    if (saved && CONVERSION_TYPES[saved]) {
        return CONVERSION_TYPES[saved];
    }
    // Default to COBOL to Java
    return CONVERSION_TYPES['cobol-java'];
};

// Set current conversion type
const setCurrentConversionType = (typeId) => {
    if (CONVERSION_TYPES[typeId]) {
        localStorage.setItem('conversion_type', typeId);
        return true;
    }
    return false;
};

// Export configuration
window.APP_CONFIG = window.APP_CONFIG || {};
window.APP_CONFIG.API_BASE_URL = getApiBaseUrl();
window.APP_CONFIG.CONVERSION_TYPES = CONVERSION_TYPES;
window.APP_CONFIG.getCurrentConversionType = getCurrentConversionType;
window.APP_CONFIG.setCurrentConversionType = setCurrentConversionType;

