# FTP XML KPI Report Generator - Usage Guide

## Overview

This endpoint connects to an FTP server, downloads a ZIP file containing XML files, extracts and parses them, filters by date range and device serial number, and generates KPI reports.

## Endpoint

`POST /counter/generateKpiReportFromFtpXml`

## Filename Format

The XML files in the ZIP should follow this naming pattern:

```
A20250717.1055--600-1100--600_2C7AF4.00103000327.xml
```

Where:

- `A` - Prefix (always present)
- `20250717.1055` - Start date and time (YYYYMMDD.HHMM)
- `1100` - End time (HHMM)
- `00103000327` - Device serial number

## Request Parameters

| Parameter     | Type          | Required | Description                                                              |
| ------------- | ------------- | -------- | ------------------------------------------------------------------------ |
| ftp_host      | string        | Yes      | FTP server hostname or IP address                                        |
| ftp_username  | string        | Yes      | FTP username                                                             |
| ftp_password  | string        | Yes      | FTP password                                                             |
| ftp_port      | integer       | No       | FTP port (default: 21)                                                   |
| zip_file_path | string        | Yes      | Path to ZIP file on FTP server (e.g., `/data/counters.zip`)              |
| startDate     | datetime      | No       | Filter files from this date (format: YYYY-MM-DD or YYYY-MM-DD HH:MM:SS)  |
| endDate       | datetime      | No       | Filter files until this date (format: YYYY-MM-DD or YYYY-MM-DD HH:MM:SS) |
| serial_number | string        | No       | Filter files by device serial number (e.g., "00103000327")               |
| kpi_list      | array[string] | No       | List of specific KPIs to calculate (defaults to all KPIs if omitted)     |
| return_type   | string        | No       | Output format: `csv`, `excel`, or omit for JSON                          |

## Counter Filtering

The endpoint automatically extracts **only the counters defined in `COUNTER_AGGREGATION`**. This ensures that only relevant performance counters are processed and included in the KPI calculations.

Available counters include:

- RRC.SuccConnEstab, RRC.AttConnEstab
- ERAB.\* counters (EstabAddSuccNbr, EstabAddAttNbr, NbrReqRel, etc.)
- PDCP.\* counters (UpOctDl, UpOctUl, NbrPktLossDl, etc.)
- HO.\* handover counters
- RRU.\* radio counters
- And more...

## Response Format

### JSON Response (default)

```json
{
  "status": "success",
  "data": [
    {
      "_time": "2025-07-17 10:55:00",
      "serial_number": "00103000327",
      "filename": "A20250717.1055--600-1100--600_2C7AF4.00103000327.xml",
      "RRC.SuccConnEstab": 150.0,
      "RRC.AttConnEstab": 155.0,
      "RRC_Connection_Setup_Success_Rate[%]": 96.77,
      ...
    }
  ],
  "total_rows": 10,
  "files_processed": 10,
  "kpis_calculated": [
    "RRC_Connection_Setup_Success_Rate[%]",
    "E_RAB_Setup_Success_Rate[%]",
    ...
  ]
}
```

### File Response (CSV/Excel)

Returns a downloadable file with all counter values and calculated KPIs.

## Example Usage

### Python Example

```python
import requests
from datetime import datetime

url = "http://your-server:port/counter/generateKpiReportFromFtpXml"

data = {
    "ftp_host": "ftp.example.com",
    "ftp_username": "your_username",
    "ftp_password": "your_password",
    "ftp_port": 21,
    "zip_file_path": "/data/counters/2025-07-17.zip",
    "startDate": "2025-07-17 00:00:00",
    "endDate": "2025-07-17 23:59:59",
    "serial_number": "00103000327",
    "return_type": "excel"  # or "csv" or omit for JSON
}

response = requests.post(url, data=data)

if data.get("return_type"):
    # Save file
    with open("kpi_report.xlsx", "wb") as f:
        f.write(response.content)
else:
    # Process JSON
    result = response.json()
    print(f"Status: {result['status']}")
    print(f"Total rows: {result['total_rows']}")
    print(f"Files processed: {result['files_processed']}")
```

### cURL Example

```bash
curl -X POST "http://your-server:port/counter/generateKpiReportFromFtpXml" \
  -F "ftp_host=ftp.example.com" \
  -F "ftp_username=your_username" \
  -F "ftp_password=your_password" \
  -F "ftp_port=21" \
  -F "zip_file_path=/data/counters/2025-07-17.zip" \
  -F "startDate=2025-07-17 00:00:00" \
  -F "endDate=2025-07-17 23:59:59" \
  -F "serial_number=00103000327" \
  -F "return_type=excel" \
  --output kpi_report.xlsx
```

## Available KPIs

The following KPIs can be calculated:

- RRC_Connection_Setup_Success_Rate[%]
- wireless_DropRate[%]
- E_RAB_Setup_Success_Rate[%]
- E_RAB_Drop_Rate[%]
- E_RAB_Setup_Success_Rate(Volte)[%]
- DropRate[%](Volte)
- S1_Connet_Success_Rate[%]
- UEAverContextEstSuccRate[%]
- cellAvailability
- Downlink_Traffic_Volume[Gbytes]
- Uplink_Traffic_Volume[Gbytes]
- MaxAveActiveUserNum[PCS]
- Maximum_Active_User_Number[PCS]
- DL_Packet_Loss_Rate[%]
- UL_Packet_Loss_Rate[%]
- Average_Uplink_PRB_Utilization_Rate[%]
- Average_Downlink_PRB_Utilization_Rate[%]
- AverSuccRate_X2_HO[%]
- AverSuccRate_S1_HO[%]
- AverSuccRate_Intra_Frequency_HO[%]
- AverSuccRate_Inter_Frequency_HO[%]
- AverMiniCellRSSI[dBm]
- AverMaxCellRSSI[dBm]
- Uplink_Average_RSSI[dBm]
- KPI_VoLTE_Traffic[ms]

## Error Handling

Possible error responses:

```json
{
  "status": "error",
  "message": "Failed to connect to FTP server: Connection refused"
}
```

```json
{
  "status": "error",
  "message": "No XML files matched the filter criteria or no valid data found"
}
```

## Notes

1. The XML parsing assumes a standard 3GPP PM XML format with `<measInfo>`, `<measValue>`, and `<measType>` elements
2. Only counters defined in `COUNTER_AGGREGATION` are extracted from XML files
3. Files are filtered based on the start datetime parsed from the filename
4. Serial number filtering is exact match (case-sensitive)
5. The FTP connection is automatically closed after downloading the ZIP file
6. Multiple XML files are combined into a single DataFrame before KPI calculation
7. Results are sorted by time in ascending order
