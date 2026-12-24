#!/bin/bash
# Quick test script to verify the project is working

set -e  # Exit on error

echo "🧪 Running Project Capture Tests"
echo "================================"

# Check Python version
echo -e "\n📌 Python version:"
python3 --version

# Create virtual environment if it doesn't exist
if [ ! -d "venv" ]; then
    echo -e "\n🔧 Creating virtual environment..."
    python3 -m venv venv
fi

# Activate virtual environment
echo -e "\n🔄 Activating virtual environment..."
source venv/bin/activate

# Upgrade pip
echo -e "\n⬆️  Upgrading pip..."
pip install --upgrade pip >/dev/null 2>&1

# Install in development mode
echo -e "\n📦 Installing package in development mode..."
pip install -e . >/dev/null 2>&1

# Run a simple capture test
echo -e "\n🔍 Testing basic capture functionality..."
python examples/quick_start.py

# Test with progress callback
echo -e "\n🚀 Testing progress callback..."
python examples/progress_demo.py

# Check if CLI works
echo -e "\n💻 Testing CLI entry point..."
./project_capture --help

echo -e "\n✨ All tests completed!"
