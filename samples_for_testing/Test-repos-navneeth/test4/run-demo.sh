#!/bin/bash
#########################################################################
# SCRIPT TO COMPILE AND RUN THE GNUCOBOL ACCOUNT INQUIRY DEMO          #
#########################################################################

echo "=========================================="
echo "GnuCOBOL Account Inquiry Demo Setup"
echo "=========================================="
echo ""

# Check if GnuCOBOL is installed
if ! command -v cobc &> /dev/null; then
    echo "ERROR: GnuCOBOL is not installed."
    echo ""
    echo "To install on macOS, run:"
    echo "  brew install gnucobol"
    echo ""
    exit 1
fi

echo "GnuCOBOL found: $(cobc --version | head -n 1)"
echo ""

# Clean up old files
echo "Cleaning up old files..."
rm -f create-test-data ACCTINQ-SCREEN ACCOUNTS.DAT ACCOUNTS.DAT.idx
echo ""

# Compile the test data creation program
echo "Compiling test data creation program..."
cobc -x -free create-test-data.cbl
if [ $? -ne 0 ]; then
    echo "ERROR: Failed to compile create-test-data.cbl"
    exit 1
fi
echo "✓ Test data program compiled successfully"
echo ""

# Create test data
echo "Creating test account data..."
./create-test-data
if [ $? -ne 0 ]; then
    echo "ERROR: Failed to create test data"
    exit 1
fi
echo ""

# Compile the main inquiry program
echo "Compiling account inquiry program..."
cobc -x -free ACCTINQ-SCREEN.cbl
if [ $? -ne 0 ]; then
    echo "ERROR: Failed to compile ACCTINQ-SCREEN.cbl"
    exit 1
fi
echo "✓ Account inquiry program compiled successfully"
echo ""

echo "=========================================="
echo "Setup Complete!"
echo "=========================================="
echo ""
echo "Test Account Numbers:"
echo "  1234567890 - JOHN DOE (Checking, Active)"
echo "  9876543210 - JANE SMITH (Savings, Active)"
echo "  5555555555 - ACME CORPORATION (Business, Active)"
echo "  1111111111 - BOB JOHNSON (Checking, Frozen)"
echo "  7777777777 - MARY WILLIAMS (Savings, Active)"
echo ""
echo "Try invalid inputs:"
echo "  - ABC123 (non-numeric)"
echo "  - 0000000000 (not found)"
echo "  - (blank input)"
echo ""
echo "Starting the application..."
echo "Press ENTER to continue..."
read

# Run the program
./ACCTINQ-SCREEN
