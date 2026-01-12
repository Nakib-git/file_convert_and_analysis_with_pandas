# XML File Watcher Service

## Overview

The XML File Watcher service monitors an FTP server for new XML performance counter files, processes them to extract counter data organized by cellIdentity, and generates CSV files that are uploaded back to the FTP server.

## Features

- **Automatic File Detection**: Continuously monitors FTP directory for new XML files
- **Duplicate Prevention**: Tracks processed files to avoid reprocessing
- **Cell-Based Grouping**: Creates separate CSV files for each cellIdentity
- **Metadata Extraction**: Extracts serial number, site name, and datetime from filenames and XML content
- **FTP Integration**: Downloads XML files and uploads CSV files automatically
- **RESTful API**: Control and monitor the service via HTTP endpoints

## File Naming Convention

### Input XML Files
Format: `A{YYYYMMDD}.{HHMM}--{start_code}-{end_code}--{site_name}.{serial_number}`

Example: `A20251227.0000--600-0005--600_2C7AF4.00103000345`

Where:
- `20251227` = Date (Dec 27, 2025)
- `0000` = Start time (00:00)
- `0005` = End time (00:05)
- `600_2C7AF4` = Site name
- `00103000345` = Serial number

### Output CSV Files
Format: `{serial_number}_{site_name}_{cellIdentity}_{begin_datetime}_to_{end_datetime}.csv`

Example: `00103000345_2C7AF4_cell26523429_2025-12-27_00-00_to_2025-12-27_00-05.csv`

Note: 
- Site name is extracted as only the last part after underscore (e.g., `2C7AF4` from `600_2C7AF4`)
- cellIdentity is extracted from XML measObjLdn (e.g., `CellIdentity=26523429,SctpAssoc=1`)
- **One XML file can generate multiple CSV files** if it contains multiple cellIdentity values
- Each unique cellIdentity gets its own CSV file with same serial, site, and datetime

## Installation

No additional dependencies required beyond the existing project requirements.

## Configuration

The file watcher requires FTP credentials and directory paths:

```python
{
    "ftp_host": "your-ftp-server.com",
    "ftp_username": "your-username",
    "ftp_password": "your-password",
    "ftp_port": 21,
    "ftp_source_directory": "/xml_files",
    "ftp_output_directory": "/csv_files",
    "local_tracking_file": "processed_files.json",
    "polling_interval": 60
}
```

## API Endpoints

### 1. Start File Watcher
**POST** `/fileWatcher/start`

Starts the file watcher service in the background.

**Request Body:**
```json
{
    "ftp_host": "ftp.example.com",
    "ftp_username": "user",
    "ftp_password": "pass",
    "ftp_port": 21,
    "ftp_source_directory": "/xml_files",
    "ftp_output_directory": "/csv_files",
    "local_tracking_file": "processed_files.json",
    "polling_interval": 60
}
```

**Response:**
```json
{
    "status": "success",
    "message": "File watcher started successfully",
    "is_running": true,
    "config": {...},
    "processed_files_count": 0
}
```

### 2. Stop File Watcher
**POST** `/fileWatcher/stop`

Stops the running file watcher service.

**Response:**
```json
{
    "status": "success",
    "message": "File watcher stopped successfully",
    "is_running": false,
    "processed_files_count": 150
}
```

### 3. Get Status
**GET** `/fileWatcher/status`

Gets the current status of the file watcher.

**Response:**
```json
{
    "status": "success",
    "message": "File watcher is running",
    "is_running": true,
    "processed_files_count": 150,
    "config": {
        "ftp_host": "ftp.example.com",
        "ftp_source_directory": "/xml_files",
        "ftp_output_directory": "/csv_files",
        "polling_interval": 60
    }
}
```

### 4. Run Once (Testing)
**POST** `/fileWatcher/run-once`

Runs a single scan and process cycle without starting continuous monitoring.

**Request Body:** (same as `/start`)

**Response:**
```json
{
    "status": "success",
    "message": "Single scan completed successfully",
    "is_running": false,
    "processed_files_count": 5
}
```

### 5. Get Processed Files
**GET** `/fileWatcher/processed-files`

Returns list of all processed files.

**Response:**
```json
{
    "status": "success",
    "processed_files": [
        "A20251227.0000--600-0005--600_2C7AF4.00103000345.xml",
        "A20251227.0005--600-0010--600_2C7AF4.00103000345.xml"
    ],
    "count": 2
}
```

### 6. Reset Tracking
**DELETE** `/fileWatcher/reset-tracking`

Resets the processed files tracking (WARNING: Will reprocess all files!).

**Response:**
```json
{
    "status": "success",
    "message": "Processed files tracking has been reset"
}
```

## Usage Examples

### Using cURL

