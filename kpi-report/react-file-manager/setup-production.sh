#!/bin/bash

echo "🚀 Starting Production React TypeScript File Manager..."
echo "==========================================================="

# Check if we're in the correct directory
if [ ! -f "package.json" ]; then
    echo "❌ Error: Please run this script from the react-file-manager root directory"
    exit 1
fi

echo "📦 Installing dependencies..."

# Install backend dependencies
echo "  → Installing backend dependencies..."
cd backend
if [ ! -d "node_modules" ]; then
    npm install
fi
cd ..

# Install frontend dependencies  
echo "  → Installing frontend dependencies..."
cd frontend
if [ ! -d "node_modules" ]; then
    npm install
fi
cd ..

echo "🔧 Building frontend for production..."
cd frontend
npm run build
cd ..

echo "✅ Setup complete!"
echo ""
echo "🌟 Applications ready:"
echo "  • Backend API: http://localhost:5000"
echo "  • Frontend App: http://localhost:3000"
echo ""
echo "📋 Next steps:"
echo "  1. Configure FTP settings in backend/server.js"
echo "  2. Run './start-production.sh' to start both services"
echo "  3. Open http://localhost:3000 in your browser"
echo ""
echo "📁 File Manager Features:"
echo "  ✓ Browse FTP files by date (hourly/daily)"
echo "  ✓ Download individual files"
echo "  ✓ Bulk download selected files as ZIP"
echo "  ✓ Real-time file size and date display"
echo "  ✓ Full TypeScript type safety"
echo ""