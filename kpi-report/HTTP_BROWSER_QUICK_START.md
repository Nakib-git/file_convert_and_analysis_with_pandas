# HTTP File Browser XML File Watcher - Quick Start Guide

## Overview

The HTTP Browser File Watcher monitors an HTTP File Browser server for new XML files, processes them to extract counter data, and generates CSV files organized by serial number, site, datetime, and cellIdentity.

## Features

- ✅ Multi-threaded processing for handling millions of XML files
- ✅ Session management with automatic reconnection
- ✅ Retry logic with exponential backoff
- ✅ Circuit breaker pattern to handle server failures
- ✅ `processed_files.json` tracking to avoid duplicate processing
- ✅ Same business logic as FTP and local mode
- ✅ Thread-safe CSV file creation with collision detection

## Prerequisites

1. Python 3.8 or higher
2. HTTP File Browser server with API access
3. Required Python packages (see requirements.txt)

## Configuration

Add the following to your `.env` file:

```env
# HTTP File Browser Configuration
FILE_BROWSER_URL=http://192.168.68.63:9000/
FILE_BROWSER_USERNAME=nybsys
FILE_BROWSER_PASSWORD=NybSys@1234!
HTTP_TIMEOUT=30

# Directories
BROWSER_UPLOAD_DIR=nybsys/test_xml
BROWSER_OUTPUT_DIR=nybsys/csv_output
```

## Installation

1. Install required dependencies:
```bash
pip install requests
# Or install all requirements
pip install -r requirements.txt
```

2. Ensure logs directory exists:
```bash
mkdir logs
```

## Running the Watcher

### Method 1: Standalone Script (Recommended)

Run the HTTP Browser file watcher directly:

```bash
python run_http_browser_watcher.py
```

### Method 2: Via API

If running the FastAPI application, use the HTTP Browser API endpoints:

```bash
# Start the main application
uvicorn main:app --reload

# Then use API endpoints:
# Start watcher: POST http://localhost:8000/http-browser/start
# Stop watcher: POST http://localhost:8000/http-browser/stop
# Get status: GET http://localhost:8000/http-browser/status
# Test connection: POST http://localhost:8000/http-browser/test-connection
```

### Method 3: Programmatic Usage

```python
from services.http_browser_file_watcher import HTTPBrowserFileWatcher
import os
from dotenv import load_dotenv

load_dotenv()

watcher = HTTPBrowserFileWatcher(
    browser_url=os.getenv('FILE_BROWSER_URL'),
    browser_username=os.getenv('FILE_BROWSER_USERNAME'),
    browser_password=os.getenv('FILE_BROWSER_PASSWORD'),
    browser_upload_dir=os.getenv('BROWSER_UPLOAD_DIR'),
    browser_output_dir=os.getenv('BROWSER_OUTPUT_DIR'),
    http_timeout=30,
    max_workers=3,
    batch_size=25
)

# Start in background thread
watcher.start()

# Or run in main thread (blocking)
# watcher.watch()
```

## How It Works

### 1. Authentication
- Authenticates with File Browser using username/password
- Receives authentication token for subsequent requests
- Automatically re-authenticates if token expires

### 2. File Discovery
- Lists all XML files in the configured upload directory
- Filters out already processed files (tracked in `processed_files.json`)
- Processes new files in configurable batches

### 3. XML Processing
- Downloads XML file from File Browser
- Parses XML to extract counter data
- Organizes data by cellIdentity (one CSV per cell)

### 4. CSV Generation
- Creates CSV files with format: `{serial}_{site}_{cellId}_{datetime}.csv`
- Adds content hash for collision detection
- Thread-safe file creation prevents duplicates

### 5. Upload to File Browser
- Uploads CSV files to configured output directory
- Verifies file doesn't already exist before uploading
- Handles connection errors with automatic retry

### 6. Progress Tracking
- Marks successfully processed files in `processed_files.json`
- Saves progress periodically (every 30 seconds)
- Force-saves after each batch completion

## Architecture

```
┌─────────────────────────────────────────────┐
│     HTTP File Browser Server                │
│  ┌─────────────────┐  ┌──────────────────┐ │
│  │  Upload Dir     │  │  Output Dir      │ │
│  │  (XML files)    │  │  (CSV files)     │ │
│  └────────┬────────┘  └────────▲─────────┘ │
└───────────┼────────────────────┼────────────┘
            │                    │
      Download XML          Upload CSV
            │                    │
            ▼                    │
┌───────────────────────────────┴────────────┐
│  HTTP Browser File Watcher                 │
│  ┌──────────────────────────────────────┐  │
│  │  Multi-threaded Processing           │  │
│  │  - Thread Pool Executor              │  │
│  │  - Batch Processing                  │  │
│  │  - Session Management                │  │
│  └──────────────────────────────────────┘  │
│  ┌──────────────────────────────────────┐  │
│  │  XML Parser                          │  │
│  │  - Extract counters                  │  │
│  │  - Organize by cellIdentity          │  │
│  └──────────────────────────────────────┘  │
│  ┌──────────────────────────────────────┐  │
│  │  CSV Generator                       │  │
│  │  - Create per-cell CSV files         │  │
│  │  - Add metadata columns              │  │
│  └──────────────────────────────────────┘  │
└────────────────────────────────────────────┘
            │
            ▼
┌────────────────────────────────────────────┐
│  Local Tracking Files                      │
│  - processed_files.json                    │
│  - serial_site_mapping.json                │
└────────────────────────────────────────────┘
```

## Configuration Options

### Performance Tuning

