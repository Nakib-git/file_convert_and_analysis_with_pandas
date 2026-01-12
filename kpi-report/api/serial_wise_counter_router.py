from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
import multiprocessing
import os
from typing import Optional
import json
import pandas as pd
import io
import re
import xml.etree.ElementTree as ET
from ftplib import FTP
from fastapi import APIRouter, Form, Request, Body
from fastapi.responses import StreamingResponse
from pathlib import Path
from pydantic import BaseModel, Field
import zipfile
import tempfile
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
import time
from dotenv import load_dotenv
from services.daily_merge_scheduler import create_ftp_connection

router = APIRouter(prefix="/serialWiseCounter", tags=["SerialWiseCounter"])


# ==================== Helper Methods for Refactored Code ====================

def _validate_request_parameters(data: 'CounterReportRequest') -> dict:
    """
    Validate request parameters and return validation result.
    
    Returns:
        dict with 'valid' (bool) and 'error' (dict) if validation fails
    """
    interval = data.interval
    file_type = data.read_file_type or "csv"
    source_type = data.source_type or "file_browser"
    
    # Validate interval (None is allowed)
    if interval is not None and interval not in ["hourly", "daily"]:
        return {
            "valid": False,
            "error": {"status": "error", "message": "interval must be 'hourly', 'daily', or None"}
        }
    
    # Validate file_type
    if file_type not in ["xml", "csv"]:
        return {
            "valid": False,
            "error": {"status": "error", "message": "file_type must be 'xml' or 'csv'"}
        }
    
    # Validate source_type
    if source_type not in ["ftp", "file_browser"]:
        return {
            "valid": False,
            "error": {"status": "error", "message": "source_type must be 'ftp' or 'file_browser'"}
        }
    
    return {"valid": True}


def _process_local_files(
    folder_path: str,
    file_type: str,
    start_date_time: Optional[datetime],
    end_date_time: Optional[datetime],
    serial_number: Optional[str]
) -> tuple[list, list]:
    """
    Process files from local folder.
    
    Returns:
        tuple: (all_files_data, corrupted_files)
    """
    all_files_data = []
    corrupted_files = []
    
    dir_path = Path(folder_path)
    if not dir_path.exists() or not dir_path.is_dir():
        raise ValueError(f"Directory not found: {folder_path}")
    
    # Find files based on file_type parameter
    if file_type == "xml":
        xml_files = list(dir_path.glob("*.xml"))
        csv_files = []
        print(f"Found {len(xml_files)} XML files")
    else:  # csv
        xml_files = []
        csv_files = list(dir_path.glob("*.csv"))
        print(f"Found {len(csv_files)} CSV files")
    
    # Filter XML files by date range
    xml_files_to_process = []
    for xml_file in xml_files:
        file_info = parse_xml_filename(xml_file.name)
        if not file_info:
            continue
        
        # Apply date filters
        if start_date_time and file_info['datetime'] < start_date_time.replace(tzinfo=None):
            continue
        if end_date_time and file_info['datetime'] > end_date_time.replace(tzinfo=None):
            continue
        
        xml_files_to_process.append(xml_file)
    
    # Filter CSV files by date range
    csv_files_to_process = []
    for csv_file in csv_files:
        file_info = parse_csv_filename(csv_file.name)
        if not file_info:
            continue
        
        # Apply date filters
        if start_date_time and file_info['datetime'] < start_date_time.replace(tzinfo=None):
            continue
        if end_date_time and file_info['datetime'] > end_date_time.replace(tzinfo=None):
            continue
        
        csv_files_to_process.append(csv_file)
    
    total_files = len(xml_files_to_process) + len(csv_files_to_process)
    print(f"Processing {total_files} files after filtering...")
    
    # Use parallel processing with batching for large datasets
    if total_files > 10:
        all_files_data, corrupted_files = _process_files_parallel(
            xml_files_to_process, csv_files_to_process, serial_number, total_files
        )
    else:
        all_files_data, corrupted_files = _process_files_sequential(
            xml_files_to_process, csv_files_to_process, serial_number
        )
    
    return all_files_data, corrupted_files


def _process_files_parallel(
    xml_files_to_process: list,
    csv_files_to_process: list,
    serial_number: Optional[str],
    total_files: int
) -> tuple[list, list]:
    """Process files using parallel processing for large datasets."""
    all_files_data = []
    corrupted_files = []
    
    # Determine number of workers (use 85% of CPU cores, max 16 for large datasets)
    num_workers = min(16, max(2, int(multiprocessing.cpu_count() * 0.85)))
    batch_size = 5000  # Process files in batches to manage memory
    print(f"Using {num_workers} parallel workers with batch size {batch_size}")
    
    all_files = xml_files_to_process + csv_files_to_process
    total_batches = (len(all_files) - 1) // batch_size + 1
    
    try:
        for batch_idx in range(0, len(all_files), batch_size):
            batch_files = all_files[batch_idx:batch_idx + batch_size]
            batch_num = batch_idx // batch_size + 1
            print(f"Processing batch {batch_num}/{total_batches} ({len(batch_files)} files)...")
            
            with ProcessPoolExecutor(max_workers=num_workers) as executor:
                futures = {}
                for file_path in batch_files:
                    if str(file_path).lower().endswith('.xml'):
                        future = executor.submit(process_xml_file_wrapper, str(file_path), serial_number)
                    else:
                        future = executor.submit(process_csv_file_wrapper, str(file_path), serial_number)
                    futures[future] = file_path.name
                
                # Collect results for this batch
                batch_processed = 0
                for future in as_completed(futures):
                    try:
                        df_temp, error = future.result(timeout=120)  # 120 second timeout
                        batch_processed += 1
                        
                        if df_temp is not None:
                            all_files_data.append(df_temp)
                        elif error:
                            corrupted_files.append({"filename": futures[future], "error": str(error)})
                    except Exception as e:
                        batch_processed += 1
                        corrupted_files.append({"filename": futures[future], "error": str(e)})
                        continue
            
            processed_so_far = min(batch_idx + batch_size, total_files)
            print(f"Batch {batch_num} complete. Total progress: {processed_so_far}/{total_files} files ({processed_so_far*100//total_files}%)")
        
        print(f"Completed parallel processing: {len(all_files_data)} files successfully parsed, {len(corrupted_files)} errors")
    
    except Exception as e:
        print(f"Parallel processing failed: {str(e)}. Falling back to optimized sequential processing...")
        all_files_data.clear()
        corrupted_files.clear()
        
    # Fallback to sequential processing
    all_files_data, corrupted_files = _process_files_sequential_with_batching(
        xml_files_to_process, csv_files_to_process, serial_number, total_files
    )
    
    return all_files_data, corrupted_files


