# Performance Optimization for Large XML File Processing

## Changes Made

### 1. **Parallel Processing**

- Added multiprocessing support for XML file parsing
- Uses 75% of available CPU cores automatically
- Processes files in parallel when more than 10 files are detected
- **Expected speedup: 3-6x faster** depending on CPU cores

### 2. **Progress Tracking**

- Prints progress every 100 files processed
- Shows percentage completion
- Displays chunk processing status during DataFrame concatenation

### 3. **Memory-Efficient Data Handling**

- Processes large datasets in chunks (1000 files per chunk)
- Uses `copy=False` in pandas concat to reduce memory usage
- Clears intermediate data structures after use

### 4. **Optimized Excel Export**

- **For datasets > 50,000 rows**: Uses `xlsxwriter` (much faster)
- **For datasets ≤ 50,000 rows**: Uses `openpyxl` (better formatting)
- Writes Excel data in chunks of 10,000 rows
- Shows progress during Excel writing

### 5. **Smart Format Recommendations**

- Warns when Excel export will be slow (>100k rows)
- Recommends CSV for very large datasets

## Installation Required

Add `xlsxwriter` to your requirements.txt:

```bash
pip install xlsxwriter
```

Or add to requirements.txt:

```
xlsxwriter>=3.1.0
```

## Performance Improvements

### Before Optimization:

- **150,000 XML files**: ~2.5 hours
- Sequential processing
- Memory issues with large datasets
- Slow Excel writing

### After Optimization (Expected):

- **150,000 XML files**: ~20-40 minutes (depends on CPU cores and disk speed)
- Parallel processing: 3-6x faster XML parsing
- Memory-efficient chunked processing
- Fast Excel writing with progress tracking

## Recommendations for Best Performance

### 1. **Use CSV for Very Large Datasets**

For datasets with > 100,000 rows, CSV is significantly faster:

- CSV generation: ~1-2 minutes
- Excel generation: ~10-30 minutes

### 2. **Optimize CPU Usage**

- More CPU cores = faster processing
- The code uses 75% of available cores automatically

### 3. **Disk Speed Matters**

- Use SSD for storing XML files if possible
- Faster disk I/O significantly improves XML reading speed

### 4. **Memory Considerations**

- For 150,000 XML files, expect ~8-16GB RAM usage
- The code processes in chunks to avoid out-of-memory errors

## Usage Examples

### Fast Processing with CSV Output:

```python
return_type = "csv"  # Fastest option
```

### Moderate Dataset with Excel:

```python
return_type = "excel"  # Automatically uses best method
```

### Monitor Progress:

Check the console/logs for progress updates:

```
Processing 150000 XML files in parallel...
Using 12 parallel workers
Processed 100/150000 files (0%)
Processed 200/150000 files (0%)
...
Combined chunk 1/150
...
Calculating 25 KPIs...
KPI calculation completed
Generating Excel file with 150000 rows...
Written 10000/150000 rows to Excel
Written 20000/150000 rows to Excel
...
```

## Troubleshooting

### If Processing is Still Slow:

1. Check CPU usage - should be high during parallel processing
2. Check disk I/O - should be active when reading files
3. Consider using CSV instead of Excel for output
4. Check if antivirus is scanning files (can slow down)

### Memory Issues:

If you get out-of-memory errors:

1. Process fewer files at once
2. Use CSV output (less memory intensive)
3. Close other applications to free RAM

### Excel File Too Large:

Excel has a limit of 1,048,576 rows:

- If you need more, use CSV format
- Or split the data into multiple Excel files
