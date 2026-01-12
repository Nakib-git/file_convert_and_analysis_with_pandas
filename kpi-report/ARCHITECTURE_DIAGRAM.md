# XML File Watcher System Architecture

## System Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                      FTP Server (Remote)                        │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  /xml_files/                      /csv_files/                      │
│  ├─ A20251227.0000...345.xml      ├─ ...cell26523429_...csv    │
│  ├─ A20251227.0005...345.xml      ├─ ...cell26523430_...csv    │
│  └─ ...                            ├─ ...cell26523431_...csv    │
│                                    └─ ... (multiple per XML)    │
│  └─ ...                            └─ ...                       │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
                              ▲  │
                              │  │
                         FTP  │  │ FTP
                     Download │  │ Upload
                              │  ▼
┌─────────────────────────────────────────────────────────────────┐
│              XML File Watcher Service (Local)                   │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  File Scanner (Background Thread)                         │ │
│  │  • Polls FTP every N seconds                              │ │
│  │  • Lists XML files                                        │ │
│  │  • Filters new files using processed_files.json          │ │
│  └───────────────────────────────────────────────────────────┘ │
│                            │                                    │
│                            ▼                                    │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  File Processor                                           │ │
│  │  1. Parse filename → extract metadata                     │ │
│  │  2. Download XML from FTP                                 │ │
│  │  3. Parse XML → extract counters                          │ │
│  │  4. Group by cellIdentity                                 │ │
│  │  5. Generate CSV files                                    │ │
│  │  6. Upload CSV files to FTP                               │ │
│  │  7. Mark as processed                                     │ │
│  └───────────────────────────────────────────────────────────┘ │
│                            │                                    │
│                            ▼                                    │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  Tracking System                                          │ │
│  │  • processed_files.json (persistent storage)             │ │
│  │  • Prevents duplicate processing                         │ │
│  │  • Survives service restarts                             │ │
│  └───────────────────────────────────────────────────────────┘ │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
                              ▲
                              │
                        REST API
                              │
                              │
┌─────────────────────────────────────────────────────────────────┐
│                   FastAPI Server (Optional)                     │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  POST   /fileWatcher/start          → Start watcher            │
│  POST   /fileWatcher/stop           → Stop watcher             │
│  GET    /fileWatcher/status         → Get status               │
│  GET    /fileWatcher/processed-files → List processed files    │
│  POST   /fileWatcher/run-once       → Single scan              │
│  DELETE /fileWatcher/reset-tracking → Reset tracking           │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

## Data Flow

### 1. File Detection
```
FTP Server (/xml_files)
    │
    ├─► List all .xml files
    │
    ├─► Filter using processed_files.json
    │
    └─► New files only
```

### 2. Filename Parsing
```
Input:  A20251227.0000--600-0005--600_2C7AF4.00103000345.xml

Parse:  ┌─────────────────────────────────────────┐
        │ Date:         20251227                  │
        │ Start Time:   0000                      │
        │ End Time:     0005                      │
        │ Site Name:    2C7AF4 (from 600_2C7AF4) │
        │ Serial:       00103000345               │
        └─────────────────────────────────────────┘

Note: cellIdentity is NOT in filename - extracted from XML content (measObjLdn)
```

### 3. XML Processing
```
XML Content
    │
    ├─► Parse with ElementTree
    │
    ├─► Extract namespace: 3GPP measCollec
    │
    ├─► Get granPeriod (beginTime/endTime)
    │
    ├─► Extract measTypes (counter names)
    │
    ├─► Extract measValues (counter data)
    │
    └─► Extract cellIdentity from measObjLdn
        Example: "CellIdentity=26523429,SctpAssoc=1" → cellIdentity = "26523429"
                 "CellIdentity=26523430,SctpAssoc=1" → cellIdentity = "26523430"
        
        Note: Multiple cellIdentity values in same XML → Multiple CSV files
              Same serial, site, datetime but different cellIdentity
```