def _process_files_sequential_with_batching(
    xml_files_to_process: list,
    csv_files_to_process: list,
    serial_number: Optional[str],
    total_files: int
) -> tuple[list, list]:
    """Fallback sequential processing with batched concatenation."""
    all_files_data = []
    corrupted_files = []
    batch_data = []
    batch_concat_size = 500  # Concat every 500 files to reduce memory overhead
    processed_count = 0
    
    # Process XML files
    for xml_file in xml_files_to_process:
        try:
            file_info = parse_xml_filename(xml_file.name)
            if not file_info:
                continue
            
            # Apply serial number filter
            if serial_number and file_info['serial_number'] != serial_number:
                continue
            
            # Parse XML
            with open(xml_file, 'rb') as f:
                xml_content = f.read()
                df = parse_xml_file(xml_content)
                
                if not df.empty:
                    # Add metadata
                    df['serial_number'] = file_info['serial_number']
                    df['site_number'] = file_info['site_number']
                    batch_data.append(df)
            
            processed_count += 1
            
            # Concat in batches to reduce memory fragmentation
            if len(batch_data) >= batch_concat_size:
                all_files_data.append(pd.concat(batch_data, ignore_index=True))
                batch_data.clear()
            
            # Progress reporting
            if processed_count % 1000 == 0:
                print(f"Fallback: Processed {processed_count}/{total_files} files ({processed_count*100//total_files}%)")
                
        except Exception as e:
            corrupted_files.append({"filename": xml_file.name, "error": str(e)})
            processed_count += 1
            continue
    
    # Process CSV files
    for csv_file in csv_files_to_process:
        try:
            file_info = parse_csv_filename(csv_file.name)
            if not file_info:
                corrupted_files.append({"filename": csv_file.name, "error": "Invalid filename format"})
                continue
            
            # Apply serial number filter
            if serial_number and file_info['serial_number'] != serial_number:
                continue
            
            # Read CSV with optimized dtypes (let pandas infer)
            df = pd.read_csv(csv_file, low_memory=False)
            
            if not df.empty:
                # Add _time column if missing
                if '_time' not in df.columns:
                    df['_time'] = file_info['datetime']
                # Add metadata if not present
                if 'serial_number' not in df.columns:
                    df['serial_number'] = file_info['serial_number']
                if 'site_number' not in df.columns:
                    df['site_number'] = file_info['site_number']
                if 'cell_identify' not in df.columns:
                    df['cell_identify'] = file_info['cell_identify']
                
                batch_data.append(df)
            
            processed_count += 1
            
            # Concat in batches
            if len(batch_data) >= batch_concat_size:
                all_files_data.append(pd.concat(batch_data, ignore_index=True))
                batch_data.clear()
            
            # Progress reporting
            if processed_count % 1000 == 0:
                print(f"Fallback: Processed {processed_count}/{total_files} files ({processed_count*100//total_files}%)")
                
        except Exception as e:
            corrupted_files.append({"filename": csv_file.name, "error": str(e)})
            processed_count += 1
            continue
    
    # Concat remaining batch data
    if batch_data:
        all_files_data.append(pd.concat(batch_data, ignore_index=True))
        batch_data.clear()
    
    print(f"Fallback complete: {len(all_files_data)} batches processed, {len(corrupted_files)} errors")
    return all_files_data, corrupted_files


def _process_files_sequential(
    xml_files_to_process: list,
    csv_files_to_process: list,
    serial_number: Optional[str]
) -> tuple[list, list]:
    """Sequential processing for small number of files."""
    all_files_data = []
    corrupted_files = []
    
    print(f"Using sequential processing for {len(xml_files_to_process) + len(csv_files_to_process)} files")
    
    # Process XML files
    for xml_file in xml_files_to_process:
        try:
            file_info = parse_xml_filename(xml_file.name)
            if not file_info:
                corrupted_files.append({"filename": xml_file.name, "error": "Invalid filename format"})
                continue
            
            # Apply serial number filter
            if serial_number and file_info['serial_number'] != serial_number:
                continue
            
            # Parse XML
            with open(xml_file, 'rb') as f:
                xml_content = f.read()
                df = parse_xml_file(xml_content)  # Already extracts cell_identify per row
                
                if not df.empty:
                    # Add metadata
                    df['serial_number'] = file_info['serial_number']
                    df['site_number'] = file_info['site_number']
                    all_files_data.append(df)
        except Exception as e:
            corrupted_files.append({"filename": xml_file.name, "error": str(e)})
            print(f"Error processing {xml_file.name}: {str(e)}")
            continue
    
    # Process CSV files
    for csv_file in csv_files_to_process:
        try:
            file_info = parse_csv_filename(csv_file.name)
            if not file_info:
                corrupted_files.append({"filename": csv_file.name, "error": "Invalid filename format"})
                continue
            
            # Apply serial number filter
            if serial_number and file_info['serial_number'] != serial_number:
                continue
            
            # Read CSV
            df = pd.read_csv(csv_file)
            
            if not df.empty:
                # Add _time column if missing
                if '_time' not in df.columns:
                    df['_time'] = file_info['datetime']
                # Add metadata if not present
                if 'serial_number' not in df.columns:
                    df['serial_number'] = file_info['serial_number']
                if 'site_number' not in df.columns:
                    df['site_number'] = file_info['site_number']
                if 'cell_identify' not in df.columns:
                    df['cell_identify'] = file_info['cell_identify']
                
                all_files_data.append(df)
        except Exception as e:
            corrupted_files.append({"filename": csv_file.name, "error": str(e)})
            print(f"Error processing {csv_file.name}: {str(e)}")
            continue
    
    return all_files_data, corrupted_files


def _process_ftp_files(
    file_type: str,
    start_date_time: Optional[datetime],
    end_date_time: Optional[datetime],
    serial_number: Optional[str]
) -> tuple[list, list]:
    """
    Process files from FTP server.
    
    Returns:
        tuple: (all_files_data, corrupted_files)
    """
    all_files_data = []
    corrupted_files = []
    
    # Get FTP credentials from environment
    ftp_host = os.getenv('FTP_HOST')
    ftp_username = os.getenv('FTP_USERNAME')
    ftp_password = os.getenv('FTP_PASSWORD')
    ftp_port = int(os.getenv('FTP_PORT', '21'))
    ftp_xml_directory = os.getenv('FTP_SOURCE_DIR', '/')
    ftp_csv_directory = os.getenv('FTP_OUTPUT_DIR', '/')
    
    ftp = create_ftp_connection(ftp_host, ftp_port, ftp_username, ftp_password)
    if ftp is None:
        raise ValueError("Failed to connect to FTP server")
    
    try:
        # Navigate to appropriate directory based on file_type
        target_directory = ftp_xml_directory if file_type == "xml" else ftp_csv_directory
        if target_directory and target_directory != "/":
            ftp.cwd(target_directory)
            print(f"Navigated to FTP directory: {target_directory}")
        
        # List files based on file_type
        print(f"Listing {file_type.upper()} files from FTP server...")
        all_files = ftp.nlst()
        
        if file_type == "xml":
            xml_files = [f for f in all_files if f.lower().endswith('.xml')]
            csv_files = []
            print(f"Found {len(xml_files)} XML files on FTP")
        else:  # csv
            xml_files = []
            csv_files = [f for f in all_files if f.lower().endswith('.csv')]
            print(f"Found {len(csv_files)} CSV files on FTP")
        
        # Pre-filter files by date and serial before downloading
        xml_files_to_process = _filter_xml_files(xml_files, start_date_time, end_date_time, serial_number)
        csv_files_to_process = _filter_csv_files(csv_files, start_date_time, end_date_time, serial_number)
        
        total_files = len(xml_files_to_process) + len(csv_files_to_process)
        print(f"Processing {total_files} files after filtering...")
        
        if total_files == 0:
            ftp.quit()
            raise ValueError("No files match the specified filters")
        
        # Close initial FTP connection - will create new ones per batch
        ftp.quit()
        
        # Process files in batches to manage memory for large datasets
        all_files_data, corrupted_files = _process_ftp_files_in_batches(
            xml_files_to_process, csv_files_to_process,
            ftp_host, ftp_port, ftp_username, ftp_password,
            ftp_xml_directory, ftp_csv_directory, total_files
        )
        
    except Exception as e:
        try:
            ftp.quit()
        except:
            pass
        raise e
    
    return all_files_data, corrupted_files


