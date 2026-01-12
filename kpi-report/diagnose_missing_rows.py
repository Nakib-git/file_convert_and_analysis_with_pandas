"""
Diagnostic script to find why 1,565 rows are missing from the merged CSV
"""
import pandas as pd
from pathlib import Path

# Load the merged CSV
merged_csv_path = Path(r"c:\Users\NYBSYS PC\Downloads\142026\all_data_merged.csv")
print("Loading merged CSV...")
df = pd.read_csv(merged_csv_path, low_memory=False)

print(f"\n{'='*60}")
print(f"MERGED CSV ANALYSIS:")
print(f"{'='*60}")
print(f"Total rows: {len(df)}")
print(f"Total columns: {len(df.columns)}")

# Check for None/NaN values in key columns
print(f"\n{'='*60}")
print(f"NULL/NaN CHECK IN KEY COLUMNS:")
print(f"{'='*60}")
print(f"serial_number - NaN count: {df['serial_number'].isna().sum()}")
print(f"site_number - NaN count: {df['site_number'].isna().sum()}")
print(f"cell_identify - NaN count: {df['cell_identify'].isna().sum()}")
print(f"_time - NaN count: {df['_time'].isna().sum()}")

# Check for 'Unknown' or None string values
print(f"\n{'='*60}")
print(f"'UNKNOWN' OR 'NONE' STRING VALUES:")
print(f"{'='*60}")
if 'site_number' in df.columns:
    unknown_count = df[df['site_number'] == 'Unknown'].shape[0]
    none_str_count = df[df['site_number'] == 'None'].shape[0]
    print(f"site_number == 'Unknown': {unknown_count} rows")
    print(f"site_number == 'None': {none_str_count} rows")
    
    # Show unique site_number values
    print(f"\nUnique site_number values (first 20): {df['site_number'].unique()[:20]}")
    print(f"Total unique site_number values: {df['site_number'].nunique()}")

# Check duplicates
print(f"\n{'='*60}")
print(f"DUPLICATE CHECK:")
print(f"{'='*60}")
duplicates = df.duplicated()
print(f"Total duplicate rows (all columns): {duplicates.sum()}")

# Check duplicates in metadata columns only
metadata_cols = ['serial_number', 'site_number', 'cell_identify', '_time']
duplicates_metadata = df.duplicated(subset=metadata_cols)
print(f"Duplicate rows (metadata only): {duplicates_metadata.sum()}")

# Simulate the groupby operation
print(f"\n{'='*60}")
print(f"SIMULATING GROUPBY OPERATION:")
print(f"{'='*60}")

df['_time'] = pd.to_datetime(df['_time'])
df['time_group'] = df['_time'].dt.strftime('%Y%m%d_%H%M%S')

print(f"Rows before groupby: {len(df)}")

# Group by the same columns as in the code
grouped = df.groupby(['serial_number', 'site_number', 'cell_identify', 'time_group'])
print(f"Number of groups: {len(grouped)}")

# Count total rows in all groups
total_rows_in_groups = sum(len(group_df) for _, group_df in grouped)
print(f"Total rows in all groups: {total_rows_in_groups}")
print(f"Difference from original: {len(df) - total_rows_in_groups}")

# Check if any rows were excluded from groupby
if len(df) != total_rows_in_groups:
    print(f"\n⚠️  WARNING: {len(df) - total_rows_in_groups} rows were excluded from groupby!")
    print("This happens when grouping columns contain NaN values.")
    
    # Find rows that would be excluded
    print("\nChecking which rows have NaN in grouping columns...")
    mask_nan = df['serial_number'].isna() | df['site_number'].isna() | df['cell_identify'].isna() | df['time_group'].isna()
    excluded_rows = df[mask_nan]
    print(f"Rows with NaN in grouping columns: {len(excluded_rows)}")
    
    if len(excluded_rows) > 0:
        print("\nFirst 10 excluded rows:")
        print(excluded_rows[['serial_number', 'site_number', 'cell_identify', '_time']].head(10))

# Now simulate the concatenation and drop_duplicates
print(f"\n{'='*60}")
print(f"SIMULATING CONCAT AND DROP_DUPLICATES:")
print(f"{'='*60}")

df_final_list = []
for group_key, group_df in grouped:
    # Simulate _prepare_group_dataframe
    group_df_copy = group_df.copy()
    group_df_copy = group_df_copy.drop(columns=['time_group'], errors='ignore')
    df_final_list.append(group_df_copy)

print(f"Number of dataframes to concat: {len(df_final_list)}")
df_final = pd.concat(df_final_list, ignore_index=True)
print(f"Rows after concat (before drop_duplicates): {len(df_final)}")

df_final_no_dups = df_final.drop_duplicates()
print(f"Rows after drop_duplicates: {len(df_final_no_dups)}")
print(f"Duplicates removed: {len(df_final) - len(df_final_no_dups)}")

# Expected from source files
print(f"\n{'='*60}")
print(f"COMPARISON WITH EXPECTED:")
print(f"{'='*60}")
print(f"Expected files in date range: 161,359")
print(f"Actual rows in merged CSV: {len(df)}")
print(f"Missing: {161359 - len(df)}")
print(f"\nAfter drop_duplicates: {len(df_final_no_dups)}")
print(f"Missing after drop_duplicates: {161359 - len(df_final_no_dups)}")

# Check for rows from serial 00101000134 (the one with "Unknown" site)
print(f"\n{'='*60}")
print(f"CHECKING FOR PROBLEMATIC SERIAL (00101000134):")
print(f"{'='*60}")
serial_mask = df['serial_number'].astype(str).str.contains('101000134', na=False)
serial_df = df[serial_mask]
print(f"Rows with serial containing '101000134': {len(serial_df)}")
if len(serial_df) > 0:
    print(f"Unique site_numbers for this serial: {serial_df['site_number'].unique()}")
    print(f"Sample rows:")
    print(serial_df[['serial_number', 'site_number', 'cell_identify', '_time']].head())

print(f"\n{'='*60}")
print(f"SUMMARY:")
print(f"{'='*60}")
print(f"The 1,565 missing files are likely because:")
print(f"1. Rows with NaN/None in grouping columns are excluded by groupby")
print(f"2. Files with site_number='Unknown' or None might be excluded")
print(f"3. Check if serial 00101000134 exists in the merged CSV")
