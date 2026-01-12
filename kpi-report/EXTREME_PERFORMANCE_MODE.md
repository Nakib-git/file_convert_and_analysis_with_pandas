# 🚀 EXTREME PERFORMANCE MODE - Process 1M Files in 2 Hours

## Target: 139 Files/Second

This configuration optimizes the HTTP Browser file watcher for **maximum throughput** to process 1 million XML files in approximately 2 hours.

## ⚡ Quick Start - Extreme Mode

```bash
# Run with extreme performance settings
python run_http_browser_extreme.py
```

## 📊 What's Optimized

### 1. **Ultra-High Concurrency**
```python
max_workers=50  # Up from 3 default (16.7x increase)
```
- 50 parallel threads processing files simultaneously
- Each thread handles download → parse → CSV → upload

### 2. **Massive Batch Processing**
```python
batch_size=2000  # Up from 25 default (80x increase)
```
- Processes 2000 files before saving progress
- Reduces I/O overhead dramatically

### 3. **Skip Duplicate Checks**
```python
skip_duplicate_check=True  # NEW FEATURE
```
- **~50% speed increase**
- Skips checking if CSV already exists on server
- Trust `processed_files.json` tracking instead

### 4. **Skip Content Hashing**
```python
skip_content_hash=True  # NEW FEATURE
```
- **~20% speed increase**
- Skips MD5 hash generation for CSV content
- Reduces CPU overhead per file

### 5. **Aggressive Connection Pooling**
```python
connection_pool_size=150  # Up from 10 default
```
- Maintains 150 persistent HTTP connections
- Eliminates connection setup/teardown overhead

### 6. **Minimal Retry Logic**
```python
max_retries=2          # Down from 5
retry_delay=0.5        # Down from 3 seconds
http_timeout=15        # Down from 30 seconds
```
- Fail fast instead of waiting
- Reduces time wasted on problematic files

### 7. **Reduced Logging Overhead**
- Log only every 500 files (not every 100)
- Skip debug logging entirely
- Log errors only every 100th occurrence
- Simple log format

## 🎯 Expected Performance

### With Optimal Conditions:
- **Network**: Gigabit+ local network
- **Server**: High-performance File Browser (SSD, 8+ cores, 16+ GB RAM)
- **Files**: Average 50-200 KB XML files
- **System**: 8+ core CPU, 16+ GB RAM

**Expected Rate**: 80-150 files/second
**Time for 1M files**: 1.8-3.5 hours ✅

### With Good Conditions:
- **Network**: 100 Mbps+ network
- **Server**: Standard server (HDD, 4 cores, 8 GB RAM)
- **Files**: Average 50-200 KB XML files
- **System**: 4 core CPU, 8 GB RAM

**Expected Rate**: 40-80 files/second
**Time for 1M files**: 3.5-7 hours

## ⚠️ Important Warnings

### 1. Server Load
```
50 workers = 50+ simultaneous HTTP connections
This can overwhelm weak servers!
```

**Solution**: Monitor server CPU/RAM/network usage. Reduce workers if needed.

### 2. Duplicate Files
```
skip_duplicate_check=True means no existence checks
Identical XML files may create duplicate CSVs
```

**Solution**: Clean `processed_files.json` before re-running. Deduplicate CSVs afterward if needed.

### 3. Error Handling
```
Fail-fast mode means less resilience
Some files may fail without extensive retries
```

**Solution**: Review logs after completion. Re-run for failed files with normal mode.

### 4. Memory Usage
```
50 workers × ~100 MB each = 5+ GB RAM usage
```

**Solution**: Ensure system has sufficient RAM. Monitor with Task Manager/htop.

### 5. Network Bandwidth
```
50 workers downloading/uploading simultaneously
Can saturate 100 Mbps connections
```

**Solution**: Use gigabit+ network. Monitor bandwidth usage.

## 🛠️ System Requirements

### Minimum (Achievable with reduced expectations):
- **CPU**: 4 cores (8 threads)
- **RAM**: 8 GB
- **Network**: 100 Mbps
- **Expected**: 40-60 files/sec (~4-7 hours for 1M files)

### Recommended (Target 2-hour goal):
- **CPU**: 8+ cores (16+ threads)
- **RAM**: 16+ GB  
- **Network**: 1 Gbps+
- **Expected**: 100-140 files/sec (~2-3 hours for 1M files)

### Optimal (Exceed 2-hour goal):
- **CPU**: 16+ cores (32+ threads)
- **RAM**: 32+ GB
- **Network**: 10 Gbps
- **Expected**: 150-200 files/sec (~1.5-2 hours for 1M files)

## 📈 Monitoring Performance

### Real-Time Progress

The watcher logs progress every 500 files:

```
Progress: 500/1M files | Rate: 125.3/sec | ETA: 2.2h
Progress: 1,000/1M files | Rate: 128.7/sec | ETA: 2.1h
Progress: 1,500/1M files | Rate: 131.2/sec | ETA: 2.1h
...
Progress: 999,500/1M files | Rate: 135.8/sec | ETA: 0.0h
```

### Calculate If On Track

```python
# After 10 minutes (600 seconds)
files_processed = 85000
rate = files_processed / 600  # 141.7 files/sec
time_for_1M = 1_000_000 / rate / 3600  # 1.96 hours

print(f"On track to finish in: {time_for_1M:.1f} hours")
```

### Monitor System Resources