def _filter_xml_files(
    xml_files: list,
    start_date_time: Optional[datetime],
    end_date_time: Optional[datetime],
    serial_number: Optional[str]
) -> list:
    """Filter XML files by date range and serial number."""
    xml_files_to_process = []
    for xml_filename in xml_files:
        file_info = parse_xml_filename(xml_filename)
        if not file_info:
            continue
        if start_date_time and file_info['datetime'] < start_date_time.replace(tzinfo=None):
            continue
        if end_date_time and file_info['datetime'] > end_date_time.replace(tzinfo=None):
            continue
        if serial_number and file_info['serial_number'] != serial_number:
            continue
        xml_files_to_process.append(xml_filename)
    return xml_files_to_process


def _filter_csv_files(
    csv_files: list,
    start_date_time: Optional[datetime],
    end_date_time: Optional[datetime],
    serial_number: Optional[str]
) -> list:
    """Filter CSV files by date range and serial number."""
    csv_files_to_process = []
    for csv_filename in csv_files:
        file_info = parse_csv_filename(csv_filename)
        if not file_info:
            continue
        if start_date_time and file_info['datetime'] < start_date_time.replace(tzinfo=None):
            continue
        if end_date_time and file_info['datetime'] > end_date_time.replace(tzinfo=None):
            continue
        if serial_number and file_info['serial_number'] != serial_number:
            continue
        csv_files_to_process.append(csv_filename)
    return csv_files_to_process


def _process_ftp_files_in_batches(
    xml_files_to_process: list,
    csv_files_to_process: list,
    ftp_host: str,
    ftp_port: int,
    ftp_username: str,
    ftp_password: str,
    ftp_xml_directory: str,
    ftp_csv_directory: str,
    total_files: int
) -> tuple[list, list]:
    """Process FTP files in batches to manage memory."""
    all_files_data = []
    corrupted_files = []
    batch_size = 2500  # Process 2500 files at a time (optimized for 150K+ files)
    concat_batch_size = 200  # Concat every 200 files to reduce memory fragmentation
    processed_count = 0
    batch_data = []
    
    # Process XML files in batches
    for i in range(0, len(xml_files_to_process), batch_size):
        batch = xml_files_to_process[i:i + batch_size]
        batch_num = i//batch_size + 1
        total_xml_batches = (len(xml_files_to_process)-1)//batch_size + 1
        print(f"Processing XML batch {batch_num}/{total_xml_batches} ({len(batch)} files)")
        
        # Create new FTP connection for this batch
        ftp_batch = create_ftp_connection(ftp_host, ftp_port, ftp_username, ftp_password)
        if ftp_batch and ftp_xml_directory and ftp_xml_directory != "/":
            ftp_batch.cwd(ftp_xml_directory)
        
        for xml_filename in batch:
            try:
                file_info = parse_xml_filename(xml_filename)
                if not file_info:
                    corrupted_files.append({"filename": xml_filename, "error": "Invalid filename format"})
                    processed_count += 1
                    continue
                
                # Download and parse
                xml_data = io.BytesIO()
                ftp_batch.retrbinary(f'RETR {xml_filename}', xml_data.write)
                xml_data.seek(0)
                xml_content = xml_data.read()
                
                # Parse XML (cell_identify is extracted per row in parse_xml_file)
                df = parse_xml_file(xml_content)
                
                if not df.empty:
                    df['serial_number'] = file_info['serial_number']
                    df['site_number'] = file_info['site_number']
                    # cell_identify is already set per row in parse_xml_file
                    if 'cell_identify' not in df.columns:
                        df['cell_identify'] = None
                    batch_data.append(df)
                
                processed_count += 1
                
                # Concat in batches to reduce memory fragmentation
                if len(batch_data) >= concat_batch_size:
                    all_files_data.append(pd.concat(batch_data, ignore_index=True))
                    batch_data.clear()
                
                # Progress reporting every 1000 files
                if processed_count % 1000 == 0:
                    print(f"FTP Progress: {processed_count}/{total_files} files ({processed_count*100//total_files}%)")
                    
            except Exception as e:
                corrupted_files.append({"filename": xml_filename, "error": str(e)})
                processed_count += 1
                continue
        
        # Concat remaining batch data from this FTP batch
        if batch_data:
            all_files_data.append(pd.concat(batch_data, ignore_index=True))
            batch_data.clear()
        
        if ftp_batch:
            ftp_batch.quit()
        
        print(f"XML batch {batch_num}/{total_xml_batches} complete")
    
    # Process CSV files in batches
    for i in range(0, len(csv_files_to_process), batch_size):
        batch = csv_files_to_process[i:i + batch_size]
        batch_num = i//batch_size + 1
        total_csv_batches = (len(csv_files_to_process)-1)//batch_size + 1
        print(f"Processing CSV batch {batch_num}/{total_csv_batches} ({len(batch)} files)")
        
        # Create new FTP connection for this batch
        ftp_batch = create_ftp_connection(ftp_host, ftp_port, ftp_username, ftp_password)
        if ftp_batch and ftp_csv_directory and ftp_csv_directory != "/":
            ftp_batch.cwd(ftp_csv_directory)
        
        for csv_filename in batch:
            try:
                file_info = parse_csv_filename(csv_filename)
                if not file_info:
                    corrupted_files.append({"filename": csv_filename, "error": "Invalid filename format"})
                    processed_count += 1
                    continue
                
                # Download and read CSV
                csv_data = io.BytesIO()
                ftp_batch.retrbinary(f'RETR {csv_filename}', csv_data.write)
                csv_data.seek(0)
                
                df = pd.read_csv(csv_data, low_memory=False)
                
                if not df.empty:
                    if '_time' not in df.columns:
                        df['_time'] = file_info['datetime']
                    if 'serial_number' not in df.columns:
                        df['serial_number'] = file_info['serial_number']
                    if 'site_number' not in df.columns:
                        df['site_number'] = file_info['site_number']
                    if 'cell_identify' not in df.columns:
                        df['cell_identify'] = file_info['cell_identify']
                    batch_data.append(df)
                
                processed_count += 1
                
                # Concat in batches to reduce memory fragmentation
                if len(batch_data) >= concat_batch_size:
                    all_files_data.append(pd.concat(batch_data, ignore_index=True))
                    batch_data.clear()
                
                # Progress reporting every 1000 files
                if processed_count % 1000 == 0:
                    print(f"FTP Progress: {processed_count}/{total_files} files ({processed_count*100//total_files}%)")
                    
            except Exception as e:
                corrupted_files.append({"filename": csv_filename, "error": str(e)})
                processed_count += 1
                continue
        
        # Concat remaining batch data from this FTP batch
        if batch_data:
            all_files_data.append(pd.concat(batch_data, ignore_index=True))
            batch_data.clear()
        
        if ftp_batch:
            ftp_batch.quit()
        
        print(f"CSV batch {batch_num}/{total_csv_batches} complete")
    
    print(f"Completed FTP processing: {len(all_files_data)} concatenated batches, {processed_count} files total")
    return all_files_data, corrupted_files


