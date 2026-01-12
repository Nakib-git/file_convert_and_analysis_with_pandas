# XML File Watcher Implementation Summary

## Overview
A complete file watcher system has been implemented to monitor an FTP server for new XML files, process them to extract performance counter data grouped by cellIdentity, and generate CSV files that are uploaded back to the FTP server.

## Files Created

### 1. Core Service
**`services/xml_file_watcher.py`** - Main file watcher service
- `XMLFileWatcher` class with full functionality
- FTP connection and file management
- XML parsing using 3GPP namespace
- CSV generation grouped by cellIdentity
- Processing tracking to prevent duplicates
- Background thread support

### 2. API Router
**`api/file_watcher_router.py`** - FastAPI REST endpoints
- `POST /fileWatcher/start` - Start the watcher
- `POST /fileWatcher/stop` - Stop the watcher
- `GET /fileWatcher/status` - Get current status
- `POST /fileWatcher/run-once` - Test run
- `GET /fileWatcher/processed-files` - List processed files
- `DELETE /fileWatcher/reset-tracking` - Reset tracking

### 3. Standalone Runner
**`run_file_watcher.py`** - Command-line script
- Run without FastAPI server
- Support for config files and CLI arguments
- `--once` flag for scheduled tasks
- Proper logging to file and console

### 4. Configuration & Documentation
- **`file_watcher_config_example.json`** - Configuration template
- **`FILE_WATCHER_README.md`** - Complete documentation
- **`QUICK_START_FILE_WATCHER.md`** - Quick start guide
- **`test_file_watcher.py`** - Testing utilities

### 5. Integration
**`main.py`** - Updated to include file_watcher_router

## Key Features

### 1. Intelligent File Tracking
- Maintains `processed_files.json` to track processed files
- Prevents reprocessing of already handled files
- Persistent across service restarts
- Manual reset option available

### 2. Filename Parsing
Extracts metadata from filenames:
```
A20251227.0000--600-0005--600_2C7AF4.00103000345
```
Extracts:
- Serial number: `00103000345`
- Site name: `2C7AF4` (from `600_2C7AF4`, uses only part after underscore)
- Date: `20251227`
- Start time: `0000`

### 3. XML Processing
- Parses 3GPP standard XML format
- Extracts namespace: `http://www.3gpp.org/ftp/specs/archive/32_series/32.435#measCollec`
- Gets datetime from `granPeriod` (beginTime/endTime)
- Extracts cellIdentity from `measObjLdn` (e.g., `LNCEL-1`)
- Retrieves all performance counters

### 4. CSV Generation
Creates separate CSV files for each cellIdentity:
```
00103000345_2C7AF4_cell26523429_2025-12-27_00-00_to_2025-12-27_00-05.csv
00103000345_2C7AF4_cell26523430_2025-12-27_00-00_to_2025-12-27_00-05.csv
```

**Note:** One XML file can generate multiple CSV files (one per unique cellIdentity)

CSV structure:
- cellIdentity
- measObjLdn (full measurement object LDN)
- serial_number
- site_name
- beginTime
- endTime
- All performance counters from XML

### 5. FTP Operations
- Downloads XML files from source directory
- Creates output directory if needed
- Uploads CSV files to output directory
- Handles connection errors gracefully
- Automatic reconnection on failures

### 6. Error Handling
- Comprehensive logging
- Graceful error recovery
- Continues processing other files on individual failures
- Detailed error messages for troubleshooting

## Usage Examples

### Option 1: Via FastAPI (Recommended)

```bash
# Start server
uvicorn main:app --reload

# Start file watcher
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

# Check status
curl http://localhost:8000/fileWatcher/status

# Stop
curl -X POST http://localhost:8000/fileWatcher/stop
```

### Option 2: Standalone

```bash
# Continuous monitoring
python run_file_watcher.py --config file_watcher_config.json

# Single run (for testing)
python run_file_watcher.py --config file_watcher_config.json --once
```

