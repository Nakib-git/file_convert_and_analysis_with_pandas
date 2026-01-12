# Daily Merge Scheduler

This scheduler automatically merges hourly CSV files into daily aggregated files.

## Configuration

Add these environment variables to your `.env` file:

```env
# Directory containing hourly CSV files (output from generateCounterReport)
FOLDER_OUTPUT_PATH=E:/output/hourly

# Directory where daily merged files will be saved
MERGE_OUTPUT_PATH=E:/output/daily
```

## How It Works

1. **Schedule**: Runs automatically every day at 2:00 AM

2. **Process**:
   - Scans `FOLDER_OUTPUT_PATH` for CSV files that don't start with 'M'
   - Groups files by: `serial_number`, `site_number`, `cell_identify`, and `date`
   - Combines all hourly rows into a single daily file
   - Saves to `MERGE_OUTPUT_PATH` as: `serial_site_cell_date.csv`
   - If a daily file already exists, merges the new data with existing data
   - Marks processed files by adding 'M' prefix (e.g., `Mfile.csv`)

3. **File Format**:
   - Input: `00103000345_2C7AF4_123_20251227_0000.csv` (hourly)
   - Output: `00103000345_2C7AF4_123_20251227.csv` (daily, contains all hourly rows)

## Manual Execution

To test the merge process manually:

```bash
python services/daily_merge_scheduler.py
```

## Automatic Execution

The scheduler starts automatically when you run the FastAPI application:

```bash
uvicorn main:app --reload
```

The scheduler will:
- Start when the application starts
- Run at 2:00 AM every day
- Stop when the application stops

## Logs

The scheduler logs all operations:
- Files found and processed
- Files merged or created
- Any errors encountered

Example log output:
```
INFO - Starting daily merge process...
INFO - Found 24 files to process
INFO - Grouped into 1 daily files
INFO - Created new file: 00103000345_2C7AF4_123_20251227.csv (24 rows)
INFO - Daily merge completed successfully!
INFO - Files processed: 24
```

## Notes

- Files with 'M' prefix are ignored (already processed)
- Duplicate time entries are removed (keeps the latest)
- All hourly data is preserved as separate rows in the daily file
- Safe to run multiple times - won't double-process files
