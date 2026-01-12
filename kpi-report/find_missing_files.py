"""
Script to find which CSV files from source folder are missing in the merged CSV file.
"""
import pandas as pd
from pathlib import Path
from datetime import datetime
import re

def parse_csv_filename(filename: str) -> dict:
    """
    Parse CSV filename: M_serialNumber_siteNumber_cellIdentifyNumber_date_time.csv
    """
    try:
        name = filename.replace('.csv', '')
        # Remove M_ prefix if present
        if name.startswith('M_'):
            name = name[2:]
        parts = name.split('_')
        
        if len(parts) < 5:
            return None
        
        serial_number = parts[0]
        site_number = parts[1]
        cell_identify = parts[2]
        date_str = parts[3]  # YYYYMMDD
        time_str = parts[4]  # HHMM
        
        file_datetime = datetime.strptime(f"{date_str}{time_str}", "%Y%m%d%H%M")
        
        return {
            'filename': filename,
            'serial_number': serial_number,
            'site_number': site_number,
            'cell_identify': cell_identify,
            'datetime': file_datetime,
            'datetime_str': file_datetime.strftime('%Y-%m-%d %H:%M:%S')
        }
    except Exception as e:
        print(f"Error parsing {filename}: {str(e)}")
        return None

# Paths
source_folder = Path(r"D:\nms\csv_output")
merged_csv_path = Path(r"c:\Users\NYBSYS PC\Downloads\142026\all_data_merged.csv")

# Date range filter (same as used in merge)
start_date_time = datetime.strptime("2025-12-29 00:00:00", "%Y-%m-%d %H:%M:%S")
end_date_time = datetime.strptime("2026-01-04 23:59:59", "%Y-%m-%d %H:%M:%S")

print(f"Date range filter: {start_date_time} to {end_date_time}")
print("Step 1: Reading merged CSV file...")
df_merged = pd.read_csv(merged_csv_path, low_memory=False)
print(f"Merged CSV has {len(df_merged)} rows")
print(f"Columns: {df_merged.columns.tolist()[:10]}...")

# Convert _time to datetime for comparison
if '_time' in df_merged.columns:
    df_merged['_time'] = pd.to_datetime(df_merged['_time'])

# Get unique combinations of metadata from merged file
print("\nStep 2: Extracting unique combinations from merged CSV...")
merged_combinations = set()
for _, row in df_merged[['serial_number', 'site_number', 'cell_identify', '_time']].iterrows():
    # Format time to match filename format (YYYYMMDD_HHMM)
    # Convert serial_number to string and strip leading zeros for comparison
    serial = str(row['serial_number']).lstrip('0') if pd.notna(row['serial_number']) else ''
    time_str = row['_time'].strftime('%Y%m%d_%H%M')
    key = f"{serial}_{row['site_number']}_{row['cell_identify']}_{time_str}"
    merged_combinations.add(key)

print(f"Found {len(merged_combinations)} unique combinations in merged CSV")

# Get all source CSV files
print("\nStep 3: Scanning source folder...")
source_files = list(source_folder.glob("*.csv"))
print(f"Found {len(source_files)} CSV files in source folder")

# Parse all source filenames
print("\nStep 4: Parsing source filenames...")
source_file_info = []
for csv_file in source_files:
    file_info = parse_csv_filename(csv_file.name)
    if file_info:
        source_file_info.append(file_info)

print(f"Successfully parsed {len(source_file_info)} filenames")

# Find missing files
print("\nStep 5: Finding missing files...")
missing_files = []
missing_outside_range = []
for file_info in source_file_info:
    time_str = file_info['datetime'].strftime('%Y%m%d_%H%M')
    # Strip leading zeros from serial number for comparison
    serial = file_info['serial_number'].lstrip('0')
    key = f"{serial}_{file_info['site_number']}_{file_info['cell_identify']}_{time_str}"
    
    if key not in merged_combinations:
        # Check if file is within date range
        if start_date_time <= file_info['datetime'] <= end_date_time:
            missing_files.append(file_info)
        else:
            missing_outside_range.append(file_info)