### 4. Data Organization
```
Raw Data
    │
    └─► Group by cellIdentity
         │
         ├─► Cell 1 → DataFrame
         │
         ├─► Cell 2 → DataFrame
         │
         └─► Cell 3 → DataFrame
```

### 5. CSV Generation
```
For each cellIdentity:

DataFrame
    │
    ├─► Add metadata (serial, site, dates)
    │
    ├─► Convert to CSV
    │
    └─► Generate filename:
        00103000345_2C7AF4_cell26523429_2025-12-27_00-00_to_00-05.csv
        00103000345_2C7AF4_cell26523430_2025-12-27_00-00_to_00-05.csv
        (One CSV per unique cellIdentity in the XML)
```

### 6. Upload & Tracking
```
CSV Files
    │
    ├─► Upload to FTP (/csv_files)
    │
    └─► Mark XML as processed
        │
        └─► Update processed_files.json
```

## Component Architecture

### Core Components

```
┌─────────────────────────────────────────────────────────┐
│                 XMLFileWatcher Class                    │
├─────────────────────────────────────────────────────────┤
│                                                         │
│  Properties:                                            │
│  • ftp_host, ftp_username, ftp_password                │
│  • ftp_source_directory, ftp_output_directory          │
│  • processed_files (Set)                               │
│  • polling_interval                                     │
│                                                         │
│  Methods:                                               │
│  • start()              → Start background thread       │
│  • stop()               → Stop gracefully              │
│  • run_once()           → Single scan cycle            │
│  • _watch_loop()        → Main loop (private)          │
│  • _scan_and_process()  → Process files (private)      │
│  • _process_xml_file()  → Process one file (private)   │
│  • _parse_filename()    → Extract metadata (private)   │
│  • _parse_xml_content() → Parse XML (private)          │
│  • _upload_csv_to_ftp() → Upload CSV (private)         │
│                                                         │
└─────────────────────────────────────────────────────────┘
```

### File Structure

```
kpi-report/
│
├── services/
│   ├── __init__.py
│   └── xml_file_watcher.py         ← Core service class
│
├── api/
│   ├── file_watcher_router.py      ← FastAPI endpoints
│   ├── ftp_counter_router.py
│   ├── kpi_router.py
│   └── counter_router.py
│
├── main.py                          ← FastAPI app (includes router)
├── run_file_watcher.py              ← Standalone runner
├── test_file_watcher.py             ← Testing utilities
│
├── file_watcher_config_example.json ← Config template
├── processed_files.json             ← Tracking file (auto-created)
├── file_watcher.log                 ← Log file (auto-created)
│
├── FILE_WATCHER_README.md           ← Full documentation
├── QUICK_START_FILE_WATCHER.md      ← Quick start guide
└── IMPLEMENTATION_SUMMARY.md        ← This file
```

## Execution Modes

### Mode 1: FastAPI Integration
```
┌──────────────┐
│ uvicorn      │
│ main:app     │
└──────┬───────┘
       │
       ├─► Includes file_watcher_router
       │
       └─► API Controls:
           • POST /fileWatcher/start
           • POST /fileWatcher/stop
           • GET  /fileWatcher/status
```

### Mode 2: Standalone Continuous
```
┌──────────────────────┐
│ python               │
│ run_file_watcher.py  │
│ --config config.json │
└──────┬───────────────┘
       │
       └─► Runs in foreground
           Logs to console + file
```

### Mode 3: Standalone Single Run
```
┌──────────────────────┐
│ python               │
│ run_file_watcher.py  │
│ --config config.json │
│ --once               │
└──────┬───────────────┘
       │
       └─► Runs once and exits
           Perfect for cron jobs
```

## State Management

```
processed_files.json
├─────────────────────────────────────────┐
│ {                                       │
│   "processed_files": [                  │
│     "A20251227.0000...345.xml",        │
│     "A20251227.0005...345.xml",        │
│     "A20251227.0010...345.xml"         │
│   ],                                    │
│   "last_updated": "2025-12-30T10:30:00"│
│ }                                       │
└─────────────────────────────────────────┘
       ▲           │
       │           │
    Read on     Save after
    startup     each file
```

