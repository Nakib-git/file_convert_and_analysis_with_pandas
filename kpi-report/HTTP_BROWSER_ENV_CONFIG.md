# HTTP Browser Environment Configuration Guide

## Overview

All HTTP Browser file watcher settings can now be configured via the `.env` file, making it easy to adjust performance settings without modifying code.

## Configuration Variables

### Required Settings

```bash
# HTTP Browser Connection
FILE_BROWSER_URL=http://192.168.68.63:9000/
FILE_BROWSER_USERNAME=nybsys
FILE_BROWSER_PASSWORD=NybSys@1234!
HTTP_TIMEOUT=30

# Directories
BROWSER_UPLOAD_DIR=nybsys/test_xml
BROWSER_OUTPUT_DIR=nybsys/csv_output
BROWSER_MERGE_OUTPUT_DIR=nybsys/merged_output
```

### Performance Settings (Optional)

```bash
# HTTP Browser Performance Settings
HTTP_BROWSER_MAX_WORKERS=50        # Parallel processing threads
HTTP_BROWSER_BATCH_SIZE=2000       # Files to process per batch
HTTP_BROWSER_SKIP_DUPLICATE_CHECK=true   # Skip CSV duplicate check
HTTP_BROWSER_SKIP_CONTENT_HASH=true      # Skip MD5 hash calculation
```

## Performance Modes

### 1. Standard Mode (Recommended for Most Cases)
**Target**: 3-5 hours for 1M files (~60-90 files/sec)
```bash
HTTP_BROWSER_MAX_WORKERS=3
HTTP_BROWSER_BATCH_SIZE=25
HTTP_BROWSER_SKIP_DUPLICATE_CHECK=false
HTTP_BROWSER_SKIP_CONTENT_HASH=false
```

**Pros**: 
- Safe and stable
- Full tracking and validation
- Lower server resource usage

**Use When**:
- First time setup
- Production stability is critical
- Server resources are limited

### 2. Hybrid Mode (Recommended for High Performance)
**Target**: 2-3 hours for 1M files (~90-120 files/sec)
```bash
HTTP_BROWSER_MAX_WORKERS=30
HTTP_BROWSER_BATCH_SIZE=500
HTTP_BROWSER_SKIP_DUPLICATE_CHECK=true
HTTP_BROWSER_SKIP_CONTENT_HASH=false
```

**Pros**: 
- Good speed improvement
- Maintains hash tracking
- Balanced resource usage

**Use When**:
- Need faster processing
- Have reliable network
- Server can handle moderate load

### 3. Extreme Mode (Use with Caution)
**Target**: 1.8-3 hours for 1M files (~100-150 files/sec)
```bash
HTTP_BROWSER_MAX_WORKERS=50
HTTP_BROWSER_BATCH_SIZE=2000
HTTP_BROWSER_SKIP_DUPLICATE_CHECK=true
HTTP_BROWSER_SKIP_CONTENT_HASH=true
```

**Pros**: 
- Maximum speed
- Fastest possible processing

**Cons**:
- May overwrite existing CSVs
- No content hash tracking
- High server resource usage
- Risk of server overwhelm

**Use When**:
- Absolute speed is critical
- You accept the risks
- Server is powerful
- Network is gigabit+

## Quick Adjustment Guide

### To Process Faster
1. **Increase workers**: `HTTP_BROWSER_MAX_WORKERS=30` → `50` → `100`
2. **Increase batch size**: `HTTP_BROWSER_BATCH_SIZE=500` → `1000` → `2000`
3. **Enable skip flags**: Set both to `true` for maximum speed

### To Be Safer
1. **Decrease workers**: `HTTP_BROWSER_MAX_WORKERS=50` → `30` → `10`
2. **Decrease batch size**: `HTTP_BROWSER_BATCH_SIZE=2000` → `500` → `100`
3. **Disable skip flags**: Set both to `false` for full validation

### To Balance Speed vs Safety
1. **Moderate workers**: `HTTP_BROWSER_MAX_WORKERS=20`
2. **Moderate batch size**: `HTTP_BROWSER_BATCH_SIZE=500`
3. **Skip only duplicate check**: `SKIP_DUPLICATE_CHECK=true`, `SKIP_CONTENT_HASH=false`