def _process_file_browser_files(
    file_type: str,
    start_date_time: Optional[datetime],
    end_date_time: Optional[datetime],
    serial_number: Optional[str]
) -> tuple[list, list]:
    """
    Process files from File Browser server.
    
    Returns:
        tuple: (all_files_data, corrupted_files)
    """
    all_files_data = []
    corrupted_files = []
    load_dotenv()
    # Get MinIO credentials from environment
    minio_endpoint = os.getenv('MINIO_ENDPOINT')
    minio_access_key = os.getenv('MINIO_ACCESS_KEY')
    minio_secret_key = os.getenv('MINIO_SECRET_KEY')
    minio_bucket = os.getenv('MINIO_BUCKET')
    minio_upload_prefix = os.getenv('MINIO_UPLOAD_PREFIX')
    minio_output_prefix = os.getenv('MINIO_OUTPUT_PREFIX')
    minio_secure = os.getenv('MINIO_SECURE', 'false').lower() == 'true'
    
    if not all([minio_endpoint, minio_access_key, minio_secret_key]):
        raise ValueError("MinIO credentials not configured. Set MINIO_ENDPOINT, MINIO_ACCESS_KEY, MINIO_SECRET_KEY")
    
    s3_client = create_file_browser_session(minio_endpoint, minio_access_key, minio_secret_key, minio_secure)
    
    try:
        # Navigate to appropriate directory based on file_type
        target_prefix = minio_upload_prefix if file_type == "xml" else minio_output_prefix
        print(f"Accessing MinIO bucket: {minio_bucket}, prefix: {target_prefix}")
        
        # List files based on file_type
        print(f"Listing {file_type.upper()} files from MinIO...")
        all_files = list_file_browser_files(s3_client, minio_bucket, target_prefix)
        
        if file_type == "xml":
            xml_files = [f for f in all_files if f.lower().endswith('.xml')]
            csv_files = []
            print(f"Found {len(xml_files)} XML files on MinIO")
        else:  # csv
            xml_files = []
            csv_files = [f for f in all_files if f.lower().endswith('.csv')]
            print(f"Found {len(csv_files)} CSV files on MinIO")
        
        # Pre-filter files by date and serial before downloading
        xml_files_to_process = _filter_xml_files(xml_files, start_date_time, end_date_time, serial_number)
        csv_files_to_process = _filter_csv_files(csv_files, start_date_time, end_date_time, serial_number)
        
        total_files = len(xml_files_to_process) + len(csv_files_to_process)
        print(f"Processing {total_files} files after filtering...")
        
        if total_files == 0:
            raise ValueError("No files match the specified filters")
        
        # Process files in batches to manage memory for large datasets
        all_files_data, corrupted_files = _process_file_browser_files_in_batches(
            xml_files_to_process, csv_files_to_process,
            s3_client, minio_bucket,
            minio_upload_prefix, minio_output_prefix, total_files
        )
        
    except Exception as e:
        raise e
    finally:
        # MinIO client doesn't need explicit close like session
        pass
    
    return all_files_data, corrupted_files


def _process_file_browser_files_in_batches(
    xml_files_to_process: list,
    csv_files_to_process: list,
    s3_client,
    bucket_name: str,
    xml_prefix: str,
    csv_prefix: str,
    total_files: int
) -> tuple[list, list]:
    """Process File Browser (MinIO) files in batches to manage memory."""
    all_files_data = []
    corrupted_files = []
    batch_size = 2500  # Process 2500 files at a time (optimized for 150K+ files)
    concat_batch_size = 200  # Concat every 200 files to reduce memory fragmentation
    processed_count = 0
    batch_data = []
    
    # Process XML files in batches
    for i in range(0, len(xml_files_to_process), batch_size):
        batch = xml_files_to_process[i:i + batch_size]
        batch_num = i//batch_size + 1
        total_xml_batches = (len(xml_files_to_process)-1)//batch_size + 1
        print(f"Processing XML batch {batch_num}/{total_xml_batches} ({len(batch)} files)")
        
        for xml_filename in batch:
            try:
                file_info = parse_xml_filename(xml_filename)
                if not file_info:
                    corrupted_files.append({"filename": xml_filename, "error": "Invalid filename format"})
                    processed_count += 1
                    continue
                
                # Download and parse
                xml_content = download_file_browser_file(s3_client, bucket_name, xml_prefix, xml_filename)
                
                # Parse XML (cell_identify is extracted per row in parse_xml_file)
                df = parse_xml_file(xml_content)
                
                if not df.empty:
                    df['serial_number'] = file_info['serial_number']
                    df['site_number'] = file_info['site_number']
                    # cell_identify is already set per row in parse_xml_file
                    if 'cell_identify' not in df.columns:
                        df['cell_identify'] = None
                    batch_data.append(df)
                
                processed_count += 1
                
                # Concat in batches to reduce memory fragmentation
                if len(batch_data) >= concat_batch_size:
                    all_files_data.append(pd.concat(batch_data, ignore_index=True))
                    batch_data.clear()
                
                # Progress reporting every 1000 files
                if processed_count % 1000 == 0:
                    print(f"MinIO Progress: {processed_count}/{total_files} files ({processed_count*100//total_files}%)")
                    
            except Exception as e:
                corrupted_files.append({"filename": xml_filename, "error": str(e)})
                processed_count += 1
                continue
        
        # Concat remaining batch data from this batch
        if batch_data:
            all_files_data.append(pd.concat(batch_data, ignore_index=True))
            batch_data.clear()
        
        print(f"XML batch {batch_num}/{total_xml_batches} complete")
    
    # Process CSV files in batches
    for i in range(0, len(csv_files_to_process), batch_size):
        batch = csv_files_to_process[i:i + batch_size]
        batch_num = i//batch_size + 1
        total_csv_batches = (len(csv_files_to_process)-1)//batch_size + 1
        print(f"Processing CSV batch {batch_num}/{total_csv_batches} ({len(batch)} files)")
        
        for csv_filename in batch:
            try:
                file_info = parse_csv_filename(csv_filename)
                if not file_info:
                    corrupted_files.append({"filename": csv_filename, "error": "Invalid filename format"})
                    processed_count += 1
                    continue
                
                # Download and read CSV
                csv_content = download_file_browser_file(s3_client, bucket_name, csv_prefix, csv_filename)
                csv_data = io.BytesIO(csv_content)
                
                df = pd.read_csv(csv_data, low_memory=False)
                
                if not df.empty:
                    if '_time' not in df.columns:
                        df['_time'] = file_info['datetime']
                    if 'serial_number' not in df.columns:
                        df['serial_number'] = file_info['serial_number']
                    if 'site_number' not in df.columns:
                        df['site_number'] = file_info['site_number']
                    if 'cell_identify' not in df.columns:
                        df['cell_identify'] = file_info['cell_identify']
                    batch_data.append(df)
                
                processed_count += 1
                
                # Concat in batches to reduce memory fragmentation
                if len(batch_data) >= concat_batch_size:
                    all_files_data.append(pd.concat(batch_data, ignore_index=True))
                    batch_data.clear()
                
                # Progress reporting every 1000 files
                if processed_count % 1000 == 0:
                    print(f"MinIO Progress: {processed_count}/{total_files} files ({processed_count*100//total_files}%)")
                    
            except Exception as e:
                corrupted_files.append({"filename": csv_filename, "error": str(e)})
                processed_count += 1
                continue
        
        # Concat remaining batch data from this batch
        if batch_data:
            all_files_data.append(pd.concat(batch_data, ignore_index=True))
            batch_data.clear()
        
        print(f"CSV batch {batch_num}/{total_csv_batches} complete")
    
    print(f"Completed MinIO processing: {len(all_files_data)} concatenated batches, {processed_count} files total")
    return all_files_data, corrupted_files


