# Production-Level Daily Merge Scheduler - Quick Start Guide

## 🚀 What's New?

Your daily merge scheduler has been upgraded to **production-level** with enterprise-grade features:

- ✅ **Duplicate Detection** - Automatically removes duplicate rows
- ✅ **File Locking** - Prevents concurrent execution conflicts
- ✅ **Transaction Safety** - Atomic writes with checksums and backups
- ✅ **Health Checks** - Monitor system health
- ✅ **Metrics Tracking** - Full observability of processing
- ✅ **Enhanced Logging** - Structured logs with rotation
- ✅ **Error Recovery** - Automatic retries and graceful degradation

---

## ⚙️ Configuration

### Update Your `.env` File

Add these new settings to your `.env`:

```env
# Daily Merge Configuration
MERGE_OPTION=daily                # Options: 'daily' or 'hourly'

# Performance & Reliability
MERGE_MAX_WORKERS=5               # Parallel processing threads (2-10 recommended)
MERGE_MAX_RETRIES=3               # Retry attempts for failed operations
MERGE_RETRY_DELAY=5               # Seconds between retries
FTP_TIMEOUT=30                    # FTP operation timeout

# Data Quality
ENABLE_DEDUP=true                 # Enable duplicate detection (recommended: true)
CSV_CHUNK_SIZE=10000              # Rows to process at once

# Locking & Safety
LOCK_TIMEOUT=300                  # Lock timeout in seconds
LOCK_DIR=locks                    # Lock file directory

# Logging
LOG_DIR=logs                      # Log file directory
```

---

## 📁 Directory Structure

The system will auto-create these directories:

```
kpi-report/
├── logs/                         # Log files (auto-rotated)
│   └── daily_merge_scheduler.log
├── locks/                        # Lock files (prevents concurrent runs)
│   └── merge_process.lock
├── merge_metrics.json           # Latest metrics (auto-updated)
└── services/
    └── daily_merge_scheduler.py  # Main script
```

---

## 🎯 Output File Formats

### Daily Mode (`MERGE_OPTION=daily`)

**Filename**: `2025-12-30.csv`

- Contains **all data** for that date (all hours, all serials)
- Sorted by `serial`, then `_time`
- Columns: `serial`, `siteId`, `cellId`, `_time`, ...

### Hourly Mode (`MERGE_OPTION=hourly`)

**Filename**: `2025-12-30_hour-1.csv`, `2025-12-30_hour-2.csv`, ...

- Contains data for **specific hour** (all serials for that hour)
- Sorted by `serial`, then `_time`
- Columns: `serial`, `siteId`, `cellId`, `_time`, ...

---

## 🧪 Testing

### 1. Run Health Check

```bash
# Activate virtual environment (if needed)
source venv/Scripts/activate  # Linux/Mac
# or
venv\Scripts\activate          # Windows

# Run health check
python -c "from services.daily_merge_scheduler import health_check; import json; print(json.dumps(health_check(), indent=2))"
```

**Expected Output:**
```json
{
  "status": "healthy",
  "checks": {
    "env_FOLDER_OUTPUT_PATH": {"status": "pass", "value": true},
    "disk_space": {"status": "pass", "free_gb": 10.5}
  },
  "timestamp": "2026-01-01T10:00:00"
}
```

### 2. Run Production Tests

```bash
python test_production_features.py
```

**Expected:** All tests should pass ✅

### 3. Manual Single Run

```bash
python services/daily_merge_scheduler.py --once
```

