#!/bin/bash

echo "🚀 Starting React TypeScript File Manager Services..."
echo "====================================================="

# Check if we're in the correct directory
if [ ! -f "package.json" ]; then
    echo "❌ Error: Please run this script from the react-file-manager root directory"
    exit 1
fi

echo "🔧 Starting services..."

# Start backend in background
echo "  → Starting backend API server (port 5000)..."
cd backend
npm start &
BACKEND_PID=$!
cd ..

# Wait a moment for backend to start
sleep 3

# Start frontend
echo "  → Starting frontend development server (port 3000)..."
cd frontend
npm start &
FRONTEND_PID=$!
cd ..

echo ""
echo "✅ Services started successfully!"
echo ""
echo "🌐 Access your applications:"
echo "  • Frontend: http://localhost:3000"
echo "  • Backend API: http://localhost:5000"
echo ""
echo "📊 Process IDs:"
echo "  • Backend: $BACKEND_PID"
echo "  • Frontend: $FRONTEND_PID"
echo ""
echo "⏹️  To stop services:"
echo "    Press Ctrl+C or run: kill $BACKEND_PID $FRONTEND_PID"
echo ""
echo "📱 Features available:"
echo "  ✓ FTP file browsing with TypeScript safety"
echo "  ✓ Individual file downloads"
echo "  ✓ Bulk ZIP downloads"
echo "  ✓ Real-time file management"
echo ""

# Keep script running
wait