def _combine_and_filter_data(
    all_files_data: list,
    start_date_time: Optional[datetime],
    end_date_time: Optional[datetime]
) -> pd.DataFrame:
    """
    Combine all data and apply date filters.
    
    Returns:
        Combined and filtered DataFrame
    """
    if not all_files_data:
        raise ValueError("No valid data found in XML or CSV files")
    
    # Combine all data
    print(f"Combining {len(all_files_data)} dataframes...")
    df_combined = pd.concat(all_files_data, ignore_index=True)
    print(f"Combined dataframe: {len(df_combined)} rows, {len(df_combined.columns)} columns")
    print(f"Column names: {df_combined.columns.tolist()[:20]}...")  # Show first 20 columns
    
    # Ensure _time is datetime
    if '_time' in df_combined.columns:
        df_combined['_time'] = pd.to_datetime(df_combined['_time'], errors='coerce')
    
    # Apply date filters
    if start_date_time and '_time' in df_combined.columns:
        df_combined = df_combined[df_combined['_time'] >= pd.Timestamp(start_date_time)]
    if end_date_time and '_time' in df_combined.columns:
        df_combined = df_combined[df_combined['_time'] <= pd.Timestamp(end_date_time)]
    
    if df_combined.empty:
        raise ValueError("No data found after filtering")
    
    print(f"Using raw data: {len(df_combined)} rows")
    return df_combined


def _prepare_group_dataframe(
    group_df: pd.DataFrame,
    counter_list: Optional[list]
) -> pd.DataFrame:
    """Prepare group dataframe by sorting and filtering columns."""
    # Remove temporary grouping columns
    group_df = group_df.drop(columns=['time_group'], errors='ignore')
    
    # Sort by serial_number and time in ascending order
    group_df = group_df.sort_values(['serial_number', '_time']).reset_index(drop=True)
    
    # Reorder columns - put serial_number, site_number, cell_identify, _time first
    first_cols = ['serial_number', 'site_number', 'cell_identify', '_time']
    
    # Filter columns based on counter_list
    if counter_list is not None and len(counter_list) > 0:
        # Only include specified counters plus metadata columns
        selected_counters = [col for col in counter_list if col in group_df.columns]
        other_cols = sorted(selected_counters)  # Sort in ascending order
    else:
        # Include only COUNTER_AGGREGATION counters when counter_list is None
        other_cols = sorted([col for col in group_df.columns if col in COUNTER_AGGREGATION.keys()])  # Sort in ascending order
    
    group_df = group_df[first_cols + other_cols]
    return group_df


def _save_group_to_file(
    group_df: pd.DataFrame,
    filename: str,
    download_mode: bool,
    zip_file: zipfile.ZipFile,
    save_dir: Optional[Path]
) -> int:
    """
    Save a group dataframe to file (ZIP or directory).
    
    Returns:
        Number of rows saved
    """
    if download_mode:
        # Write CSV directly to ZIP file in memory
        csv_buffer = io.StringIO()
        group_df.to_csv(csv_buffer, index=False)
        zip_file.writestr(filename, csv_buffer.getvalue())
    else:
        # Save to directory
        file_path = save_dir / filename
        group_df.to_csv(file_path, index=False)
        print(f"Saved: {filename} ({len(group_df)} rows)")
    
    return len(group_df)


def _generate_output_files(
    df_combined: pd.DataFrame,
    interval: Optional[str],
    merged: bool,
    counter_list: Optional[list],
    download_mode: bool,
    save_dir: Optional[Path]
) -> tuple[list, Optional[tempfile._TemporaryFileWrapper], Optional[zipfile.ZipFile]]:
    """
    Generate output CSV files from combined data.
    
    Returns:
        tuple: (saved_files, temp_zip, zip_file)
    """
    saved_files = []
    
    # Create time-based grouping
    if interval is None:
        df_combined['time_group'] = (pd.to_datetime(df_combined['_time']).dt.strftime('%Y%m%d_%H%M%S'))
        # Replace None/NaN with 'Unknown' to prevent groupby from dropping rows
        df_combined['site_number'] = df_combined['site_number'].fillna('Unknown')
        df_combined['cell_identify'] = df_combined['cell_identify'].fillna('Unknown')
        grouped = df_combined.groupby(['serial_number', 'site_number', 'cell_identify', 'time_group'], dropna=False)
    else:
        # Create time-based grouping column for separate files per time period
        if interval == "hourly":
            df_combined['time_group'] = pd.to_datetime(df_combined['_time']).dt.strftime('%Y%m%d_%H')
        else:  # daily
            df_combined['time_group'] = pd.to_datetime(df_combined['_time']).dt.strftime('%Y%m%d')
        
        # Replace None/NaN with 'Unknown' to prevent groupby from dropping rows
        df_combined['site_number'] = df_combined['site_number'].fillna('Unknown')
        df_combined['cell_identify'] = df_combined['cell_identify'].fillna('Unknown')
        
        # Group by all dimensions including time - one file per time period
        if merged:
            # Merged mode: group only by time period (without list to avoid tuple keys)
            grouped = df_combined.groupby('time_group')
        else:
            # Normal mode: group by serial, site, cell, and time
            grouped = df_combined.groupby(['serial_number', 'site_number', 'cell_identify', 'time_group'], dropna=False)
    
    # Create temporary ZIP file if in download mode
    temp_zip = None
    zip_file = None
    
    if download_mode:
        # Create a temporary file for the ZIP
        temp_zip = tempfile.NamedTemporaryFile(mode='w+b', suffix='.zip', delete=False)
        zip_file = zipfile.ZipFile(temp_zip, 'w', zipfile.ZIP_DEFLATED)
        if interval is None and merged:
            print(f"Creating ZIP file with 1 merged CSV file...")
        elif interval is None and not merged:
            print(f"Creating ZIP file with {len(grouped)} individual CSV files...")
        else:
            print(f"Creating ZIP file with {len(grouped)} CSV files...")
    
    file_count = 0
    
    # Special handling when interval is None and merged
    if interval is None and merged:
        df_final = []
        for group_key, group_df in grouped:
            group_df = _prepare_group_dataframe(group_df, counter_list)
            df_final.append(group_df)
        
        df_final = pd.concat(df_final, ignore_index=True).drop_duplicates()
        filename = "all_data_merged.csv"
        
        rows = _save_group_to_file(df_final, filename, download_mode, zip_file, save_dir)
        
        file_info = {"filename": filename, "rows": rows, "type": "merged"}
        if not download_mode:
            file_info["path"] = str(save_dir / filename)
        saved_files.append(file_info)
    
    else:
        # Process each group
        for group_key, group_df in grouped:
            try:
                if merged:
                    # Merged mode: group_key is just time_str
                    time_str = group_key
                    filename_base = time_str
                    file_info = {
                        "filename": f"{filename_base}.csv",
                        "time_period": str(time_str)
                    }
                else:
                    # Normal mode: group_key is (serial, site, cell, time_str)
                    serial, site, cell, time_str = group_key
                    filename_base = f"{serial}_{site}_{cell}_{time_str}"
                    file_info = {
                        "filename": f"{filename_base}.csv",
                        "serial_number": str(serial),
                        "site_number": str(site),
                        "cell_identify": str(cell)
                    }
                
                group_df = _prepare_group_dataframe(group_df, counter_list)
                filename = f"{filename_base}.csv"
                
                rows = _save_group_to_file(group_df, filename, download_mode, zip_file, save_dir)
                file_info["rows"] = int(rows)
                
                if not download_mode:
                    file_info["path"] = str(save_dir / filename)
                
                saved_files.append(file_info)
                
                file_count += 1
                if download_mode and file_count % 1000 == 0:
                    print(f"Added {file_count} files to ZIP...")
                
            except Exception as e:
                if download_mode:
                    print(f"Error adding file to ZIP: {str(e)}")
                else:
                    print(f"Error saving file for {group_key}: {str(e)}")
                continue
        
        if not merged:
            print(f"Completed saving {len(saved_files)} individual files")
    
    return saved_files, temp_zip, zip_file


