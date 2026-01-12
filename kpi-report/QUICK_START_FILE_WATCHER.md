# Quick Start Guide - XML File Watcher

## Prerequisites
- Python 3.8+
- All dependencies from `requirements.txt` installed
- FTP server credentials
- Access to FTP server with XML files

## Setup

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure FTP Settings

Create a `file_watcher_config.json` file:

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

## Usage Options

### Option 1: Run via FastAPI Server (Recommended)

**Start the FastAPI server:**
```bash
uvicorn main:app --reload
```

**Start the file watcher via API:**
```bash
curl -X POST "http://localhost:8000/fileWatcher/start" \
  -H "Content-Type: application/json" \
  -d @file_watcher_config.json
```

**Check status:**
```bash
curl http://localhost:8000/fileWatcher/status
```

**Stop the watcher:**
```bash
curl -X POST http://localhost:8000/fileWatcher/stop
```

### Option 2: Run as Standalone Script

**Continuous monitoring:**
```bash
python run_file_watcher.py --config file_watcher_config.json
```

**Run once (for testing or scheduled tasks):**
```bash
python run_file_watcher.py --config file_watcher_config.json --once
```

**With command-line arguments:**
```bash
python run_file_watcher.py \
  --ftp-host ftp.example.com \
  --ftp-username user \
  --ftp-password pass \
  --source-dir /xml_files \
  --output-dir /csv_files \
  --interval 60
```

### Option 3: Test Run

**Test with a single scan cycle via API:**
```bash
curl -X POST "http://localhost:8000/fileWatcher/run-once" \
  -H "Content-Type: application/json" \
  -d @file_watcher_config.json
```

## Monitoring

### Check Status
```bash
curl http://localhost:8000/fileWatcher/status
```

### View Processed Files
```bash
curl http://localhost:8000/fileWatcher/processed-files
```

### Check Logs
```bash
# If running standalone
tail -f file_watcher.log

# If running via FastAPI
# Check console output or uvicorn logs
```

## File Processing Flow

1. **Input**: XML files in FTP source directory
   - Format: `A20251227.0000--600-0005--600_2C7AF4.00103000345.xml`

2. **Processing**: 
   - Downloads XML file
   - Parses counter data
   - Groups by cellIdentity
   - Creates CSV files

3. **Output**: CSV files in FTP output directory
   - Format: `00103000345_2C7AF4_cell26523429_2025-12-27_00-00_to_2025-12-27_00-05.csv`
   - Multiple CSV files per XML if multiple cellIdentity values exist

## Example Workflow

### Step 1: Start the service
```bash
# Start FastAPI server
uvicorn main:app --host 0.0.0.0 --port 8000

# In another terminal, start file watcher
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

### Step 2: Monitor progress
```bash
# Check status
curl http://localhost:8000/fileWatcher/status

# View processed files
curl http://localhost:8000/fileWatcher/processed-files
```

### Step 3: Stop when done
```bash
curl -X POST http://localhost:8000/fileWatcher/stop
```

## Troubleshooting

### Problem: "Connection refused" to FTP server
**Solution:** 
- Verify FTP host and port are correct
- Check firewall settings
- Test FTP connection manually: `ftp ftp.example.com`

### Problem: "Authentication failed"
**Solution:**
- Verify username and password
- Check if FTP user account is active

### Problem: "No new files found"
**Solution:**
- Check if XML files exist in source directory
- Verify files haven't been processed already: `/fileWatcher/processed-files`
- Check if filename format matches expected pattern

### Problem: "Permission denied" when uploading CSV
**Solution:**
- Verify FTP user has write permissions in output directory
- Check if output directory exists or can be created

### Problem: Files are being reprocessed
**Solution:**
- Check if `processed_files.json` is being saved correctly
- Don't delete the tracking file unless you want to reprocess files
- Use `/fileWatcher/reset-tracking` API to intentionally clear tracking

## Production Deployment

### As a System Service (Linux/systemd)

Create `/etc/systemd/system/xml-file-watcher.service`:

```ini
[Unit]
Description=XML File Watcher Service
After=network.target

[Service]
Type=simple
User=your-user
WorkingDirectory=/path/to/kpi-report
ExecStart=/usr/bin/python3 run_file_watcher.py --config file_watcher_config.json
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Enable and start:
```bash
sudo systemctl enable xml-file-watcher
sudo systemctl start xml-file-watcher
sudo systemctl status xml-file-watcher
```

### As a Scheduled Task (Windows)

Create a batch file `run_watcher.bat`:
```batch
@echo off
cd /d E:\Mahadi\AllProject\nms-kpi-generator\kpi-report
call venv\Scripts\activate.bat
python run_file_watcher.py --config file_watcher_config.json --once
```

Schedule in Task Scheduler:
- Run every 5-10 minutes
- Use `--once` flag to run and exit

### Docker Container

```dockerfile
FROM python:3.9-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

CMD ["python", "run_file_watcher.py", "--config", "file_watcher_config.json"]
```

Build and run:
```bash
docker build -t xml-file-watcher .
docker run -d --name watcher -v $(pwd)/processed_files.json:/app/processed_files.json xml-file-watcher
```

## Security Best Practices

1. **Store credentials securely:**
   - Use environment variables
   - Don't commit config files with credentials to Git
   - Use `.env` files (add to `.gitignore`)

2. **Use encrypted FTP:**
   - Modify code to use `ftplib.FTP_TLS` instead of `ftplib.FTP`
   - Ensure server supports FTPS

3. **Limit permissions:**
   - FTP user should only have access to necessary directories
   - Use read-only access for source directory if possible

4. **Monitor logs:**
   - Regularly check logs for errors or security issues
   - Set up log rotation

## Support

For issues or questions:
- Check the full documentation: `FILE_WATCHER_README.md`
- Review error logs
- Verify FTP connectivity manually
- Test with `--once` flag first before continuous operation
