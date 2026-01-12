# FTP File Manager

A React TypeScript-based file manager application for viewing and downloading files from FTP server's Hourly and Daily folders.

## Features

- 📁 **View Files**: Browse files from FTP server's Hourly and Daily folders
- 📥 **Single Download**: Download individual files directly to browser
- 📦 **Multi Download**: Select multiple files and download as ZIP
- ✅ **Bulk Selection**: Select all files in a folder or across all folders
- 🔄 **Real-time Refresh**: Refresh file lists from FTP server
- 📊 **Statistics**: View file counts and selection status
- 📱 **Responsive Design**: Works on desktop, tablet, and mobile
- 🛡️ **Type Safety**: Built with TypeScript for better development experience

## Tech Stack

- **Frontend**: React 18 + TypeScript
- **Backend**: Node.js + Express.js
- **UI**: Custom CSS with responsive design
- **Icons**: Lucide React
- **File Operations**: FTP library + Archiver for ZIP downloads

## Project Structure

```
react-file-manager/
├── backend/                 # Node.js Express API
│   ├── server.js           # Main server file
│   ├── package.json        # Backend dependencies
│   └── .env               # Backend configuration
├── frontend/               # React TypeScript application
│   ├── src/
│   │   ├── components/
│   │   │   └── ViewManagedFile.tsx  # Main component
│   │   ├── types/
│   │   │   └── index.ts    # TypeScript type definitions
│   │   ├── utils/
│   │   │   └── index.ts    # Utility functions
│   │   ├── App.tsx
│   │   ├── index.tsx
│   │   ├── index.css      # Styles
│   │   └── react-app-env.d.ts  # TypeScript declarations
│   ├── public/
│   │   └── index.html
│   ├── tsconfig.json      # TypeScript configuration
│   └── package.json       # Frontend dependencies
└── README.md
```

## Installation & Setup

### Prerequisites
- Node.js 16+ installed
- Access to FTP server
- Port 3000 (frontend) and 5000 (backend) available

### Backend Setup

1. Navigate to backend directory:
```bash
cd react-file-manager/backend
```

2. Install dependencies:
```bash
npm install
```

3. Configure environment variables in `.env`:
```env
FTP_HOST=192.168.68.60
FTP_USERNAME=nybsys
FTP_PASSWORD=NybSys123!
FTP_PORT=21
FTP_MERGE_OUTPUT_DIR=/Mahadi/csv_merge_output
PORT=5000
CORS_ORIGIN=http://localhost:3000
```

4. Start backend server:
```bash
npm start
# or for development with auto-restart:
npm run dev
```

Backend will run on http://localhost:5000

### Frontend Setup

1. Navigate to frontend directory:
```bash
cd react-file-manager/frontend
```

2. Install dependencies:
```bash
npm install
```

3. Start React development server:
```bash
npm start
```

Frontend will run on http://localhost:3000

## Usage

1. **View Files**: The application automatically loads files from FTP server's Hourly and Daily folders
2. **Download Single File**: Click the download button next to any file
3. **Select Files**: Use checkboxes to select individual files or entire folders
4. **Download Multiple**: Click "Download Selected" to get a ZIP file with all selected files
5. **Refresh**: Click "Refresh" to reload files from FTP server

## API Endpoints

### `GET /api/files`
- Returns files from Hourly and Daily folders
- Response: `{ hourly: [...], daily: [...], totalFiles: number }`

### `GET /api/download/:folder/:filename`
- Downloads a single file
- Folder: 'Hourly' or 'Daily'
- Returns file stream

### `POST /api/download-multiple`
- Downloads multiple files as ZIP
- Body: `{ files: [{ folder, name }, ...] }`
- Returns ZIP file stream

### `GET /api/health`
- Health check endpoint
- Returns server status and configuration

## Configuration

### FTP Settings
Update `backend/.env` with your FTP server details:
- `FTP_HOST`: FTP server hostname/IP
- `FTP_USERNAME`: FTP username
- `FTP_PASSWORD`: FTP password
- `FTP_PORT`: FTP port (default: 21)
- `FTP_MERGE_OUTPUT_DIR`: Base directory path on FTP server

### Server Settings
- `PORT`: Backend server port (default: 5000)
- `CORS_ORIGIN`: Frontend URL for CORS (default: http://localhost:3000)

## Development

### Backend Development
```bash
cd backend
npm run dev  # Auto-restart on changes
```

### Frontend Development
```bash
cd frontend
npm start  # Hot reload enabled
```

### Building for Production
```bash
cd frontend
npm run build
```

## Troubleshooting

### Common Issues

1. **FTP Connection Failed**
   - Verify FTP credentials in `backend/.env`
   - Check FTP server is accessible
   - Ensure firewall allows FTP connections

2. **Files Not Loading**
   - Check FTP directory paths exist
   - Verify folder permissions on FTP server
   - Check backend console for error logs

3. **Download Failures**
   - Ensure files exist on FTP server
   - Check file permissions
   - Verify network connectivity

4. **CORS Errors**
   - Update `CORS_ORIGIN` in backend `.env`
   - Ensure frontend and backend URLs match

### Debug Mode
Enable detailed logging in backend by adding to `server.js`:
```javascript
// Add after other middleware
app.use((req, res, next) => {
  console.log(`${req.method} ${req.path}`, req.body);
  next();
});
```

## Security Notes

- Store FTP credentials securely in `.env` file
- Don't commit `.env` files to version control
- Use environment variables in production
- Consider adding authentication for production use

## Dependencies

### Backend
- Express.js - Web framework
- FTP - FTP client library
- Archiver - ZIP file creation
- CORS - Cross-origin request handling
- dotenv - Environment variable loading

### Frontend
- React 18 - UI framework
- Lucide React - Icons
- Axios - HTTP client (via proxy)

## License

MIT License - Feel free to modify and use as needed.