## Error Handling Flow

```
                    ┌─ FTP Connection Error
                    │  └─► Log error, retry next cycle
                    │
Process File  ──────┼─ Parse Error
                    │  └─► Log error, skip file, continue
                    │
                    ├─ Empty File
                    │  └─► Log warning, skip file
                    │
                    └─ Upload Error
                       └─► Log error, mark as processed anyway
```

## Threading Model

```
Main Thread
    │
    ├─► Start watcher
    │   │
    │   └─► Spawn Background Thread
    │       │
    │       ├─► Loop:
    │       │   ├─► Scan FTP
    │       │   ├─► Process new files
    │       │   └─► Sleep (polling_interval)
    │       │
    │       └─► Until stop event
    │
    └─► Wait or handle API requests
```

## CSV Output Schema

```
┌──────────────┬─────────────────────────────────────────────┐
│ Column       │ Description                                 │
├──────────────┼─────────────────────────────────────────────┤
│ cellIdentity │ Cell ID (extracted from measObjLdn)        │
│ measObjLdn   │ Full measurement object LDN                │
│ serial_number│ Device serial (from filename)              │
│ site_name    │ Site identifier (from filename)            │
│ beginTime    │ Start datetime (from XML granPeriod)       │
│ endTime      │ End datetime (from XML granPeriod)         │
│ RRC.Att...   │ Performance counter 1                      │
│ RRC.Succ...  │ Performance counter 2                      │
│ ERAB.Nbr...  │ Performance counter 3                      │
│ ...          │ ... (all counters from XML)                │
└──────────────┴─────────────────────────────────────────────┘
```

## Integration Points

### With Existing Code
```
ftp_counter_router.py
    │
    ├─► connect_to_ftp()          → Used by file watcher
    ├─► parse_filename()          → Similar logic adapted
    └─► parse_xml_file()          → Core XML parsing reused
```

### With FastAPI
```
main.py
    │
    └─► app.include_router(file_watcher_router.router)
        │
        └─► Adds /fileWatcher/* endpoints
```

## Security Layers

```
┌─────────────────────────────────────────┐
│ Configuration Level                     │
│ • FTP credentials in config file        │
│ • Not committed to Git                  │
└─────────────────────────────────────────┘
                │
                ▼
┌─────────────────────────────────────────┐
│ Runtime Level                           │
│ • Credentials in memory only            │
│ • No logging of passwords               │
└─────────────────────────────────────────┘
                │
                ▼
┌─────────────────────────────────────────┐
│ Network Level                           │
│ • FTP connection (can upgrade to FTPS)  │
│ • Consider VPN for production           │
└─────────────────────────────────────────┘
                │
                ▼
┌─────────────────────────────────────────┐
│ Access Control Level                    │
│ • FTP user permissions                  │
│ • API authentication (add in prod)      │
└─────────────────────────────────────────┘
```

## Performance Characteristics

```
┌────────────────────┬──────────────────────────────────┐
│ Metric             │ Value                            │
├────────────────────┼──────────────────────────────────┤
│ Polling Interval   │ 60s (configurable 10-3600s)     │
│ Processing Speed   │ ~1-2 files/second               │
│ Memory Usage       │ Low (one file at a time)        │
│ CPU Usage          │ Low (mostly I/O bound)          │
│ Network Usage      │ Depends on file sizes           │
│ Concurrent Files   │ Sequential (no parallel)        │
│ Max Files/Batch    │ Unlimited                       │
└────────────────────┴──────────────────────────────────┘
```

## Monitoring Points

```
Logs → file_watcher.log
    ├─► Connection events
    ├─► Files processed
    ├─► Errors encountered
    └─► Performance metrics

API → /fileWatcher/status
    ├─► is_running
    ├─► processed_files_count
    └─► configuration

Tracking → processed_files.json
    ├─► List of processed files
    └─► Last update timestamp
```