### Option 3: Testing

```bash
# Generate test XML files
python test_file_watcher.py generate 10

# Test filename parsing
python test_file_watcher.py test-filename

# Test XML parsing
python test_file_watcher.py test-xml
```

## Configuration

Create `file_watcher_config.json`:

```json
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

## Processing Flow

```
1. Connect to FTP server
   ↓
2. List XML files in source directory
   ↓
3. Filter out already processed files
   ↓
4. For each new XML file:
   a. Parse filename → extract metadata
   b. Download file from FTP
   c. Parse XML → extract counters & cellIdentity
   d. Group data by cellIdentity
   e. Create CSV file for each cell
   f. Upload CSV files to FTP
   g. Mark file as processed
   ↓
5. Save processed files list
   ↓
6. Wait for polling interval
   ↓
7. Repeat from step 2
```

## Integration with Existing Code

The file watcher reuses existing functions from `ftp_counter_router.py`:
- Uses same XML parsing logic (3GPP namespace)
- Compatible with existing counter extraction
- Follows same FTP connection pattern
- Integrates seamlessly with FastAPI app

## Production Deployment

### As System Service (Linux)
```bash
sudo systemctl enable xml-file-watcher
sudo systemctl start xml-file-watcher
```

### As Scheduled Task (Windows)
Run with `--once` flag every 5-10 minutes

### As Docker Container
```bash
docker run -d xml-file-watcher
```

## Testing Before Production

1. **Generate test files:**
   ```bash
   python test_file_watcher.py generate 5 ./test_xml_files
   ```

2. **Upload to FTP server**

3. **Run once to test:**
   ```bash
   python run_file_watcher.py --config file_watcher_config.json --once
   ```

4. **Verify CSV files are created and uploaded**

5. **Start continuous monitoring:**
   ```bash
   python run_file_watcher.py --config file_watcher_config.json
   ```

## Monitoring & Maintenance

### Check Status
```bash
curl http://localhost:8000/fileWatcher/status
```

### View Processed Files
```bash
curl http://localhost:8000/fileWatcher/processed-files
```

### View Logs
```bash
tail -f file_watcher.log
```

### Reset Tracking (Reprocess All)
```bash
curl -X DELETE http://localhost:8000/fileWatcher/reset-tracking
```

## Security Considerations

1. **Credentials**: Store in environment variables or secure vault
2. **FTP Security**: Consider using FTPS (modify to use `FTP_TLS`)
3. **File Permissions**: Limit FTP user permissions
4. **Log Security**: Ensure logs don't expose sensitive data
5. **Access Control**: Protect API endpoints in production

## Performance Notes

- **Polling Interval**: Default 60 seconds (adjustable 10-3600)
- **Concurrent Processing**: Single-threaded to avoid FTP conflicts
- **Memory Usage**: Processes one file at a time
- **Scalability**: Can handle thousands of files
- **Network**: Depends on FTP connection speed

## Troubleshooting

Common issues and solutions documented in:
- `QUICK_START_FILE_WATCHER.md` - Basic troubleshooting
- `FILE_WATCHER_README.md` - Detailed error handling

## Next Steps

To start using the file watcher:

1. ✅ Code is ready to use
2. Configure FTP credentials in `file_watcher_config.json`
3. Test with sample files using `test_file_watcher.py`
4. Run once to verify: `python run_file_watcher.py --config file_watcher_config.json --once`
5. Start continuous monitoring or integrate with your FastAPI app
6. Monitor logs and processed files

## Support Files

- Configuration: `file_watcher_config_example.json`
- Documentation: `FILE_WATCHER_README.md`
- Quick Start: `QUICK_START_FILE_WATCHER.md`
- Testing: `test_file_watcher.py`
- Tracking: `processed_files.json` (auto-created)
- Logs: `file_watcher.log` (auto-created)