# ==================== End Helper Methods ====================


class CounterReportRequest(BaseModel):
    """Request model for generating counter reports"""
    counter_list: list[str]|None = None
    interval: str|None = None
    folder_path: str|None = None
    save_to_directory: str|None = None
    start_date_time: datetime|None = None
    end_date_time: datetime|None = None
    serial_number: str|None = None
    merged: bool|None = False
    read_file_type: str|None = "csv"  # "xml" or "csv" - determines which FTP directory to use
    source_type: str|None = "file_browser"  # "ftp", "file_browser" - determines data source


COUNTER_AGGREGATION = {
    "RRC.SuccConnEstab": "sum",
    "RRC.AttConnEstab": "sum",
    "CONTEXT.AttRel.Abnormal": "sum",
    "CONTEXT.AttRel.Normal": "sum",
    "ERAB.NbrSuccEstab": "sum",
    "ERAB.EstabAddSuccNbr.1": "sum",
    "ERAB.EstabAddSuccNbr.2": "sum",
    "ERAB.EstabAddSuccNbr.3": "sum",
    "ERAB.EstabAddSuccNbr.4": "sum",
    "ERAB.EstabAddSuccNbr.5": "sum",
    "ERAB.EstabAddSuccNbr.6": "sum",
    "ERAB.EstabAddSuccNbr.7": "sum",
    "ERAB.EstabAddSuccNbr.8": "sum",
    "ERAB.EstabAddSuccNbr.9": "sum",
    "ERAB.NbrAttEstab": "sum",
    "ERAB.EstabAddAttNbr.1": "sum",
    "ERAB.EstabAddAttNbr.2": "sum",
    "ERAB.EstabAddAttNbr.3": "sum",
    "ERAB.EstabAddAttNbr.4": "sum",
    "ERAB.EstabAddAttNbr.5": "sum",
    "ERAB.EstabAddAttNbr.6": "sum",
    "ERAB.EstabAddAttNbr.7": "sum",
    "ERAB.EstabAddAttNbr.8": "sum",
    "ERAB.EstabAddAttNbr.9": "sum",
    "ERAB.NbrReqRel.Abnormal.1": "sum",
    "ERAB.NbrReqRel.Abnormal.2": "sum",
    "ERAB.NbrReqRel.Abnormal.3": "sum",
    "ERAB.NbrReqRel.Abnormal.4": "sum",
    "ERAB.NbrReqRel.Abnormal.5": "sum",
    "ERAB.NbrReqRel.Abnormal.6": "sum",
    "ERAB.NbrReqRel.Abnormal.7": "sum",
    "ERAB.NbrReqRel.Abnormal.8": "sum",
    "ERAB.NbrReqRel.Abnormal.9": "sum",
    "ERAB.NbrReqRel.Normal.1": "sum",
    "ERAB.NbrReqRel.Normal.2": "sum",
    "ERAB.NbrReqRel.Normal.3": "sum",
    "ERAB.NbrReqRel.Normal.4": "sum",
    "ERAB.NbrReqRel.Normal.5": "sum",
    "ERAB.NbrReqRel.Normal.6": "sum",
    "ERAB.NbrReqRel.Normal.7": "sum",
    "ERAB.NbrReqRel.Normal.8": "sum",
    "ERAB.NbrReqRel.Normal.9": "sum",
    "ERAB.EstabInitSuccNbr.QCI1": "sum",
    "ERAB.EstabInitAttNbr.1": "sum",
    "ERAB.EstabAddAttNbr.1": "sum",
    "ERAB.NbrReqRelEnb.1": "sum",
    "ERAB.NbrReqRelEnb.Normal.QCI1": "sum",
    "ERAB.NbrSuccEstab.1": "sum",
    "ERAB.NbrLeft.1": "sum",
    "S1SIG.ConnEstabSucc": "sum",
    "S1SIG.ConnEstabAtt": "sum",
    "CONTEXT.SuccInitalSetup": "sum",
    "CONTEXT.AttInitalSetup": "sum",
    "CELL.Availability": "weighted_avg",
    "PDCP.UpOctDl": "sum",
    "PDCP.UpOctUl": "sum",
    "RRC.ConnMax": "max",
    "RRC.ConnMean": "mean",
    "PDCP.NbrPktLossDl": "sum",
    "PDCP.NbrPktDl": "sum",
    "PDCP.NbrPktLossUl": "sum",
    "PDCP.NbrPktUl": "sum",
    "RRU.DtchPrbAssnUl": "sum",
    "RRU.PuschPrbTot": "sum",
    "RRU.DtchPrbAssnDl": "sum",
    "RRU.PdschPrbTot": "sum",
    "HO.SuccOutInterEnbX2": "sum",
    "HO.AttOutInterEnbX2": "sum",
    "HO.SuccOutInterEnbS1": "sum",
    "HO.AttOutInterEnbS1": "sum",
    "HO.IntraFreqOutSucc": "sum",
    "HO.IntraFreqOutAtt": "sum",
    "HO.InterFreqOutSucc": "sum",
    "HO.InterFreqOutAtt": "sum",
    "RRU.RSSIMin.Path_1": "min",
    "RRU.RSSIMin.Path_2": "min",
    "RRU.RSSIMax.Path_1": "max",
    "RRU.RSSIMax.Path_2": "max",
    "RRU.RSSI.Path_1": "sum",
    "RRU.RSSI.Path_2": "sum",
    "ERAB.SessionTime.Volte": "sum"
}


def connect_to_ftp(host: str, username: str, password: str, port: int = 21) -> FTP:
    """Connect to FTP server"""
    try:
        ftp = FTP()
        ftp.connect(host, port)
        ftp.login(username, password)
        return ftp
    except Exception as e:
        raise Exception(f"Failed to connect to FTP server: {str(e)}")


def create_file_browser_session(endpoint: str, access_key: str, secret_key: str, secure: bool = False):
    """Create boto3 S3 client for MinIO with connection pooling"""
    try:
        # Configure S3 client with connection pooling
        config = Config(
            signature_version='s3v4',
            retries={
                'max_attempts': 3,
                'mode': 'adaptive'
            },
            max_pool_connections=50  # Connection pool size
        )
        
        endpoint_url = f"{'https' if secure else 'http'}://{endpoint}"
        
        s3_client = boto3.client(
            's3',
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            config=config
        )
        
        print(f"S3 client created successfully: {endpoint_url}")
        return s3_client
        
    except Exception as e:
        print(f"Failed to create S3 client: {e}")
        raise


def list_file_browser_files(s3_client, bucket_name: str, prefix: str = "") -> list:
    """List files from MinIO bucket directory using boto3"""
    try:
        # Ensure prefix ends with / if not empty
        if prefix and not prefix.endswith('/'):
            prefix = prefix + '/'
        
        print(f"Listing files from MinIO bucket: '{bucket_name}', prefix: '{prefix}'")
        
        # Validate bucket name
        if not bucket_name or bucket_name.strip() == '':
            raise ValueError("Bucket name cannot be empty")
        
        # List objects from MinIO bucket using boto3
        files = []
        paginator = s3_client.get_paginator('list_objects_v2')
        
        # Remove Delimiter to list all files recursively under the prefix
        for page in paginator.paginate(Bucket=bucket_name, Prefix=prefix):
            # Get objects (files) from current directory level
            for obj in page.get('Contents', []):
                object_key = obj['Key']
                # Only include files, not directories (directories end with /)
                if not object_key.endswith('/'):
                    # Extract just the filename from the full path
                    filename = object_key.split('/')[-1]
                    if filename:  # Make sure filename is not empty
                        files.append(filename)
        
        print(f"Found {len(files)} files in MinIO")
        return files
        
    except ClientError as e:
        raise Exception(f"MinIO S3 error listing files: {e.response['Error']['Code']} - {e.response['Error']['Message']}")
    except Exception as e:
        raise Exception(f"Failed to list files from MinIO: {str(e)}")


