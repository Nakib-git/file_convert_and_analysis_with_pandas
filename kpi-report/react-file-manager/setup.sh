#!/bin/bash

# FTP File Manager Setup Script
# This script sets up both backend and frontend applications

echo "🚀 Setting up FTP File Manager..."

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Function to print colored output
print_status() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Check if Node.js is installed
if ! command -v node &> /dev/null; then
    print_error "Node.js is not installed. Please install Node.js 16+ first."
    exit 1
fi

print_status "Node.js version: $(node --version)"

# Check if npm is installed
if ! command -v npm &> /dev/null; then
    print_error "npm is not installed. Please install npm first."
    exit 1
fi

print_status "npm version: $(npm --version)"

# Setup Backend
print_status "Setting up backend..."
cd backend

if [ ! -f "package.json" ]; then
    print_error "Backend package.json not found. Make sure you're in the correct directory."
    exit 1
fi

print_status "Installing backend dependencies..."
npm install

if [ $? -ne 0 ]; then
    print_error "Failed to install backend dependencies"
    exit 1
fi

# Check if .env file exists
if [ ! -f ".env" ]; then
    print_warning ".env file not found in backend directory"
    print_status "Creating .env template..."
    cp .env.example .env 2>/dev/null || echo "Please configure .env file with your FTP settings"
fi

print_status "Backend setup complete!"

# Setup Frontend
print_status "Setting up frontend..."
cd ../frontend

if [ ! -f "package.json" ]; then
    print_error "Frontend package.json not found. Make sure you're in the correct directory."
    exit 1
fi

print_status "Installing frontend dependencies..."
npm install

if [ $? -ne 0 ]; then
    print_error "Failed to install frontend dependencies"
    exit 1
fi

print_status "Frontend setup complete!"

# Return to root directory
cd ..

echo
print_status "🎉 Setup complete!"
echo
echo "To start the application:"
echo
echo "1. Start Backend (Terminal 1):"
echo "   cd backend && npm start"
echo
echo "2. Start Frontend (Terminal 2):"
echo "   cd frontend && npm start"
echo
echo "3. Open browser:"
echo "   http://localhost:3000"
echo
print_warning "Make sure to configure your FTP settings in backend/.env before starting!"
echo