## How to Apply Changes

1. **Edit `.env` file**:
   ```bash
   nano .env  # or use any text editor
   ```

2. **Change the values**:
   ```bash
   HTTP_BROWSER_MAX_WORKERS=30    # Your desired value
   HTTP_BROWSER_BATCH_SIZE=500    # Your desired value
   ```

3. **Save the file**

4. **Restart the watcher**:
   ```bash
   # Stop current watcher (Ctrl+C)
   # Start with new settings
   python run_http_browser_extreme.py
   ```

The new settings will be loaded automatically on startup!

## Monitoring and Tuning

### Check Current Settings
```bash
python -c "from dotenv import load_dotenv; load_dotenv(); import os; print(f'Workers: {os.getenv(\"HTTP_BROWSER_MAX_WORKERS\")}'); print(f'Batch: {os.getenv(\"HTTP_BROWSER_BATCH_SIZE\")}')"
```

### Monitor Performance
- **Watch logs**: `tail -f logs/http_browser_watcher_extreme.log`
- **Check processing rate**: Look for "files/sec" in logs
- **Monitor server CPU/RAM**: Use server's monitoring tools

### Adjust Based on Results

| Issue | Solution |
|-------|----------|
| Too slow | Increase workers and batch size |
| Server overwhelmed | Decrease workers |
| Network errors | Decrease workers, increase timeout |
| Out of memory | Decrease batch size |
| Files being reprocessed | Disable SKIP_DUPLICATE_CHECK |

## Example Configurations

### Conservative (Safe)
```bash
HTTP_BROWSER_MAX_WORKERS=5
HTTP_BROWSER_BATCH_SIZE=50
HTTP_BROWSER_SKIP_DUPLICATE_CHECK=false
HTTP_BROWSER_SKIP_CONTENT_HASH=false
```
**Result**: ~4-5 hours for 1M files, very stable

### Balanced (Recommended)
```bash
HTTP_BROWSER_MAX_WORKERS=20
HTTP_BROWSER_BATCH_SIZE=500
HTTP_BROWSER_SKIP_DUPLICATE_CHECK=true
HTTP_BROWSER_SKIP_CONTENT_HASH=false
```
**Result**: ~2.5-3 hours for 1M files, good stability

### Aggressive (Fast but Risky)
```bash
HTTP_BROWSER_MAX_WORKERS=80
HTTP_BROWSER_BATCH_SIZE=3000
HTTP_BROWSER_SKIP_DUPLICATE_CHECK=true
HTTP_BROWSER_SKIP_CONTENT_HASH=true
```
**Result**: ~1.5-2 hours for 1M files, requires powerful server

## Testing Your Configuration

### Test with Small Dataset (Recommended)
1. Set your desired configuration in `.env`
2. Process 1,000 files
3. Calculate: `files/sec = 1000 / elapsed_seconds`
4. Extrapolate: `time_for_1M = 1,000,000 / files_per_sec / 3600` hours

### Example
- Processed 1,000 files in 10 seconds = 100 files/sec
- Estimated for 1M: 1,000,000 / 100 / 3600 = **2.78 hours**

## Important Notes

1. **processed_files.json Always Works**: Regardless of skip flags, the watcher will never reprocess the same XML file (tracked by processed_files.json)

2. **Skip Flags Only Affect CSV Operations**:
   - `SKIP_DUPLICATE_CHECK=true`: Skips checking if CSV exists before upload (faster but may overwrite)
   - `SKIP_CONTENT_HASH=true`: Skips calculating MD5 hash of XML content (faster but less tracking info)

3. **Server Capacity Matters**: A more powerful File Browser server can handle more workers

4. **Network Speed Matters**: Gigabit+ network recommended for 50+ workers

5. **Start Conservative**: Begin with lower values and gradually increase while monitoring

## Support

If you need help tuning your configuration:
1. Test with 1,000 files first
2. Check server resource usage
3. Adjust one parameter at a time
4. Document your results

**Remember**: It's better to be slightly slower but stable than fast but unreliable!