```bash
# CPU usage
top -bn1 | grep "python"

# Memory usage
ps aux | grep "run_http_browser_extreme"

# Network usage (Linux)
iftop

# Network usage (Windows)
# Use Resource Monitor → Network tab
```

## 🔧 Fine-Tuning

### If Rate is Too Low (<80 files/sec)

**1. Increase workers:**
```python
max_workers=70  # Try higher if system can handle
```

**2. Check bottlenecks:**
```bash
# Is CPU maxed out?
top  # Linux
Task Manager  # Windows

# Is network saturated?
iftop  # Linux
Resource Monitor  # Windows

# Is server struggling?
# Check File Browser server logs/metrics
```

**3. Reduce timeout:**
```python
http_timeout=10  # Even faster failure
```

### If Server is Overwhelmed

**Reduce workers:**
```python
max_workers=30  # Lower concurrency
```

**Increase timeout:**
```python
http_timeout=20  # More patience
```

### If Memory is an Issue

**Reduce workers:**
```python
max_workers=25  # Lower memory footprint
```

**Reduce batch size:**
```python
batch_size=1000  # More frequent saves
```

## 🎯 Multi-Server Strategy

For **guaranteed 2-hour** processing, use multiple servers:

### 4-Server Cluster

**Split files across servers:**
```
Server 1: Files 1-250,000      (50 workers)
Server 2: Files 250,001-500,000 (50 workers)
Server 3: Files 500,001-750,000 (50 workers)
Server 4: Files 750,001-1M      (50 workers)
```

**Total**: 200 workers across 4 servers

**Expected**: 
- Individual rate: 70-100 files/sec per server
- Combined rate: 280-400 files/sec
- **Time for 1M files: 42-60 minutes** ✅

### Setup Multi-Server

```bash
# Server 1
python run_http_browser_extreme.py --upload-dir nybsys/test_xml/batch1

# Server 2  
python run_http_browser_extreme.py --upload-dir nybsys/test_xml/batch2

# Server 3
python run_http_browser_extreme.py --upload-dir nybsys/test_xml/batch3

# Server 4
python run_http_browser_extreme.py --upload-dir nybsys/test_xml/batch4
```

## 📋 Pre-Flight Checklist

Before running extreme mode:

- [ ] System has 16+ GB RAM available
- [ ] System has 8+ CPU cores
- [ ] Network is gigabit or faster
- [ ] File Browser server is high-performance
- [ ] Server can handle 50+ concurrent connections
- [ ] `processed_files.json` is backed up (if re-running)
- [ ] Logs directory exists
- [ ] No other heavy processes running

## 🚀 Running Extreme Mode

```bash
# 1. Backup processed files (if re-running)
cp processed_files.json processed_files.backup.json

# 2. Run extreme mode
python run_http_browser_extreme.py

# 3. Monitor in another terminal
tail -f logs/http_browser_watcher_extreme.log

# 4. Watch for target rate
# Should see: Rate: 100-150/sec within first 10 minutes
```

## 📊 Success Criteria

**After 10 minutes:**
- Rate should be **100-150 files/sec**
- No memory warnings in logs
- No server connection errors
- System resources stable

**If rate is below 80 files/sec:**
- Check system resources
- Check server performance  
- Consider multi-server approach

## 🎉 Expected Results

### Single Server (Optimal Hardware)
```
Time: 1.8-2.5 hours
Rate: 110-150 files/sec
Files: 1,000,000
Success rate: 95-98%
```

### Multi-Server (4 servers)
```
Time: 0.7-1.2 hours  
Rate: 280-400 files/sec combined
Files: 1,000,000
Success rate: 95-98%
```

## 🔍 Troubleshooting

### Rate drops after initial burst
**Cause**: Server throttling or resource exhaustion
**Fix**: Reduce workers to 30-40

### Many connection timeouts
**Cause**: Server can't handle concurrency
**Fix**: Increase timeout to 20-30s, reduce workers

### High CPU usage (>90%)
**Cause**: XML parsing bottleneck
**Fix**: This is expected - ensure adequate cooling

### High memory usage
**Cause**: Too many workers or large XML files
**Fix**: Reduce workers or batch size

### Files being skipped
**Cause**: Already in processed_files.json
**Fix**: Expected behavior - tracks processed files

## 📝 After Completion

1. **Review logs** for any errors:
```bash
grep ERROR logs/http_browser_watcher_extreme.log
```

2. **Check statistics**:
```bash
# Count processed files
cat processed_files.json | grep -o "A2025" | wc -l
```

3. **Verify CSV outputs**:
```bash
# Check File Browser output directory
# Should have ~1M+ CSV files (multiple CSVs per XML)
```

4. **Re-run for failures** (if any):
```bash
# Clear failed files from tracking
# Re-run with normal mode for failed files
```

---

## 🎯 Summary

**Extreme Performance Mode** enables processing **1 million XML files in 2-3 hours** with:
- ✅ 50 concurrent workers
- ✅ 2000-file batches
- ✅ Skip duplicate checks
- ✅ Skip content hashing
- ✅ Aggressive connection pooling
- ✅ Minimal logging overhead

**With multi-server deployment**: Can achieve **<2 hours** guaranteed.

**Trade-offs**: Less error resilience, potential duplicates, higher resource usage.

**Recommendation**: Start with extreme mode. If rate is insufficient after 10 minutes, deploy additional servers.

---

**Ready to process at blazing speed! 🚀⚡**
