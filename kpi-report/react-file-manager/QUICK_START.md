# 🚀 Quick Start Guide - FTP File Manager

## Overview
A complete React application for viewing and downloading files from your FTP server's Hourly and Daily folders.

## ✅ What's Included

### Backend (Node.js/Express)
- ✅ FTP connection handling
- ✅ File listing from Hourly/Daily folders  
- ✅ Single file download API
- ✅ Multiple file ZIP download API
- ✅ Error handling & logging

### Frontend (React)
- ✅ Modern, responsive UI
- ✅ File browser for Hourly/Daily folders
- ✅ Individual file downloads
- ✅ Multi-select with checkboxes
- ✅ Bulk download as ZIP
- ✅ Real-time file counts
- ✅ Mobile-friendly design

## 🛠️ Setup Instructions

### Step 1: Install Dependencies

**Windows:**
```cmd
cd react-file-manager
setup.bat
```

**Linux/Mac:**
```bash
cd react-file-manager
chmod +x setup.sh
./setup.sh
```

**Manual Setup:**
```bash
# Backend
cd react-file-manager/backend
npm install

# Frontend  
cd ../frontend
npm install
```

### Step 2: Configure FTP Settings

Edit `backend/.env`:
```env
FTP_HOST=192.168.68.60
FTP_USERNAME=nybsys
FTP_PASSWORD=NybSys123!
FTP_PORT=21
FTP_MERGE_OUTPUT_DIR=/Mahadi/csv_merge_output
```

### Step 3: Start the Application

**Option A: Run Both Together**
```bash
cd react-file-manager
npm install concurrently
npm start
```

**Option B: Run Separately**

Terminal 1 (Backend):
```bash
cd react-file-manager/backend
npm start
```

Terminal 2 (Frontend):
```bash
cd react-file-manager/frontend
npm start
```

### Step 4: Open Application

Visit: http://localhost:3000

## 📖 How to Use

1. **View Files**: Application loads files from FTP Hourly/Daily folders
2. **Download Single File**: Click download button next to any file
3. **Select Multiple Files**: Use checkboxes to select files
4. **Select All**: Use "Select All" for bulk selection
5. **Download ZIP**: Click "Download Selected" for multiple files
6. **Refresh**: Click "Refresh" to reload from FTP

## 🔧 Features

### File Management
- [x] Browse Hourly folder files
- [x] Browse Daily folder files  
- [x] Real-time file count display
- [x] File size and date information
- [x] Responsive table layout

### Download Options
- [x] Single file download (direct to browser)
- [x] Multiple file selection
- [x] ZIP download for selected files
- [x] Progress indication for downloads
- [x] Error handling for failed downloads

### User Experience
- [x] Modern, clean interface
- [x] Mobile responsive design
- [x] Loading states
- [x] Error messages
- [x] Success feedback
- [x] Keyboard shortcuts support

## 🌐 API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/files` | List all files from Hourly/Daily folders |
| GET | `/api/download/:folder/:filename` | Download single file |
| POST | `/api/download-multiple` | Download multiple files as ZIP |
| GET | `/api/health` | Health check |

## 📱 Screenshots Preview

The application includes:
- **Header**: Title and description
- **Stats Cards**: File counts for Hourly, Daily, Total, and Selected
- **Controls**: Refresh, Select All, Download Selected buttons
- **File Tables**: Separate tables for Hourly and Daily files
- **Checkboxes**: Individual and bulk selection options
- **Download Buttons**: Individual file download actions

## 🔐 Security Notes

- FTP credentials stored in `.env` (not committed to git)
- CORS protection configured
- File validation on download
- Error handling for invalid requests

## 📂 Project Structure

```
react-file-manager/
├── README.md              # Full documentation
├── QUICK_START.md         # This quick guide
├── setup.bat             # Windows setup
├── setup.sh              # Linux/Mac setup
├── package.json          # Root package (for running both)
├── backend/              # Node.js API
│   ├── server.js         # Main server
│   ├── package.json      # Backend deps
│   └── .env             # FTP config
└── frontend/            # React app
    ├── src/
    │   ├── components/
    │   │   └── ViewManagedFile.js  # Main component
    │   ├── App.js
    │   └── index.css    # Styles
    └── package.json     # Frontend deps
```

## 🚨 Troubleshooting

**FTP Connection Issues:**
- Verify FTP credentials in `backend/.env`
- Check FTP server accessibility
- Ensure firewall allows FTP connections

**Files Not Loading:**
- Check FTP directory paths exist
- Verify folder permissions
- Check backend console logs

**Download Failures:**
- Ensure files exist on FTP server
- Check file permissions
- Verify network connectivity

**Port Issues:**
- Default ports: Frontend (3000), Backend (5000)
- Change ports in `.env` if needed
- Ensure ports are not in use

## 🎯 Next Steps

1. Run the application
2. Test with your FTP server
3. Customize UI colors/styling if needed
4. Deploy to production if satisfied

## 📞 Support

Check the full README.md for detailed documentation and troubleshooting guide.

---

**Ready to start? Run the setup script and you'll be viewing your FTP files in minutes!**