**Start the watcher:**
```bash
curl -X POST "http://localhost:8000/fileWatcher/start" \
  -H "Content-Type: application/json" \
  -d '{
    "ftp_host": "ftp.example.com",
    "ftp_username": "user",
    "ftp_password": "pass",
    "ftp_source_directory": "/xml_files",
    "ftp_output_directory": "/csv_files",
    "polling_interval": 60
  }'
```

**Check status:**
```bash
curl -X GET "http://localhost:8000/fileWatcher/status"
```

**Stop the watcher:**
```bash
curl -X POST "http://localhost:8000/fileWatcher/stop"
```

### Using Python

```python
import requests

# Configuration
config = {
    "ftp_host": "ftp.example.com",
    "ftp_username": "user",
    "ftp_password": "pass",
    "ftp_source_directory": "/xml_files",
    "ftp_output_directory": "/csv_files",
    "polling_interval": 60
}

# Start file watcher
response = requests.post(
    "http://localhost:8000/fileWatcher/start",
    json=config
)
print(response.json())

# Check status
response = requests.get("http://localhost:8000/fileWatcher/status")
print(response.json())

# Stop file watcher
response = requests.post("http://localhost:8000/fileWatcher/stop")
print(response.json())
```

## How It Works

1. **Scanning**: The service polls the FTP server at regular intervals (default: 60 seconds)

2. **File Detection**: Lists all `.xml` files in the source directory and filters out already processed files

3. **Metadata Extraction**: Parses filename to extract serial number, site name, and time information

4. **XML Processing**: 
   - Downloads XML file from FTP
   - Parses XML using 3GPP namespace
   - Extracts counter data and cellIdentity from measObjLdn
   - Groups data by cellIdentity

5. **CSV Generation**: Creates separate CSV files for each cellIdentity with all counter data

6. **Upload**: Uploads generated CSV files to FTP output directory

7. **Tracking**: Marks file as processed in local tracking file to prevent reprocessing

## CSV Output Structure

Each CSV file contains:
- `cellIdentity`: Extracted cell identifier
- `measObjLdn`: Full measurement object LDN
- `serial_number`: Device serial number
- `site_name`: Site identifier
- `beginTime`: Start datetime from XML
- `endTime`: End datetime from XML
- All performance counters from the XML file

Example CSV content:
```csv
cellIdentity,measObjLdn,serial_number,site_name,beginTime,endTime,RRC.AttConnEstab,RRC.SuccConnEstab,...
1,PLMN-001/001,MRBTS-1,LNBTS-1,LNCEL-1,00103000345,600_2C7AF4,2025-12-27T00:00:00-06:00,2025-12-27T00:05:00-06:00,100,98,...
```

## Tracking System

The service maintains a `processed_files.json` file locally to track which files have been processed:

```json
{
  "processed_files": [
    "A20251227.0000--600-0005--600_2C7AF4.00103000345.xml",
    "A20251227.0005--600-0010--600_2C7AF4.00103000345.xml"
  ],
  "last_updated": "2025-12-30T10:30:00"
}
```

This ensures that:
- Files are never processed twice
- Service can be stopped and restarted without data loss
- Manual reset is available if reprocessing is needed

## Error Handling

The service includes comprehensive error handling:
- **Connection Errors**: Logs FTP connection failures and retries on next cycle
- **Parse Errors**: Logs files that cannot be parsed and continues with other files
- **Upload Errors**: Logs failed uploads but marks file as processed to avoid retrying
- **Invalid Filenames**: Skips files with unexpected naming format

All errors are logged with detailed messages for troubleshooting.

## Standalone Usage

The file watcher can also be run as a standalone script:

```python
from services.xml_file_watcher import XMLFileWatcher

# Create watcher
watcher = XMLFileWatcher(
    ftp_host="ftp.example.com",
    ftp_username="user",
    ftp_password="pass",
    ftp_source_directory="/xml_files",
    ftp_output_directory="/csv_files",
    polling_interval=60
)

# Run once (for testing)
watcher.run_once()

# Or run continuously
watcher.start()

# Keep alive
import time
try:
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    watcher.stop()
```

## Troubleshooting

### Service won't start
- Check FTP credentials are correct
- Verify FTP server is accessible
- Check source directory exists on FTP server

### No files being processed
- Verify XML files exist in source directory
- Check if files have already been processed (see `/processed-files` endpoint)
- Review logs for parsing errors

### CSV files not appearing
- Check FTP output directory exists or can be created
- Verify FTP user has write permissions
- Check logs for upload errors

## Performance Considerations

- **Polling Interval**: Adjust based on expected file arrival frequency (minimum 10 seconds)
- **Batch Size**: Service processes all new files in each cycle
- **Memory Usage**: Each XML file is processed individually to minimize memory usage
- **Concurrency**: Single-threaded to avoid FTP connection issues

## Security Notes

- FTP credentials are stored in memory only
- Local tracking file contains only filenames (no sensitive data)
- Consider using FTPS for encrypted connections (modify FTP_TLS in code)
- Use environment variables for credentials in production