This runs the merge process once (doesn't start scheduler).

---

## 📊 Monitoring

### View Metrics

```bash
# View latest metrics
cat merge_metrics.json

# Or pretty print
python -c "import json; print(json.dumps(json.load(open('merge_metrics.json')), indent=2))"
```

**Example Metrics:**
```json
{
  "total_files_processed": 150,
  "total_rows_processed": 1234567,
  "total_duplicates_removed": 542,
  "total_errors": 2,
  "start_time": "2026-01-01T02:00:00",
  "end_time": "2026-01-01T02:15:23",
  "duration_seconds": 923.45
}
```

### View Logs

```bash
# View last 50 lines
tail -50 logs/daily_merge_scheduler.log

# Follow logs in real-time
tail -f logs/daily_merge_scheduler.log

# Search for errors
grep ERROR logs/daily_merge_scheduler.log
```

---

## 🔍 Understanding the Output

### Log Levels

- **INFO**: Normal operations, progress updates
- **WARNING**: Non-critical issues (retries, high null values)
- **ERROR**: Failures, validation errors

### Example Log Entry

```
2026-01-01 02:00:15 - daily_merge_scheduler - INFO - [daily_merge_scheduler.py:245] - Acquired lock: locks/merge_process.lock
2026-01-01 02:00:16 - daily_merge_scheduler - INFO - [daily_merge_scheduler.py:512] - Removed 42 duplicate rows
2026-01-01 02:15:23 - daily_merge_scheduler - INFO - [daily_merge_scheduler.py:890] - Daily merge completed in 923.45 seconds!
```

### Checksum Files

For each CSV file, a `.md5` checksum file is created:

```
2025-12-30.csv       # Data file
2025-12-30.csv.md5   # Checksum (for integrity verification)
```

---

## 🔧 Common Tasks

### Change Merge Mode

**From Daily to Hourly:**
```env
# In .env
MERGE_OPTION=hourly
```

**From Hourly to Daily:**
```env
# In .env
MERGE_OPTION=daily
```

### Adjust Performance

**For slower systems or low memory:**
```env
MERGE_MAX_WORKERS=2
CSV_CHUNK_SIZE=5000
```

**For powerful systems:**
```env
MERGE_MAX_WORKERS=10
CSV_CHUNK_SIZE=50000
```

### Disable Duplicate Detection

```env
ENABLE_DEDUP=false
```

---

## 🚨 Troubleshooting

### Issue: "Could not acquire lock within 300s"

**Cause:** Another merge process is running or crashed leaving stale lock

**Solution:**
```bash
# Check if process is actually running
ps aux | grep daily_merge_scheduler  # Linux/Mac
tasklist | findstr python            # Windows

# If no process, remove stale lock
rm locks/merge_process.lock           # Linux/Mac
del locks\merge_process.lock          # Windows
```

### Issue: High memory usage

**Cause:** Large files or too many workers

**Solution:**
```env
CSV_CHUNK_SIZE=5000
MERGE_MAX_WORKERS=2
```

### Issue: Many duplicates being removed

**Cause:** Source data quality issue

**Solution:**
1. Check logs for patterns
2. Review `merge_metrics.json` for `total_duplicates_removed`
3. Investigate upstream data generation
4. This is actually good - system is cleaning your data!

### Issue: Validation errors

**Cause:** Missing columns or invalid data

**Solution:**
1. Check logs for specific error messages
2. Review source CSV files
3. Ensure required columns exist: `serial`, `siteId`, `cellId`, `_time`

### Issue: Files not being processed

**Cause:** Files might already be processed (have `M_` prefix)

**Solution:**
- Already processed files are prefixed with `M_`
- Only files without `M_` prefix are processed
- This is normal behavior to prevent reprocessing

---

## 📈 Performance Tips

1. **Start Conservative**: Begin with `MERGE_MAX_WORKERS=5`, monitor performance
2. **Monitor Resources**: Watch CPU and memory usage
3. **Adjust Chunk Size**: Smaller chunks use less memory but are slower
4. **Log Analysis**: Review processing duration in metrics
5. **Disk Space**: Ensure adequate free space (>1GB recommended)

---

## 🔐 Safety Features

### What Happens on Error?

1. **Retry**: Failed operations retry 3 times automatically
2. **Backup**: Original files backed up before overwrite
3. **Rollback**: If save fails, backup is restored
4. **Continue**: One file error doesn't stop entire process
5. **Report**: All errors logged and counted in metrics

### Data Integrity

- ✅ Checksums verify data integrity
- ✅ Atomic writes prevent partial files
- ✅ Backups prevent data loss
- ✅ Validation catches bad data early

---

## 📅 Production Deployment

### Schedule with Cron (Linux/Mac)

```bash
# Run at 2 AM daily
0 2 * * * cd /path/to/kpi-report && source venv/bin/activate && python services/daily_merge_scheduler.py --once >> logs/cron.log 2>&1
```

### Schedule with Task Scheduler (Windows)

1. Open Task Scheduler
2. Create Basic Task
3. Trigger: Daily at 2:00 AM
4. Action: Start a program
   - Program: `C:\path\to\kpi-report\venv\Scripts\python.exe`
   - Arguments: `services/daily_merge_scheduler.py --once`
   - Start in: `C:\path\to\kpi-report`

### Use Built-in Scheduler

```python
# In your main application
from services.daily_merge_scheduler import start_daily_merge_scheduler

scheduler = start_daily_merge_scheduler()
# Runs at 2:00 AM daily automatically
```

---

## 📞 Quick Commands Reference

```bash
# Health check
python -c "from services.daily_merge_scheduler import health_check; import json; print(json.dumps(health_check(), indent=2))"

# View metrics
cat merge_metrics.json

# Manual run
python services/daily_merge_scheduler.py --once

# View logs
tail -f logs/daily_merge_scheduler.log

# Run tests
python test_production_features.py

# Check disk space
df -h .  # Linux/Mac
dir      # Windows
```

---

## 📚 Additional Documentation

- **Full Features**: `PRODUCTION_FEATURES.md`
- **Upgrade Summary**: `PRODUCTION_UPGRADE_SUMMARY.md`
- **Original Guide**: `DAILY_MERGE_README.md`

---

## ✅ Pre-Flight Checklist

Before going to production:

- [ ] Updated `.env` with all new variables
- [ ] Ran `python test_production_features.py` - all tests pass
- [ ] Ran `python services/daily_merge_scheduler.py --once` - successful
- [ ] Verified output files created correctly
- [ ] Checked logs for errors
- [ ] Reviewed metrics in `merge_metrics.json`
- [ ] Confirmed adequate disk space (>1GB)
- [ ] Scheduled production job (cron/task scheduler)
- [ ] Set up monitoring/alerts (optional but recommended)

---

## 🎉 You're Ready!

Your daily merge scheduler is now **production-ready** with enterprise-grade reliability, monitoring, and safety features.

**Questions?** Check the detailed documentation in `PRODUCTION_FEATURES.md`

**Issues?** Check logs first: `tail -f logs/daily_merge_scheduler.log`
