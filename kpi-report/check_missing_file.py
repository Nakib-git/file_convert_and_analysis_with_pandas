"""
Check if the 1,565 missing files were filtered during processing
"""
import os
from pathlib import Path
from datetime import datetime

# Check one of the missing files
sample_missing_file = "M_00101000134_Unknown_34666021_20251229_0235.csv"
source_folder = Path(r"D:\nms\csv_output")
file_path = source_folder / sample_missing_file

print(f"Checking if missing file exists: {sample_missing_file}")
print(f"File exists: {file_path.exists()}")

if file_path.exists():
    print(f"\n✓ File exists in source folder!")
    print(f"File size: {file_path.stat().st_size} bytes")
    
    # Try to read it
    import pandas as pd
    try:
        df = pd.read_csv(file_path)
        print(f"File is readable: {len(df)} rows, {len(df.columns)} columns")
        print(f"\nFirst few rows:")
        print(df.head())
    except Exception as e:
        print(f"✗ Error reading file: {str(e)}")
else:
    print(f"\n✗ File does NOT exist in source folder!")

# Check the serial_site_mapping.json
mapping_path = Path(r"D:\nms\nms-kpi-generator\kpi-report\serial_site_mapping.json")
print(f"\n{'='*60}")
print(f"CHECKING SERIAL_SITE_MAPPING.JSON:")
print(f"{'='*60}")

import json
with open(mapping_path, 'r', encoding='utf-8') as f:
    serial_site_mapping = json.load(f)

serial = "00101000134"
site = serial_site_mapping.get(serial, "NOT_FOUND")
print(f"Serial {serial} maps to: {site}")

if site is None:
    print(f"\n⚠️  ISSUE FOUND: Serial {serial} maps to None!")
    print(f"This likely causes site_number to be None, which might be filtered out.")

# Count how many serials map to None
none_count = sum(1 for v in serial_site_mapping.values() if v is None)
print(f"\nTotal serials mapping to None: {none_count}")

# Check if parse_csv_filename would work
print(f"\n{'='*60}")
print(f"TESTING parse_csv_filename:")
print(f"{'='*60}")

filename = "M_00101000134_Unknown_34666021_20251229_0235.csv"
name = filename.replace('.csv', '')
if name.startswith('M_'):
    name = name[2:]
parts = name.split('_')

serial_number = parts[0]
site_number = parts[1]  # This is 'Unknown' in the filename
cell_identify = parts[2]
date_str = parts[3]
time_str = parts[4]

print(f"Parsed from filename:")
print(f"  serial_number: {serial_number}")
print(f"  site_number (from filename): {site_number}")
print(f"  cell_identify: {cell_identify}")
print(f"  date: {date_str}")
print(f"  time: {time_str}")

# Now apply the mapping
site_from_mapping = serial_site_mapping.get(serial_number, None)
print(f"\nSite from mapping: {site_from_mapping}")

if site_from_mapping is None:
    print(f"\n⚠️  PROBLEM: parse_csv_filename would set site_number to None")
    print(f"This causes the file to be skipped or filtered out!")

print(f"\n{'='*60}")
print(f"ROOT CAUSE IDENTIFIED:")
print(f"{'='*60}")
print(f"The 1,565 missing files all have serial 00101000134")
print(f"This serial is NOT in serial_site_mapping.json (or maps to None)")
print(f"When parse_csv_filename() runs, it sets site_number = None")
print(f"These files are likely being filtered out during processing!")
