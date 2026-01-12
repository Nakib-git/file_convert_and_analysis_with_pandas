# HTTP File Browser - Quick Reference

## 🚀 Quick Start

```bash
# 1. Test connection and functionality
python test_http_browser_watcher.py

# 2. Run the watcher
python run_http_browser_watcher.py
```

## 📝 Configuration (.env)

```env
FILE_BROWSER_URL=http://192.168.68.63:9000/
FILE_BROWSER_USERNAME=nybsys
FILE_BROWSER_PASSWORD=NybSys@1234!
HTTP_TIMEOUT=30
BROWSER_UPLOAD_DIR=nybsys/test_xml
BROWSER_OUTPUT_DIR=nybsys/csv_output
```

## 📡 API Commands

```bash
# Start watcher
curl -X POST http://localhost:8000/http-browser/start

# Stop watcher
curl -X POST http://localhost:8000/http-browser/stop

# Get status
curl http://localhost:8000/http-browser/status

# Test connection
curl -X POST http://localhost:8000/http-browser/test-connection

# View processed files
curl http://localhost:8000/http-browser/processed-files?limit=10

# Clear processed files (CAUTION!)
curl -X DELETE http://localhost:8000/http-browser/processed-files
```

## 🔍 Monitoring

```bash
# Watch logs
tail -f logs/http_browser_watcher.log

# Check processed count
cat processed_files.json | grep -o "\"" | wc -l

# Check FastAPI docs
# Visit: http://localhost:8000/docs
```

## ⚙️ Performance Settings

```python
# In run_http_browser_watcher.py or API request:

# Conservative (slow network)
max_workers=2, batch_size=10, http_timeout=60

# Balanced (recommended)
max_workers=3, batch_size=25, http_timeout=30

# Fast (high performance)
max_workers=10, batch_size=100, http_timeout=30
```

## 🔧 Common Tasks

### Clear Processed Files
```bash
# Stop watcher first!
curl -X POST http://localhost:8000/http-browser/stop

# Clear tracking
curl -X DELETE http://localhost:8000/http-browser/processed-files

# Or manually
rm processed_files.json

# Restart
curl -X POST http://localhost:8000/http-browser/start
```

### Check Processing Status
```bash
# Get detailed status
curl http://localhost:8000/http-browser/status | jq

# Output:
# {
#   "running": true,
#   "processed_files_count": 1523,
#   "pending_files_count": 15,
#   "message": "..."
# }
```

### Troubleshoot Connection
```bash
# Test File Browser connection
python -c "
from services.http_browser_file_watcher import HTTPBrowserFileWatcher
import os
from dotenv import load_dotenv
load_dotenv()
w = HTTPBrowserFileWatcher(
    browser_url=os.getenv('FILE_BROWSER_URL'),
    browser_username=os.getenv('FILE_BROWSER_USERNAME'),
    browser_password=os.getenv('FILE_BROWSER_PASSWORD'),
    browser_upload_dir=os.getenv('BROWSER_UPLOAD_DIR'),
    browser_output_dir=os.getenv('BROWSER_OUTPUT_DIR')
)
w._authenticate()
print('✓ Connected successfully!')
"
```

## 🐛 Debugging

```bash
# Enable debug logging
# Edit run_http_browser_watcher.py:
# logging.basicConfig(level=logging.DEBUG, ...)

# Check for errors
grep "ERROR" logs/http_browser_watcher.log

# Check circuit breaker status
grep "circuit breaker" logs/http_browser_watcher.log

# Watch processing rate
grep "processing rate" logs/http_browser_watcher.log
```

## 📊 Files Created

```
services/http_browser_file_watcher.py    # Core service
api/http_browser_router.py               # API endpoints
run_http_browser_watcher.py              # Standalone script
test_http_browser_watcher.py             # Test suite
HTTP_BROWSER_QUICK_START.md              # User guide
HTTP_BROWSER_IMPLEMENTATION.md           # Technical docs
README_HTTP_BROWSER.md                   # Complete guide
```

## ⚠️ Important Notes

1. **Same Business Logic**: Uses identical processing as FTP/local modes
2. **Multi-threaded**: Processes files concurrently (configurable workers)
3. **Session Management**: Handles authentication and reconnection
4. **Circuit Breaker**: Pauses after 10 failures, resets after 5 minutes
5. **Progress Tracking**: Uses processed_files.json to avoid duplicates
6. **Thread Safe**: All operations are thread-safe

## 🎯 Success Indicators

✅ Tests pass: `python test_http_browser_watcher.py`
✅ Watcher starts without errors
✅ Log shows "Successfully authenticated"
✅ Log shows "Found X XML files"
✅ Processing rate > 0 files/sec
✅ CSV files appear in output directory

## 📞 Getting Help

1. Check logs: `logs/http_browser_watcher.log`
2. Run tests: `python test_http_browser_watcher.py`
3. Read docs: `HTTP_BROWSER_QUICK_START.md`
4. Test connection: `curl -X POST http://localhost:8000/http-browser/test-connection`

---

**Quick Tip**: Start with default settings (3 workers, 25 batch size) and adjust based on performance monitoring.