print(f"\n{'='*60}")
print(f"RESULTS:")
print(f"{'='*60}")
print(f"Total source files: {len(source_file_info)}")
print(f"Files within date range: {len([f for f in source_file_info if start_date_time <= f['datetime'] <= end_date_time])}")
print(f"Files outside date range: {len([f for f in source_file_info if f['datetime'] < start_date_time or f['datetime'] > end_date_time])}")
print(f"Unique combinations in merged: {len(merged_combinations)}")
print(f"Missing files (within date range): {len(missing_files)}")
print(f"Missing files (outside date range): {len(missing_outside_range)}")

if missing_files:
    print(f"\n{'='*60}")
    print(f"MISSING FILES WITHIN DATE RANGE (first 50):")
    print(f"{'='*60}")
    for i, file_info in enumerate(missing_files[:50], 1):
        print(f"{i}. {file_info['filename']}")
        print(f"   Serial: {file_info['serial_number']}, Site: {file_info['site_number']}, Cell: {file_info['cell_identify']}, Time: {file_info['datetime_str']}")
    
    # Save missing files within range to a text file
    output_file = Path(r"D:\nms\nms-kpi-generator\kpi-report\missing_files_in_range.txt")
    with open(output_file, 'w') as f:
        f.write(f"Missing Files Within Date Range Report\n")
        f.write(f"Date Range: {start_date_time} to {end_date_time}\n")
        f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Total source files in range: {len([fi for fi in source_file_info if start_date_time <= fi['datetime'] <= end_date_time])}\n")
        f.write(f"Missing files in range: {len(missing_files)}\n")
        f.write(f"\n{'='*80}\n\n")
        for file_info in missing_files:
            f.write(f"{file_info['filename']}\n")
    
    print(f"\n{'='*60}")
    print(f"Missing files (within range) saved to: {output_file}")
    print(f"{'='*60}")
else:
    print("\n✓ No missing files within the date range! All files are present in the merged CSV.")

if missing_outside_range:
    print(f"\n{'='*60}")
    print(f"FILES OUTSIDE DATE RANGE (first 20):")
    print(f"{'='*60}")
    for i, file_info in enumerate(missing_outside_range[:20], 1):
        print(f"{i}. {file_info['filename']}")
        print(f"   Time: {file_info['datetime_str']} ({'BEFORE' if file_info['datetime'] < start_date_time else 'AFTER'} range)")
    
    # Save outside range files to a text file
    output_file_outside = Path(r"D:\nms\nms-kpi-generator\kpi-report\missing_files_outside_range.txt")
    with open(output_file_outside, 'w') as f:
        f.write(f"Files Outside Date Range Report\n")
        f.write(f"Date Range: {start_date_time} to {end_date_time}\n")
        f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Files outside range: {len(missing_outside_range)}\n")
        f.write(f"\n{'='*80}\n\n")
        for file_info in missing_outside_range:
            status = 'BEFORE' if file_info['datetime'] < start_date_time else 'AFTER'
            f.write(f"{file_info['filename']} - {status} range\n")
    
    print(f"\nFiles outside range saved to: {output_file_outside}")

# Additional analysis
print(f"\n{'='*60}")
print(f"ADDITIONAL ANALYSIS:")
print(f"{'='*60}")
files_in_range = [fi for fi in source_file_info if start_date_time <= fi['datetime'] <= end_date_time]
print(f"Expected files in date range: {len(files_in_range)}")
print(f"Actual rows in merged CSV: {len(df_merged)}")
print(f"Difference: {len(df_merged) - len(files_in_range)}")
print(f"\nPercentage coverage: {(len(merged_combinations) / len(files_in_range) * 100):.2f}%")
