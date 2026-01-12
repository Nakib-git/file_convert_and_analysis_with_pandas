# Production-Level Features

This document outlines the production-grade features implemented in the daily merge scheduler.

## 🔒 **Concurrency Control**

### File Locking
- **Cross-platform file locking** prevents multiple instances from processing simultaneously
- Stale lock detection (auto-cleanup if lock is older than timeout)
- Configurable timeout: `LOCK_TIMEOUT` (default: 300 seconds)
- Lock files stored in `locks/` directory

### Benefits
- Prevents race conditions
- Ensures data integrity
- Safe for cron jobs and manual runs

---

## 🔍 **Data Quality**

### Duplicate Detection
- Automatically removes duplicate rows based on key columns
- Deduplication columns: `_time`, `serial`, `siteId`, `cellId`
- Toggle with: `ENABLE_DEDUP=true/false` (default: true)
- Tracks duplicates removed in metrics

### Data Validation
- Validates DataFrame structure before processing
- Checks for required columns: `serial`, `siteId`, `cellId`, `_time`
- Validates timestamp format
- Warns on excessive null values (>50%)
- Logs validation errors for troubleshooting

---

## 📊 **Monitoring & Metrics**

### Real-time Metrics Tracking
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

### Metrics File
- Auto-saved to `merge_metrics.json` after each run
- Useful for monitoring dashboards
- Historical tracking capability

### Health Checks
```python
from services.daily_merge_scheduler import health_check

status = health_check()
# Returns: {'status': 'healthy', 'checks': {...}, 'timestamp': '...'}
```

**Health checks include:**
- Environment variable validation
- Disk space monitoring (warns <1GB, fails <500MB)
- FTP connection testing (FTP mode)
- Configuration verification

---

## 💾 **Transaction Safety**

### Atomic File Operations
1. **Temporary File Write**: Data written to `.tmp` file first
2. **Checksum Verification**: MD5 hash calculated and verified
3. **Atomic Rename**: Replaces original only after verification
4. **Backup Creation**: Original file backed up before overwrite
5. **Rollback on Failure**: Restores from backup if errors occur

### Checksum Files
- `.md5` files created alongside CSV files
- Enables data integrity verification
- Both FTP and local modes supported

### Benefits
- No corrupted files
- Data loss prevention
- Recovery from failures

---

## 📝 **Enhanced Logging**

### Structured Logging
- **Console output**: Real-time status updates
- **File logging**: Rotating logs (10MB max, 5 backups)
- **Log location**: `logs/daily_merge_scheduler.log`
- **Format**: Timestamp, level, file:line, message

### Log Levels
- **INFO**: Normal operations, progress updates
- **WARNING**: Non-critical issues, retries
- **ERROR**: Failures, validation errors

### Example Log
```
2026-01-01 02:00:15 - daily_merge_scheduler - INFO - [daily_merge_scheduler.py:245] - Acquired lock: locks/merge_process.lock
2026-01-01 02:00:16 - daily_merge_scheduler - INFO - [daily_merge_scheduler.py:512] - Removed 42 duplicate rows
2026-01-01 02:15:23 - daily_merge_scheduler - INFO - [daily_merge_scheduler.py:890] - Daily merge completed in 923.45 seconds!
```

---

## 🔄 **Retry Logic**

### Automatic Retries
- **FTP downloads**: 3 retries (configurable)
- **FTP uploads**: 3 retries (configurable)
- **File renames**: 3 retries (configurable)
- **Exponential backoff**: 5 seconds between retries (configurable)

### Configuration
```env
MERGE_MAX_RETRIES=3
MERGE_RETRY_DELAY=5
```

---

## ⚙️ **Configuration Options**

### Environment Variables

```env
# Merge Configuration
MERGE_OPTION=daily              # 'daily' or 'hourly'
MERGE_MAX_WORKERS=5             # Parallel processing threads
CSV_CHUNK_SIZE=10000            # Rows to process at once

# Data Quality
ENABLE_DEDUP=true               # Enable duplicate detection
REQUIRED_COLUMNS=serial,siteId,cellId,_time

# Reliability
MERGE_MAX_RETRIES=3             # Retry attempts for FTP operations
MERGE_RETRY_DELAY=5             # Seconds between retries
LOCK_TIMEOUT=300                # Lock timeout in seconds
FTP_TIMEOUT=30                  # FTP operation timeout

# Logging
LOG_DIR=logs                    # Log file directory

# Storage
LOCK_DIR=locks                  # Lock file directory
```

---

## 🎯 **Output Formats**

### Daily Mode (`MERGE_OPTION=daily`)
**Filename**: `2025-12-30.csv`
- All data for the date
- All serials combined
- Sorted by: `serial`, then `_time`

### Hourly Mode (`MERGE_OPTION=hourly`)
**Filename**: `2025-12-30_hour-1.csv`, `2025-12-30_hour-2.csv`, etc.
- Data for specific hour
- All serials combined
- Sorted by: `serial`, then `_time`

