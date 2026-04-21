#!/bin/bash
# Test script for COBOL Banking Application

echo "==================================="
echo "COBOL Banking Application Test"
echo "==================================="
echo ""

# Clean up any existing data files
rm -f ACCOUNTS.DAT TRANSACTIONS.DAT

echo "Test 1: Create two accounts"
echo "----------------------------"
echo -e "1\n1234567890\nJohn Doe\n1\n9876543210\nJane Smith\n6" | ./BANKING

echo ""
echo "Test 2: Deposit to both accounts"
echo "---------------------------------"
echo -e "2\n1234567890\n500.00\n2\n9876543210\n1000.00\n6" | ./BANKING

echo ""
echo "Test 3: Withdraw from first account"
echo "------------------------------------"
echo -e "3\n1234567890\n150.00\n6" | ./BANKING

echo ""
echo "Test 4: Check balances"
echo "----------------------"
echo -e "4\n1234567890\n4\n9876543210\n6" | ./BANKING

echo ""
echo "Test 5: View transaction history"
echo "---------------------------------"
echo -e "5\n1234567890\n6" | ./BANKING

echo ""
echo "Test 6: Test insufficient funds"
echo "--------------------------------"
echo -e "3\n1234567890\n10000.00\n6" | ./BANKING

echo ""
echo "Test 7: Test invalid account"
echo "-----------------------------"
echo -e "4\n9999999999\n6" | ./BANKING

echo ""
echo "==================================="
echo "All tests completed!"
echo "==================================="