```python
watcher = HTTPBrowserFileWatcher(
    # Number of concurrent worker threads
    max_workers=3,  # Increase for faster processing (2-10)
    
    # Number of files to process before saving progress
    batch_size=25,  # Smaller = more frequent saves
    
    # HTTP request timeout in seconds
    http_timeout=30,  # Increase for slow connections
    
    # Seconds between directory scans
    polling_interval=60,  # Decrease for more frequent checks
    
    # Maximum retry attempts for failed operations
    max_retries=5,
    
    # Initial delay between retries (exponential backoff)
    retry_delay=3
)
```

### Recommended Settings

For different scenarios:

**High Performance (Fast network, powerful server)**
```python
max_workers=10
batch_size=100
http_timeout=30
polling_interval=30
```

**Stable Performance (Moderate network)**
```python
max_workers=3
batch_size=25
http_timeout=30
polling_interval=60
```

**Conservative (Slow/unreliable network)**
```python
max_workers=2
batch_size=10
http_timeout=60
polling_interval=120
```

## Error Handling

### Circuit Breaker
If 10 consecutive HTTP failures occur, the watcher will pause operations for 5 minutes before retrying.

### Automatic Reconnection
- Expired authentication tokens are automatically renewed
- Network timeouts trigger exponential backoff retry
- Connection errors are logged and retried

### File Processing Errors
- Failed files are logged but don't stop processing
- Files that fail processing are NOT marked as processed
- They will be retried in the next scan cycle

## Monitoring

### Log Files
Check `logs/http_browser_watcher.log` for detailed operation logs:
- Connection status
- Files processed/failed
- Processing rate (files/second)
- Error messages and stack traces

### API Status Endpoint
```bash
curl http://localhost:8000/http-browser/status
```

Response:
```json
{
  "running": true,
  "processed_files_count": 1523,
  "pending_files_count": 15,
  "message": "HTTP Browser file watcher status retrieved successfully"
}
```

### Processed Files Tracking
```bash
# View processed files
curl http://localhost:8000/http-browser/processed-files?limit=10

# Clear processed files (use with caution!)
curl -X DELETE http://localhost:8000/http-browser/processed-files
```

## Troubleshooting

### Connection Issues

**Problem**: "Authentication failed"
```bash
# Solution: Verify credentials in .env file
# Test connection manually:
curl -X POST http://192.168.68.63:9000/api/login \
  -H "Content-Type: application/json" \
  -d '{"username":"nybsys","password":"NybSys@1234!"}'
```

**Problem**: "HTTP circuit breaker OPEN"
```bash
# Solution: Too many failures detected
# 1. Check network connectivity
# 2. Verify File Browser server is running
# 3. Wait 5 minutes for circuit breaker to reset
# 4. Restart the watcher
```

### Processing Issues

**Problem**: Files not being processed
```bash
# Check if files are already in processed_files.json
# Clear tracking file if needed (after stopping watcher):
rm processed_files.json
```

**Problem**: CSV files not appearing
```bash
# Verify output directory exists on File Browser
# Check watcher has write permissions
# Review logs for upload errors
```

### Performance Issues

**Problem**: Slow processing
```bash
# Solution 1: Increase max_workers
max_workers=5  # or higher

# Solution 2: Increase batch_size
batch_size=50  # or higher

# Solution 3: Reduce http_timeout if network is fast
http_timeout=15
```

## Comparison with FTP and Local Mode

| Feature | HTTP Browser | FTP Mode | Local Mode |
|---------|-------------|----------|------------|
| Authentication | Token-based | Username/Password | N/A |
| Connection Pooling | ✅ Yes | ❌ No | N/A |
| Auto-reconnect | ✅ Yes | ✅ Yes | N/A |
| Circuit Breaker | ✅ Yes | ✅ Yes | N/A |
| Multi-threading | ✅ Yes | ✅ Yes | ✅ Yes |
| Batch Processing | ✅ Yes | ✅ Yes | ✅ Yes |
| Progress Tracking | ✅ Yes | ✅ Yes | ✅ Yes |
| Business Logic | ✅ Same | ✅ Same | ✅ Same |

## API Endpoints

### Start Watcher
```bash
POST /http-browser/start
Content-Type: application/json

{
  "browser_url": "http://192.168.68.63:9000/",
  "browser_username": "nybsys",
  "browser_password": "NybSys@1234!",
  "browser_upload_dir": "nybsys/test_xml",
  "browser_output_dir": "nybsys/csv_output",
  "http_timeout": 30,
  "max_workers": 3,
  "batch_size": 25,
  "polling_interval": 60
}
```

### Stop Watcher
```bash
POST /http-browser/stop
```

### Get Status
```bash
GET /http-browser/status
```

### Test Connection
```bash
POST /http-browser/test-connection
```

### Get Configuration
```bash
GET /http-browser/config
```

## Best Practices

1. **Start with conservative settings** (max_workers=3, batch_size=25)
2. **Monitor logs regularly** to catch issues early
3. **Back up processed_files.json** periodically
4. **Test connection** before running large batches
5. **Use circuit breaker** to protect File Browser server
6. **Schedule processing** during off-peak hours if needed
7. **Clear processed_files.json** only when necessary

## Next Steps

- Run test to verify setup: `python test_http_browser_watcher.py`
- Start watcher: `python run_http_browser_watcher.py`
- Monitor logs: `tail -f logs/http_browser_watcher.log`
- Use API for control: See API Endpoints section

## Support

For issues or questions:
1. Check logs/http_browser_watcher.log
2. Verify .env configuration
3. Test connection with test-connection endpoint
4. Review this documentation

---

**Note**: This implementation uses the same business logic as FTP and local mode, ensuring consistency across all processing methods.