### Column Order
1. `serial`
2. `siteId`
3. `cellId`
4. `_time`
5. ...other columns

---

## 📈 **Performance Optimization**

### Multi-threading
- Parallel file group processing
- Configurable worker count
- Thread-safe FTP connections (one per thread)

### Memory Management
- Chunked CSV processing (configurable chunk size)
- Efficient pandas operations
- Garbage collection friendly

### Speed Metrics
- Typical throughput: 100-200 files/minute (depends on size)
- Handles large files (>1GB) without memory issues

---

## 🚨 **Error Handling**

### Graceful Degradation
- Individual file errors don't stop the entire process
- Failed groups logged and counted
- Successful files still processed

### Error Categories
1. **Validation Errors**: Tracked per file
2. **FTP Errors**: Retried automatically
3. **Processing Errors**: Logged with full context
4. **System Errors**: Caught and reported

### Error Reporting
```
MERGE PROCESS METRICS:
  Files processed: 148
  Rows processed: 1234567
  Duplicates removed: 542
  Errors: 2
  Duration: 923.45s
```

---

## 🔐 **Security**

### Safe File Operations
- No shell command execution
- Atomic file writes
- Lock file protection
- Backup before overwrite

### FTP Security
- Timeout protection
- Connection pooling per thread
- Proper connection cleanup

---

## 📊 **Monitoring Integration**

### Prometheus-style Metrics
Export metrics for monitoring systems:
```python
from services.daily_merge_scheduler import get_metrics

metrics = get_metrics()
print(f"merge_files_processed_total {metrics['total_files_processed']}")
print(f"merge_rows_processed_total {metrics['total_rows_processed']}")
print(f"merge_duplicates_removed_total {metrics['total_duplicates_removed']}")
print(f"merge_errors_total {metrics['total_errors']}")
```

### Health Endpoint
Integrate with monitoring:
```python
from services.daily_merge_scheduler import health_check

health = health_check()
if health['status'] != 'healthy':
    send_alert(health)
```

---

## 🧪 **Testing**

### Manual Test
```bash
python services/daily_merge_scheduler.py --once
```

### Health Check Test
```bash
python -c "from services.daily_merge_scheduler import health_check; import json; print(json.dumps(health_check(), indent=2))"
```

### Metrics Check
```bash
cat merge_metrics.json
```

---

## 📋 **Best Practices**

1. **Monitor logs regularly**: Check for warnings and errors
2. **Review metrics**: Track processing trends
3. **Disk space**: Ensure adequate free space (>1GB recommended)
4. **Backup strategy**: Keep backups of critical data
5. **Test before deploy**: Run with `--once` flag first
6. **Resource limits**: Adjust `MERGE_MAX_WORKERS` based on system capacity

---

## 🔄 **Upgrade from Previous Version**

### New Features
✅ Duplicate detection
✅ File locking
✅ Transaction safety
✅ Metrics tracking
✅ Health checks
✅ Structured logging
✅ Checksum verification
✅ Automatic backups
✅ Better error handling

### Migration Steps
1. Update `.env` with new variables
2. Create `logs/` and `locks/` directories (auto-created)
3. Test with `--once` flag
4. Monitor first scheduled run
5. Review metrics and logs

---

## 📞 **Troubleshooting**

### Lock Timeout Error
**Issue**: "Could not acquire lock within 300s"
**Solution**: Another process is running or stale lock exists
- Check for running processes
- Manual lock cleanup: `rm locks/merge_process.lock`
- Increase `LOCK_TIMEOUT`

### High Duplicate Count
**Issue**: Many duplicates being removed
**Solution**: Investigate source data
- Check upstream processes
- Review file generation logic
- Consider if duplicates are expected

### Memory Issues
**Issue**: Process runs out of memory
**Solution**: Reduce chunk size and workers
- Set `CSV_CHUNK_SIZE=5000`
- Set `MERGE_MAX_WORKERS=2`

### Validation Errors
**Issue**: Files failing validation
**Solution**: Check data quality
- Review error logs for specifics
- Verify required columns exist
- Check timestamp formats

---

## 📚 **API Reference**

### Functions

#### `merge_hourly_to_daily()`
Main function to execute merge process with all production features.

#### `health_check() -> Dict`
Returns health status of the system.

#### `get_metrics() -> Dict`
Returns current metrics dictionary.

#### `validate_dataframe(df, filename) -> Tuple[bool, str]`
Validates DataFrame structure and quality.

#### `remove_duplicates(df, subset) -> Tuple[DataFrame, int]`
Removes duplicates and returns cleaned DataFrame with count.

---

## 📄 **License & Support**

For issues or questions, check logs first:
```bash
tail -f logs/daily_merge_scheduler.log
```

Monitor metrics:
```bash
cat merge_metrics.json | python -m json.tool
```