def download_file_browser_file(s3_client, bucket_name: str, prefix: str, filename: str) -> bytes:
    """Download file content from MinIO bucket using boto3"""
    try:
        # Validate inputs
        if not bucket_name or bucket_name.strip() == '':
            raise ValueError("Bucket name cannot be empty")
        if not filename or filename.strip() == '':
            raise ValueError("Filename cannot be empty")
        
        # Construct object key from prefix and filename
        if prefix and not prefix.endswith('/'):
            prefix = prefix + '/'
        object_name = prefix + filename if prefix else filename
        
        print(f"Downloading from bucket '{bucket_name}': {object_name}")
        
        # Download object from MinIO using boto3
        response = s3_client.get_object(Bucket=bucket_name, Key=object_name)
        content = response['Body'].read()
        response['Body'].close()
        
        return content
        
    except ClientError as e:
        raise Exception(f"MinIO S3 error downloading file {filename}: {e.response['Error']['Code']} - {e.response['Error']['Message']}")
    except Exception as e:
        raise Exception(f"Failed to download file {filename} from MinIO: {str(e)}")


def parse_xml_filename(filename: str) -> Optional[dict]:
    """
    Parse XML filename: A20251227.0000--600-0005--600_2C7AF4.00103000345.xml
    Returns: {
        'datetime': datetime object,
        'site_number': '2C7AF4',
        'serial_number': '00103000345'
    }
    """
    try:

        # Remove .xml and 'A' prefix
        name = filename.replace('.xml', '').replace('A', '', 1)
        parts = name.split('_')

        if len(parts) < 2:
            return None

        # Parse date/time: 20251227.0000
        date_time_match = re.match(r'(\d{8})\.(\d{4})', parts[0])
        if not date_time_match:
            return None

        date_str = date_time_match.group(1)
        time_str = date_time_match.group(2)
        file_datetime = datetime.strptime(f"{date_str}{time_str}", "%Y%m%d%H%M")

        # Extract serial: 2C7AF4.00103000345
        serial_part = parts[-1]
        if '.' in serial_part:
            _site_number, serial_number = serial_part.split('.', 1)
        else:
            return None

        # Load site mapping and get site_number from serial_number
        mapping_path = Path(__file__).parent.parent / 'serial_site_mapping.json'
        with open(mapping_path, 'r', encoding='utf-8') as f:
            serial_site_mapping = json.load(f)
        site_number = serial_site_mapping.get(serial_number, None)

        return {
            'datetime': file_datetime,
            'site_number': site_number,
            'serial_number': serial_number,
            'filename': filename
        }
    except Exception as e:
        print(f"Error parsing XML filename {filename}: {str(e)}")
        return None


