# Quick Start - HTTP Browser XML File Watcher

## Simple Usage

Just run one command:
```bash
python run_http_browser_watcher.py
```

That's it! All settings are controlled via the `.env` file.

## Configuration via .env

Edit your `.env` file to control performance:

### For Standard Mode (Stable, ~3-5 hours for 1M files)
```bash
HTTP_BROWSER_MAX_WORKERS=3
HTTP_BROWSER_BATCH_SIZE=25
HTTP_BROWSER_SKIP_DUPLICATE_CHECK=false
HTTP_BROWSER_SKIP_CONTENT_HASH=false
```

### For High Performance Mode (~2-3 hours for 1M files)
```bash
HTTP_BROWSER_MAX_WORKERS=30
HTTP_BROWSER_BATCH_SIZE=500
HTTP_BROWSER_SKIP_DUPLICATE_CHECK=true
HTTP_BROWSER_SKIP_CONTENT_HASH=false
```

### For Extreme Mode (~1.8-2.5 hours for 1M files)
```bash
HTTP_BROWSER_MAX_WORKERS=50
HTTP_BROWSER_BATCH_SIZE=2000
HTTP_BROWSER_SKIP_DUPLICATE_CHECK=true
HTTP_BROWSER_SKIP_CONTENT_HASH=true
```

## How to Change Settings

1. **Stop the watcher** (Ctrl+C if running)
2. **Edit `.env`** file with your preferred settings
3. **Start again**: `python run_http_browser_watcher.py`

The script will automatically use your new settings!

## Quick Performance Guide

| If you want... | Change this in .env |
|----------------|---------------------|
| **Faster processing** | Increase `HTTP_BROWSER_MAX_WORKERS` (try 10, 20, 30, 50) |
| **Even faster** | Increase `HTTP_BROWSER_BATCH_SIZE` (try 100, 500, 1000, 2000) |
| **Maximum speed** | Set both SKIP flags to `true` |
| **More stability** | Decrease workers to 3-10 |
| **Full tracking** | Set both SKIP flags to `false` |

## Check Current Settings

Before running, check what settings will be used:
```bash
python -c "from dotenv import load_dotenv; load_dotenv(); import os; print('Workers:', os.getenv('HTTP_BROWSER_MAX_WORKERS', '3')); print('Batch:', os.getenv('HTTP_BROWSER_BATCH_SIZE', '25'))"
```

## Monitor While Running

Watch the logs to see progress:
```bash
tail -f logs/http_browser_watcher.log
```

## Example Workflow

```bash
# 1. Set your desired performance in .env
# Edit: HTTP_BROWSER_MAX_WORKERS=30

# 2. Start the watcher
python run_http_browser_watcher.py

# 3. Monitor progress
# Watch the console output or check logs

# 4. Stop when done (Ctrl+C)
# You'll see final statistics: total files, time, rate
```

## Recommended Starting Point

For first-time use, start with these safe settings in `.env`:
```bash
HTTP_BROWSER_MAX_WORKERS=5
HTTP_BROWSER_BATCH_SIZE=50
HTTP_BROWSER_SKIP_DUPLICATE_CHECK=false
HTTP_BROWSER_SKIP_CONTENT_HASH=false
```

Then gradually increase if you need more speed!

## Need More Help?

- **Detailed tuning guide**: See [HTTP_BROWSER_ENV_CONFIG.md](HTTP_BROWSER_ENV_CONFIG.md)
- **Full documentation**: See [README_HTTP_BROWSER.md](README_HTTP_BROWSER.md)
