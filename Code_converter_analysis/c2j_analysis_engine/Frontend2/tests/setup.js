// Jest setup file
// Add any global test setup here

// Mock console methods to reduce noise in tests
global.console = {
  ...console,
  // Uncomment to suppress console output in tests
  // log: jest.fn(),
  // debug: jest.fn(),
  // info: jest.fn(),
  // warn: jest.fn(),
  // error: jest.fn(),
};

// Add custom matchers if needed
expect.extend({
  toHaveClass(element, className) {
    const pass = element.classList.contains(className);
    return {
      pass,
      message: () => 
        pass
          ? `Expected element not to have class "${className}"`
          : `Expected element to have class "${className}"`
    };
  }
});