def parse_csv_filename(filename: str) -> Optional[dict]:
    """
    Parse CSV filename: serialNumber_siteNumber_cellIdentifyNumber_date_time.csv
    Example: 00103000345_2C7AF4_123_20251227_0000.csv
    or: M_00103000345_2C7AF4_123_20251227_0000.csv (M_ prefix will be removed)
    Returns: {
        'datetime': datetime object,
        'site_number': '2C7AF4',
        'serial_number': '00103000345',
        'cell_identify': '123'
    }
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
          # Load site mapping and get site_number from serial_number
        mapping_path = Path(__file__).parent.parent / 'serial_site_mapping.json'
        with open(mapping_path, 'r', encoding='utf-8') as f:
            serial_site_mapping = json.load(f)
        site_number = serial_site_mapping.get(serial_number, None)

     
        site_number = site_number
        cell_identify = parts[2]
        date_str = parts[3]  # YYYYMMDD
        time_str = parts[4]  # HHMM
        
        file_datetime = datetime.strptime(f"{date_str}{time_str}", "%Y%m%d%H%M")
        
        return {
            'datetime': file_datetime,
            'site_number': site_number,
            'serial_number': serial_number,
            'cell_identify': cell_identify,
            'filename': filename
        }
    except Exception as e:
        print(f"Error parsing CSV filename {filename}: {str(e)}")
        return None


def extract_cell_identify_from_measObjLdn(measObjLdn: str) -> Optional[str]:
    """
    Extract cell identify number from measObjLdn
    Examples: 
    - "CellIdentity=26510885,SctpAssoc=1" -> "26510885"
    - "PLMN-PLMN/MRBTS-1/LNBTS-1/LNCEL-123" -> "123"
    """
    try:
        if not measObjLdn:
            return None
        
        # Try CellIdentity=xxx pattern first
        match = re.search(r'CellIdentity=(\d+)', measObjLdn)
        if match:
            return match.group(1)
        
        # Fallback to LNCEL-xxx pattern
        match = re.search(r'LNCEL-(\d+)', measObjLdn)
        if match:
            return match.group(1)
        
        return None
    except:
        return None


def parse_xml_file(xml_content: bytes) -> pd.DataFrame:
    """
    Parse 3GPP XML performance counter file and convert to DataFrame.
    
    Args:
        xml_content: Raw XML content in bytes
        
    Returns:
        DataFrame with columns as counter names and one row per measValue
    """
    try:
        # Parse XML
        root = ET.fromstring(xml_content)

        # Define namespace
        ns = {'ns': 'http://www.3gpp.org/ftp/specs/archive/32_series/32.435#measCollec'}

        # Get beginTime from <measCollec>
        meas_collec = root.find('.//ns:measCollec', ns)
        begin_time = meas_collec.get('beginTime') if meas_collec is not None else None
        dt = datetime.fromisoformat(begin_time) if begin_time else None
        if dt is not None:
            time = dt.replace(tzinfo=None).isoformat()
        else:
            time = None

        # Find all measInfo sections
        all_data = []

        for measInfo in root.findall('.//ns:measInfo', ns):
            # Use begin_time for all rows
            row_time = time

            # Extract measType elements (column names)
            measTypes = {}
            for measType in measInfo.findall('.//ns:measType', ns):
                position = measType.get('p')
                name = measType.text
                if position and name:
                    measTypes[position] = name.strip()

            # Extract measValue elements (data rows)
            for measValue in measInfo.findall('.//ns:measValue', ns):
                row_data = {'_time': row_time}

                # Extract measObjLdn if available (it's an attribute, not a child element)
                measObjLdn = measValue.get('measObjLdn')
                if measObjLdn:
                    row_data['measObjLdn'] = measObjLdn.strip()

                # Extract all r elements (counter values)
                for r in measValue.findall('.//ns:r', ns):
                    position = r.get('p')
                    value = r.text

                    if position in measTypes:
                        counter_name = measTypes[position]
                        # Convert value to numeric if possible
                        if value and value != 'NIL':
                            try:
                                value_stripped = value.strip()
                                row_data[counter_name] = float(value_stripped) if '.' in value_stripped else int(value_stripped)
                            except ValueError:
                                row_data[counter_name] = value.strip()
                        else:
                            row_data[counter_name] = 0

                all_data.append(row_data)

        # Create DataFrame
        if all_data:
            df = pd.DataFrame(all_data)

            # Convert _time to datetime
            if '_time' in df.columns:
                df['_time'] = pd.to_datetime(df['_time'], errors='coerce')
            
            # Extract cell_identify from measObjLdn for each row before dropping
            if 'measObjLdn' in df.columns:
                df['cell_identify'] = df['measObjLdn'].apply(extract_cell_identify_from_measObjLdn)
                # Now drop measObjLdn column (not needed in output)
                df = df.drop(columns=['measObjLdn'])

            return df
        else:
            return pd.DataFrame()

    except Exception as e:
        raise ValueError(f"Error parsing XML file: {str(e)}")


def process_xml_file_wrapper(xml_file_path: str, serial_number_filter: Optional[str] = None) -> tuple:
    """Wrapper function for parallel processing of XML files"""
    try:
        file_info = parse_xml_filename(Path(xml_file_path).name)
        if not file_info:
            return (None, None)
        
        # Apply serial number filter
        if serial_number_filter and file_info['serial_number'] != serial_number_filter:
            return (None, None)
        
        with open(xml_file_path, 'rb') as f:
            xml_content = f.read()
            
            # Parse the XML file (cell_identify is now extracted inside parse_xml_file)
            df = parse_xml_file(xml_content)
            
            if not df.empty:
                # Add metadata
                df['serial_number'] = file_info['serial_number']
                df['site_number'] = file_info['site_number']
                
                # cell_identify is already extracted per row in parse_xml_file
                # If it doesn't exist, set to None
                if 'cell_identify' not in df.columns:
                    df['cell_identify'] = None
                
                return (df, None)
            else:
                return (None, None)
    except Exception as e:
        import traceback
        error_msg = f"{Path(xml_file_path).name}: {str(e)}\n{traceback.format_exc()}"
        return (None, error_msg)


def process_csv_file_wrapper(csv_file_path: str, serial_number_filter: Optional[str] = None) -> tuple:
    """Wrapper function for parallel processing of CSV files"""
    try:
        import json
        file_info = parse_csv_filename(Path(csv_file_path).name)
        if not file_info:
            return (None, None)

        # Apply serial number filter
        if serial_number_filter and file_info['serial_number'] != serial_number_filter:
            return (None, None)

        # Load site mapping
        mapping_path = Path(__file__).parent.parent / 'serial_site_mapping.json'
        with open(mapping_path, 'r', encoding='utf-8') as f:
            serial_site_mapping = json.load(f)

        serial_number = file_info['serial_number']
        site_name = serial_site_mapping.get(serial_number, None)

        df = pd.read_csv(csv_file_path)

        if not df.empty:
            # Do NOT add serial_number, site_number, cell_identify as columns
            # Instead, return them as metadata
            metadata = {
                'serial_number': serial_number,
                'site_number': file_info['site_number'],
                'cell_identify': file_info['cell_identify'],
                'datetime': file_info['datetime'],
                'site_name': site_name,
                'filename': file_info['filename']
            }
            return (df, metadata)
        else:
            return (None, None)
    except Exception as e:
        return (None, f"{Path(csv_file_path).name}: {str(e)}")


@router.post("/generateCounterReport")
async def generate_counter_report(
    request: Request,
    data: CounterReportRequest
):
    """
    Generate counter report CSV files grouped by serial_number, site_number, and cell_identify.
    
    - Reads XML or CSV files from local folder or FTP server
    - Uses raw data without aggregation
    - Groups files by time interval (hourly or daily) for organization
    - Generates separate CSV files for each unique combination
    - Files saved as: serialNumber_siteNumber_cellIdentifyNumber_date_time.csv (hourly)
                     or serialNumber_siteNumber_cellIdentifyNumber_date.csv (daily)
    - counter_list: List of counter names to include (e.g., ["RC.SuccConnEstab", "RRC.AttConnEstab"])
    """
    try:
        # Step 1: Validate request parameters
        validation_result = _validate_request_parameters(data)
        if not validation_result["valid"]:
            return validation_result["error"]
        
        # Step 2: Extract parameters
        counter_list = data.counter_list
        interval = data.interval
        folder_path = data.folder_path
        save_to_directory = data.save_to_directory
        start_date_time = data.start_date_time
        end_date_time = data.end_date_time
        serial_number = data.serial_number
        merged = data.merged
        file_type = data.read_file_type or "csv"
        source_type = data.source_type or "file_browser" # "ftp", "file_browser"
        
        # Determine if we're in download mode (ZIP) or save mode (directory)
        download_mode = save_to_directory is None
        
        # Create save directory only if not in download mode
        if not download_mode:
            save_dir = Path(save_to_directory)
            save_dir.mkdir(parents=True, exist_ok=True)
        else:
            save_dir = None
        
        # Step 3: Process files (from local folder, FTP, or File Browser)
        if folder_path:
            # Local folder processing
            all_files_data, corrupted_files = _process_local_files(
                folder_path, file_type, start_date_time, end_date_time, serial_number
            )
        elif source_type == "file_browser":
            # File Browser processing
            all_files_data, corrupted_files = _process_file_browser_files(
                file_type, start_date_time, end_date_time, serial_number
            )
        else:
            # FTP processing (default)
            all_files_data, corrupted_files = _process_ftp_files(
                file_type, start_date_time, end_date_time, serial_number
            )
        
        # If corrupted files found, return warning
        if len(corrupted_files) > 0:
            return {
                "status": "warning",
                "message": f"Found {len(corrupted_files)} corrupted files. Processing stopped.",
                "corrupted_files_count": len(corrupted_files),
                "corrupted_files": corrupted_files
            }
        
        # Step 4: Combine and filter data
        df_combined = _combine_and_filter_data(all_files_data, start_date_time, end_date_time)
        
        # Step 5: Generate output files
        saved_files, temp_zip, zip_file = _generate_output_files(
            df_combined, interval, merged, counter_list, download_mode, save_dir
        )
        
        if not saved_files:
            if zip_file:
                zip_file.close()
            if temp_zip:
                temp_zip.close()
                os.unlink(temp_zip.name)
            return {"status": "error", "message": "No files were generated"}
        
        # Step 6: Return response (ZIP file or JSON)
        if download_mode:
            zip_file.close()
            temp_zip.close()
            
            print(f"ZIP file created successfully with {len(saved_files)} CSV files")
            
            # Generate ZIP filename based on parameters
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            zip_filename = f"counter_report_{interval}_{timestamp}.zip"
            
            # Create a generator to read and stream the file, then delete it
            def iterfile():
                try:
                    with open(temp_zip.name, mode="rb") as file_like:
                        yield from file_like
                finally:
                    # Clean up the temporary file after streaming
                    try:
                        os.unlink(temp_zip.name)
                    except Exception as e:
                        print(f"Error deleting temp file: {str(e)}")
            
            return StreamingResponse(
                iterfile(),
                media_type="application/zip",
                headers={
                    "Content-Disposition": f"attachment; filename={zip_filename}"
                }
            )
        else:
            # Return JSON response for directory save mode
            return {
                "status": "success",
                "message": f"Generated {len(saved_files)} CSV files",
                "interval": interval if interval else "none",
                "save_directory": str(save_dir),
                "files": saved_files,
                "total_rows_processed": len(df_combined)
            }
    
    except ValueError as ve:
        # Handle validation errors
        return {"status": "error", "message": str(ve)}
    except Exception as e:
        # Handle unexpected errors
        return {"status": "error", "message": str(e)}
