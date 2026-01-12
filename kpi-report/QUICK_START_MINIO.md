# MinIO File Watcher - Quick Start Guide

## What Changed

Your HTTP File Browser (port 9001) is actually **MinIO Console**, not a File Browser app. MinIO uses S3 API for programmatic access.

## Files Created

1. **services/minio_file_watcher.py** - MinIO file watcher service
2. **run_minio_watcher.py** - Runner script
3. **test_minio_connection.py** - Connection test tool
4. **Updated requirements.txt** - Added boto3

## Setup Steps

### 1. Get MinIO Credentials

**Option A: Use Default (if not changed)**
```
Access Key: minioadmin
Secret Key: minioadmin
```

**Option B: Get from MinIO Console**
1. Open: http://192.168.68.61:9001
2. Login with your credentials
3. Go to: **Access Keys** or **Identity → Service Accounts**
4. Create new Access Key or use existing root credentials
5. Copy Access Key and Secret Key

### 2. Test Connection

```bash
python test_minio_connection.py
```

This interactive script will:
- Guide you through credential setup
- Test your connection
- Show you exact .env configuration

### 3. Update .env File

Edit `.env` and update these lines:

```env
MINIO_ENDPOINT=192.168.68.61:9000
MINIO_ACCESS_KEY=your_access_key_here
MINIO_SECRET_KEY=your_secret_key_here
MINIO_BUCKET=nybsys
MINIO_UPLOAD_PREFIX=test_xml
MINIO_OUTPUT_PREFIX=csv_output
MINIO_SECURE=false
```

**Performance Settings (already configured):**
```env
MINIO_MAX_WORKERS=50                    # 50 parallel workers
MINIO_BATCH_SIZE=2000                   # 2000 files per batch
MINIO_POLLING_INTERVAL=60               # Check every 60 seconds
MINIO_SKIP_DUPLICATE_CHECK=false        # Safe mode (no duplicates)
MINIO_SKIP_CONTENT_HASH=true            # Fast mode (skip MD5)
```

### 4. Run the Watcher

```bash
python run_minio_watcher.py
```

## Features (Same as HTTP Browser Version)

✅ **Multi-threaded processing** (50 workers)
✅ **Batch processing** (2000 files per batch)
✅ **Connection pooling** (150 connections)
✅ **Auto-retry** (3 attempts per operation)
✅ **Failure tracking** (5 attempts per file, then skip)
✅ **Circuit breaker** (10 failures → 5 min pause)
✅ **Progress tracking** (processed_files.json)
✅ **Failed file tracking** (failed_files.json)
✅ **Scheduled start** (START_TIME support)
✅ **Same business logic** (XML → CSV conversion)

## Expected Performance

- **Throughput:** 100-150 files/sec
- **1M files:** 1.8-3 hours
- **Connection pooling:** S3 client manages connections automatically
- **Memory efficient:** Batch processing

## Monitoring

**Logs:**
- `logs/minio_watcher.log`

**Tracking Files:**
- `processed_files.json` - Successfully processed files
- `failed_files.json` - Permanently failed files (5+ attempts)
- `serial_site_mapping.json` - Serial to site name mapping

## Common Issues

### 1. Authentication Failed (403/401)
- Wrong Access Key or Secret Key
- Run `python test_minio_connection.py` to test

### 2. Bucket Not Found (404)
- Bucket name incorrect
- Check in MinIO Console: http://192.168.68.61:9001

### 3. Connection Timeout
- MinIO server not running
- Firewall blocking port 9000
- Check endpoint: http://192.168.68.61:9000

### 4. No Files Found
- Check MINIO_UPLOAD_PREFIX is correct
- Files should be in: nybsys/test_xml/

## API Endpoints

- **MinIO API (S3):** http://192.168.68.61:9000 (for code)
- **MinIO Console:** http://192.168.68.61:9001 (for browser)

## Advantages Over HTTP Browser

1. **Native S3 API** - Faster, more reliable
2. **Better connection pooling** - Built into boto3
3. **Industry standard** - S3-compatible
4. **Better error handling** - Detailed AWS error codes
5. **Optimized for large files** - Streaming support

## Next Steps

1. Run `python test_minio_connection.py`
2. Update `.env` with your credentials
3. Run `python run_minio_watcher.py`
4. Monitor logs in `logs/minio_watcher.log`
5. Check `processed_files.json` for progress

## Support

Default MinIO credentials (if unchanged):
```
Access Key: minioadmin
Secret Key: minioadmin
```

If you don't know your credentials, reset MinIO or check documentation.
