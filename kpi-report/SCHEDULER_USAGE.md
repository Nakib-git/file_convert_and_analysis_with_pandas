# File Watcher Scheduler Usage Guide

## Overview
The XML File Watcher now supports scheduled start times, allowing you to specify exactly when the monitoring should begin each day.

## Configuration

### Method 1: Environment Variable (Recommended)
Add the following line to your `.env` file:

```bash
START_TIME=16:45
```

This will start the file watcher at 4:45 PM (16:45 in 24-hour format).

### Method 2: Command Line Argument
```bash
python run_file_watcher.py --start-time 16:45
```

### Method 3: Configuration File
Add to your `file_watcher_config.json`:
```json
{
    "start_time": "16:45"
}
```

## Time Format
- Use 24-hour format: `HH:MM`
- Examples:
  - `09:30` = 9:30 AM
  - `14:15` = 2:15 PM
  - `16:45` = 4:45 PM
  - `23:59` = 11:59 PM

## Behavior

### Immediate Start (Default)
If no `START_TIME` is configured, the watcher starts monitoring immediately.

### Scheduled Start
When `START_TIME` is configured:
1. **Same Day Start**: If current time is before the scheduled time, waits until that time today
2. **Next Day Start**: If current time is after the scheduled time, waits until that time tomorrow
3. **Monitoring Loop**: After reaching the start time, begins normal polling every `POLLING_INTERVAL` seconds

## Example Scenarios

### Scenario 1: Morning Start
```bash
# Current time: 08:00 AM
# START_TIME=09:30
# Result: Waits 1.5 hours, starts at 9:30 AM today
```

### Scenario 2: Evening Start (Next Day)
```bash
# Current time: 5:00 PM
# START_TIME=16:45 (4:45 PM)
# Result: Waits ~24 hours, starts at 4:45 PM tomorrow
```

### Scenario 3: No Schedule
```bash
# START_TIME not set or empty
# Result: Starts immediately
```

## Logging
The scheduler provides detailed logging:

```log
2025-01-04 14:30:00 - xml_file_watcher - INFO - Scheduler start time set to: 16:45
2025-01-04 14:30:00 - xml_file_watcher - INFO - Scheduler: Waiting until 2025-01-04 16:45:00 to start monitoring
2025-01-04 14:30:00 - xml_file_watcher - INFO - Scheduler: Will wait 8100 seconds (2.3 hours)
2025-01-04 16:45:00 - xml_file_watcher - INFO - Scheduler: Starting monitoring at scheduled time 16:45
2025-01-04 16:45:00 - xml_file_watcher - INFO - Starting file monitoring loop
```

## Graceful Shutdown
- The scheduler respects stop signals even during the wait period
- Use Ctrl+C or send SIGTERM to stop immediately
- No files are processed during the wait period

## Configuration Priority
1. **Command Line Arguments** (highest priority)
2. **Environment Variables** 
3. **Configuration File**
4. **Default Behavior** (start immediately)

## Usage Examples

### Production Deployment
```bash
# Set in .env file for daily 2 AM start
START_TIME=02:00

# Run the watcher
python run_file_watcher.py
```

### One-time Scheduled Run
```bash
# Start at 6 PM today/tomorrow
python run_file_watcher.py --start-time 18:00
```

### Testing
```bash
# Start immediately (no schedule)
python run_file_watcher.py

# Or explicitly set immediate start
python run_file_watcher.py --start-time ""
```

## Notes
- Invalid time formats are logged as errors and fallback to immediate start
- The polling interval (`POLLING_INTERVAL`) remains unchanged after starting
- Each day, you need to restart the service to reschedule for the next day
- Use system schedulers (cron, systemd timers, Task Scheduler) for daily restarts