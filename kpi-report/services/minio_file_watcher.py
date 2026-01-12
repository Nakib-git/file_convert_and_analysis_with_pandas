"""
MinIO/S3 XML File Watcher Service

This service monitors a MinIO/S3 bucket for new XML files, processes them to extract
counter data organized by cellIdentity, and generates CSV files grouped by 
serial number, site, datetime, and cellIdentity.

Features:
- Multi-threaded processing for handling millions of XML files
- S3/MinIO API with automatic reconnection
- Retry logic with exponential backoff
- processed_files.json tracking to avoid duplicate processing
- Same business logic as FTP and local mode
- Connection pooling for high performance

Filename format: A20251227.0000--600-0005--600_2C7AF4.00103000345
- Serial number: 00103000345
- Site name: 600_2C7AF4
- DateTime extracted from XML: beginTime and endTime attributes
"""

import io
import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
import pandas as pd
import logging
from threading import Thread, Event, Lock
from concurrent.futures import ThreadPoolExecutor, as_completed
import traceback
from functools import wraps
import hashlib
import threading
import os

# Import boto3 for MinIO/S3 operations
import boto3
from botocore.client import Config
from botocore.exceptions import ClientError, BotoCoreError

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Configuration constants - Read from environment variables
DEFAULT_MAX_RETRIES = 3   # More retries for better reliability
DEFAULT_RETRY_DELAY = 0.5   # Minimal delay for instant recovery
DEFAULT_MAX_WORKERS = int(os.getenv('MINIO_MAX_WORKERS', '50'))  # Read from .env
DEFAULT_BATCH_SIZE = int(os.getenv('MINIO_BATCH_SIZE', '2000'))  # Read from .env
DEFAULT_SKIP_DUPLICATE_CHECK = os.getenv('MINIO_SKIP_DUPLICATE_CHECK', 'false').lower() == 'true'  # Read from .env
DEFAULT_SKIP_CONTENT_HASH = os.getenv('MINIO_SKIP_CONTENT_HASH', 'true').lower() == 'true'  # Read from .env

# Global failure tracking for circuit breaker
_s3_failure_count = 0
_s3_failure_lock = threading.Lock()
_last_s3_failure_time = None
S3_FAILURE_THRESHOLD = 10  # Circuit breaker threshold
S3_FAILURE_RESET_TIME = 300  # Reset failure count after 5 minutes

def record_s3_failure():
    """Record an S3 failure for circuit breaker logic"""
    global _s3_failure_count, _last_s3_failure_time
    with _s3_failure_lock:
        _s3_failure_count += 1
        _last_s3_failure_time = time.time()
        logger.warning(f"S3 failure recorded. Total failures: {_s3_failure_count}")


def should_skip_s3_operations() -> bool:
    """Check if S3 operations should be skipped due to too many failures"""
    global _s3_failure_count, _last_s3_failure_time
    
    with _s3_failure_lock:
        # Reset counter if enough time has passed
        if _last_s3_failure_time and (time.time() - _last_s3_failure_time) > S3_FAILURE_RESET_TIME:
            logger.info(f"Resetting S3 failure count after {S3_FAILURE_RESET_TIME}s timeout")
            _s3_failure_count = 0
            _last_s3_failure_time = None
        
        if _s3_failure_count >= S3_FAILURE_THRESHOLD:
            logger.error(f"S3 circuit breaker OPEN: {_s3_failure_count} failures. Skipping S3 operations.")
            return True
    
    return False


def record_s3_success():
    """Record an S3 success to help reset failure tracking"""
    global _s3_failure_count
    with _s3_failure_lock:
        if _s3_failure_count > 0:
            _s3_failure_count = max(0, _s3_failure_count - 1)
            logger.debug(f"S3 success recorded. Remaining failures: {_s3_failure_count}")


# Global locks for duplicate prevention
_csv_creation_locks = {}  # Dict to store locks per CSV filename
_csv_locks_lock = threading.Lock()  # Lock for the locks dict
_processed_xml_lock = threading.Lock()  # Lock for processed files tracking


def get_csv_creation_lock(csv_filename: str) -> threading.Lock:
    """Get or create a lock for a specific CSV filename to prevent duplicate creation"""
    with _csv_locks_lock:
        if csv_filename not in _csv_creation_locks:
            _csv_creation_locks[csv_filename] = threading.Lock()
        return _csv_creation_locks[csv_filename]


def cleanup_csv_creation_lock(csv_filename: str):
    """Clean up CSV creation lock after processing is complete"""
    with _csv_locks_lock:
        if csv_filename in _csv_creation_locks:
            del _csv_creation_locks[csv_filename]


def generate_content_hash(content: str) -> str:
    """Generate hash for content to detect duplicates and verify integrity"""
    # Normalize content for consistent hashing (handle line endings, whitespace)
    normalized_content = content.strip().replace('\r\n', '\n').replace('\r', '\n')
    return hashlib.md5(normalized_content.encode('utf-8')).hexdigest()[:12]


def retry_on_failure(max_retries=DEFAULT_MAX_RETRIES, delay=DEFAULT_RETRY_DELAY, exceptions=(Exception,), backoff_multiplier=2.0):
    """Decorator to retry functions on failure with exponential backoff"""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None
            current_delay = delay
            
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    
                    # Check if this is a network/connection error that should trigger longer delays
                    is_network_error = any(error_code in str(e).lower() for error_code in ['connection', 'timeout', 'network', 'refused'])
                    
                    if attempt < max_retries - 1:
                        if is_network_error:
                            logger.warning(f"Network error on attempt {attempt + 1}/{max_retries} for {func.__name__}: {str(e)}. Retrying in {current_delay:.1f}s...")
                        else:
                            logger.warning(f"Attempt {attempt + 1}/{max_retries} failed for {func.__name__}: {str(e)}. Retrying in {current_delay:.1f}s...")
                        
                        time.sleep(current_delay)
                        current_delay *= backoff_multiplier  # Exponential backoff
                    else:
                        logger.error(f"All {max_retries} attempts failed for {func.__name__}: {str(e)}")
                        
            raise last_exception
        return wrapper
    return decorator


# Counter filter - Only these counters will be included in CSV output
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


class MinIOFileWatcher:
    """
    Watches MinIO/S3 bucket for new XML files and processes them into CSV files
    """
    
    def __init__(
        self,
        minio_endpoint: str,
        minio_access_key: str,
        minio_secret_key: str,
        minio_bucket: str,
        minio_upload_prefix: str,
        minio_output_prefix: str,
        minio_secure: bool = False,
        local_tracking_file: str = "processed_files.json",
        polling_interval: int = 60,
        max_workers: int = DEFAULT_MAX_WORKERS,
        batch_size: int = DEFAULT_BATCH_SIZE,
        serial_site_mapping_file: str = "serial_site_mapping.json",
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_delay: int = DEFAULT_RETRY_DELAY,
        start_time: Optional[str] = None,
        skip_duplicate_check: bool = DEFAULT_SKIP_DUPLICATE_CHECK,
        skip_content_hash: bool = DEFAULT_SKIP_CONTENT_HASH
    ):
        """
        Initialize the MinIO file watcher
        
        Args:
            minio_endpoint: MinIO server endpoint (e.g., "192.168.68.61:9000")
            minio_access_key: MinIO access key
            minio_secret_key: MinIO secret key
            minio_bucket: Bucket name (e.g., "nybsys")
            minio_upload_prefix: Prefix for XML files (e.g., "test_xml")
            minio_output_prefix: Prefix for CSV files (e.g., "csv_output")
            minio_secure: Use HTTPS (default: False)
            local_tracking_file: Local file to track processed files
            polling_interval: Seconds between checks (default 60)
            max_workers: Number of concurrent workers (default 50)
            batch_size: Save progress every N files (default 2000)
            serial_site_mapping_file: JSON file to store serial_number -> site_name mappings
            max_retries: Maximum retry attempts for operations (default 3)
            retry_delay: Delay between retries in seconds (default 0.5)
            start_time: Optional scheduled start time in HH:MM format
            skip_duplicate_check: Skip file existence checks for speed (default False)
            skip_content_hash: Skip content hashing for speed (default True)
        """
        # Validate configuration
        if max_workers < 1 or max_workers > 100:
            raise ValueError("max_workers must be between 1 and 100")
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        
        self.minio_endpoint = minio_endpoint
        self.minio_access_key = minio_access_key
        self.minio_secret_key = minio_secret_key
        self.minio_bucket = minio_bucket
        self.minio_upload_prefix = minio_upload_prefix.strip('/')
        self.minio_output_prefix = minio_output_prefix.strip('/')
        self.minio_secure = minio_secure
        self.local_tracking_file = local_tracking_file
        self.polling_interval = polling_interval
        self.max_workers = max_workers
        self.batch_size = batch_size
        self.serial_site_mapping_file = serial_site_mapping_file
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.start_time = self._parse_start_time(start_time)
        self.skip_duplicate_check = skip_duplicate_check
        self.skip_content_hash = skip_content_hash
        
        # Create MinIO/S3 client with connection pooling
        self.s3_client = self._create_s3_client()
        
        # Performance metrics
        self._total_processed = 0
        self._start_time = None
        self._last_progress_log = time.time()
        
        # Load processed files from tracking file
        self.processed_files: Set[str] = self._load_processed_files()
        
        # Track failed files to avoid infinite retry loops (filename -> failure_count)
        self.failed_files_tracking_file = 'failed_files.json'
        self.failed_files: Dict[str, int] = self._load_failed_files()
        self.max_file_retries = 5  # Max retries per file before giving up
        
        # Load and manage serial-to-site name mapping
        self.serial_site_mapping: Dict[str, str] = self._load_serial_site_mapping()
        
        # Thread-safe lock for updating processed files and mapping
        self._lock = Lock()
        
        # Batch tracking
        self._pending_processed: Set[str] = set()
        self._processed_count = 0
        self._last_save_time = time.time()
        self._auto_save_interval = 30  # Auto-save every 30 seconds
        
        # Stop event for graceful shutdown
        self._stop_event = Event()
        self._thread: Optional[Thread] = None
        
        logger.info(f"Initialized MinIO File Watcher - HIGH PERFORMANCE MODE")
        logger.info(f"MinIO Endpoint: {self.minio_endpoint}")
        logger.info(f"Bucket: {self.minio_bucket}")
        logger.info(f"Upload prefix: {self.minio_upload_prefix}")
        logger.info(f"Output prefix: {self.minio_output_prefix}")
        logger.info(f"Max workers: {self.max_workers}, Batch size: {self.batch_size}")
        logger.info(f"Performance: Skip duplicate check={self.skip_duplicate_check}, Skip hash={self.skip_content_hash}")
        if self.max_workers >= 50:
            logger.warning("High concurrency mode (50+ workers) - ensure MinIO server can handle load!")
    
    def _create_s3_client(self):
        """Create MinIO/S3 client with connection pooling"""
        try:
            # Configure S3 client with connection pooling
            config = Config(
                signature_version='s3v4',
                retries={
                    'max_attempts': 3,
                    'mode': 'adaptive'
                },
                max_pool_connections=self.max_workers * 3  # Connection pool size
            )
            
            endpoint_url = f"{'https' if self.minio_secure else 'http'}://{self.minio_endpoint}"
            
            s3_client = boto3.client(
                's3',
                endpoint_url=endpoint_url,
                aws_access_key_id=self.minio_access_key,
                aws_secret_access_key=self.minio_secret_key,
                config=config
            )
            
            logger.info(f"S3 client created successfully: {endpoint_url}")
            return s3_client
            
        except Exception as e:
            logger.error(f"Failed to create S3 client: {e}")
            raise
    
    def _parse_start_time(self, start_time_str: Optional[str]) -> Optional[tuple]:
        """Parse start time string in HH:MM format"""
        if not start_time_str or not start_time_str.strip():
            return None
        
        try:
            time_parts = start_time_str.strip().split(':')
            if len(time_parts) != 2:
                raise ValueError("Expected format HH:MM")
            
            hour, minute = int(time_parts[0]), int(time_parts[1])
            
            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                raise ValueError("Invalid hour or minute value")
            
            logger.info(f"Scheduler start time set to: {hour:02d}:{minute:02d}")
            return (hour, minute)
            
        except Exception as e:
            logger.error(f"Invalid start_time format '{start_time_str}': {e}")
            logger.error("Expected format: HH:MM (24-hour format), e.g., '02:00' for 2 AM")
            return None
    
    def _should_start_processing(self) -> bool:
        """Check if processing should start based on scheduled time"""
        if not self.start_time:
            return True  # No schedule, start immediately
        
        now = datetime.now()
        scheduled_hour, scheduled_minute = self.start_time
        current_hour, current_minute = now.hour, now.minute
        
        # Check if current time matches scheduled time (within the same minute)
        if current_hour == scheduled_hour and current_minute == scheduled_minute:
            logger.info(f"Starting processing at scheduled time: {scheduled_hour:02d}:{scheduled_minute:02d}")
            return True
        
        return False
    
    @retry_on_failure(max_retries=DEFAULT_MAX_RETRIES, delay=DEFAULT_RETRY_DELAY, exceptions=(ClientError, BotoCoreError))
    def _list_xml_files(self) -> List[str]:
        """List all XML files in the MinIO bucket with the specified prefix"""
        try:
            xml_files = []
            paginator = self.s3_client.get_paginator('list_objects_v2')
            
            prefix = f"{self.minio_upload_prefix}/" if self.minio_upload_prefix else ""
            
            for page in paginator.paginate(Bucket=self.minio_bucket, Prefix=prefix):
                if 'Contents' in page:
                    for obj in page['Contents']:
                        key = obj['Key']
                        # Extract filename from full path
                        filename = key.split('/')[-1]
                        if filename.endswith('.xml') or filename.endswith('.XML'):
                            xml_files.append(filename)
            
            logger.info(f"Found {len(xml_files)} XML files in {self.minio_bucket}/{prefix}")
            record_s3_success()
            return xml_files
            
        except Exception as e:
            logger.error(f"Error listing XML files from MinIO: {e}")
            record_s3_failure()
            raise
    
    @retry_on_failure(max_retries=DEFAULT_MAX_RETRIES, delay=DEFAULT_RETRY_DELAY, exceptions=(ClientError, BotoCoreError))
    def _download_file(self, filename: str) -> str:
        """Download XML file content from MinIO"""
        try:
            key = f"{self.minio_upload_prefix}/{filename}"
            
            response = self.s3_client.get_object(Bucket=self.minio_bucket, Key=key)
            content = response['Body'].read().decode('utf-8')
            
            record_s3_success()
            return content
            
        except Exception as e:
            logger.error(f"Error downloading {filename} from MinIO: {e}")
            record_s3_failure()
            raise
    
    @retry_on_failure(max_retries=DEFAULT_MAX_RETRIES, delay=DEFAULT_RETRY_DELAY, exceptions=(ClientError, BotoCoreError))
    def _upload_file(self, filename: str, content: bytes):
        """Upload CSV file to MinIO"""
        try:
            key = f"{self.minio_output_prefix}/{filename}"
            
            self.s3_client.put_object(
                Bucket=self.minio_bucket,
                Key=key,
                Body=content,
                ContentType='text/csv'
            )
            
            logger.debug(f"Uploaded {filename} to MinIO: {self.minio_bucket}/{key}")
            record_s3_success()
            
        except Exception as e:
            logger.error(f"Error uploading {filename} to MinIO: {e}")
            record_s3_failure()
            raise
    
    def _load_processed_files(self) -> Set[str]:
        """Load set of already processed filenames from JSON file"""
        try:
            if Path(self.local_tracking_file).exists():
                with open(self.local_tracking_file, 'r') as f:
                    data = json.load(f)
                    processed = set(data.get('processed_files', []))
                    logger.info(f"Loaded {len(processed)} processed files from {self.local_tracking_file}")
                    return processed
            else:
                logger.info(f"No existing tracking file found at {self.local_tracking_file}")
                return set()
        except Exception as e:
            logger.error(f"Error loading processed files: {e}")
            return set()
    
    def _load_failed_files(self) -> Dict[str, int]:
        """Load dictionary of failed files with attempt counts from JSON file"""
        try:
            if Path(self.failed_files_tracking_file).exists():
                with open(self.failed_files_tracking_file, 'r') as f:
                    data = json.load(f)
                    failed = data.get('failed_files', {})
                    logger.info(f"Loaded {len(failed)} permanently failed files from {self.failed_files_tracking_file}")
                    if failed:
                        logger.warning(f"Files permanently failed (max {self.max_file_retries} attempts): {list(failed.keys())[:10]}{'...' if len(failed) > 10 else ''}")
                    return failed
            else:
                logger.info(f"No existing failed files tracking file found at {self.failed_files_tracking_file}")
                return {}
        except Exception as e:
            logger.error(f"Error loading failed files: {e}")
            return {}
    
    def _save_failed_files(self):
        """Save permanently failed files to JSON file"""
        try:
            with self._lock:
                # Only save files that have reached max retries
                permanently_failed = {filename: count for filename, count in self.failed_files.items() 
                                     if count >= self.max_file_retries}
                
                data = {
                    'failed_files': permanently_failed,
                    'last_updated': datetime.now().isoformat(),
                    'max_retries': self.max_file_retries,
                    'note': 'Files that permanently failed after max retry attempts. Delete file entries to retry them.'
                }
                
                with open(self.failed_files_tracking_file, 'w') as f:
                    json.dump(data, f, indent=2)
                
                if permanently_failed:
                    logger.info(f"Saved {len(permanently_failed)} permanently failed files to {self.failed_files_tracking_file}")
        except Exception as e:
            logger.error(f"Error saving failed files: {e}")
    
    def _save_processed_files(self, force: bool = False):
        """Save processed files to JSON file (batched for performance)"""
        try:
            current_time = time.time()
            time_since_last_save = current_time - self._last_save_time
            
            # Save if forced, or if auto-save interval has elapsed and there are pending changes
            should_save = force or (time_since_last_save >= self._auto_save_interval and len(self._pending_processed) > 0)
            
            if not should_save:
                return
            
            with self._lock:
                # Merge pending into main set
                if self._pending_processed:
                    self.processed_files.update(self._pending_processed)
                    self._pending_processed.clear()
                
                # Save to file
                data = {
                    'processed_files': sorted(list(self.processed_files)),
                    'last_updated': datetime.now().isoformat()
                }
                
                with open(self.local_tracking_file, 'w') as f:
                    json.dump(data, f, indent=2)
                
                self._last_save_time = current_time
                logger.debug(f"Saved {len(self.processed_files)} processed files to {self.local_tracking_file}")
                
        except Exception as e:
            logger.error(f"Error saving processed files: {e}")
    
    def _load_serial_site_mapping(self) -> Dict[str, str]:
        """Load serial number to site name mapping from JSON file"""
        try:
            if Path(self.serial_site_mapping_file).exists():
                with open(self.serial_site_mapping_file, 'r') as f:
                    mapping = json.load(f)
                    logger.info(f"Loaded {len(mapping)} serial-site mappings from {self.serial_site_mapping_file}")
                    return mapping
            else:
                logger.info(f"No existing mapping file found at {self.serial_site_mapping_file}")
                return {}
        except Exception as e:
            logger.error(f"Error loading serial-site mapping: {e}")
            return {}
    
    def _save_serial_site_mapping(self):
        """Save serial number to site name mapping to JSON file"""
        try:
            with self._lock:
                with open(self.serial_site_mapping_file, 'w') as f:
                    json.dump(self.serial_site_mapping, f, indent=2)
                logger.debug(f"Saved {len(self.serial_site_mapping)} serial-site mappings")
        except Exception as e:
            logger.error(f"Error saving serial-site mapping: {e}")
    
    def _extract_serial_and_site_from_filename(self, filename: str) -> Tuple[Optional[str], Optional[str]]:
        """
        Extract serial number and site name from filename - same logic as FTP mode
        Format: A20251227.0000--600-0005--600_2C7AF4.00103000345
        Returns: (serial_number, site_name) where site_name is just '2C7AF4'
        """
        try:
            # Remove .xml extension and 'A' prefix
            name = filename.replace('.xml', '').replace('.XML', '').replace('A', '', 1)
            
            # Split by underscore to separate parts
            parts = name.split('_')
            
            if len(parts) < 2:
                logger.warning(f"Cannot parse filename: {filename}")
                return None, None
            
            # Extract serial number from last part: 2C7AF4.00103000345
            serial_part = parts[-1]
            serial_number = serial_part.split('.')[-1] if '.' in serial_part else None
            
            if not serial_number:
                return None, None
            
            # Extract site name from the part before the dot
            # For: --600-0005--600_2C7AF4.00103000345
            # site_name should be just '2C7AF4' (from 2C7AF4.00103000345)
            if '.' in serial_part:
                site_name = serial_part.split('.')[0]  # Get 2C7AF4 from 2C7AF4.00103000345
            else:
                # Fallback: try to extract from the full path
                full_site = '_'.join(parts[:-1]).split('--')[-1] if len(parts) > 1 else None
                site_name = full_site.split('_')[-1] if full_site and '_' in full_site else full_site
            
            # Update mapping
            if serial_number and site_name:
                with self._lock:
                    if serial_number not in self.serial_site_mapping:
                        self.serial_site_mapping[serial_number] = site_name
                        self._save_serial_site_mapping()
            
            return serial_number, site_name
            
        except Exception as e:
            logger.error(f"Error extracting serial/site from {filename}: {e}")
            return None, None
    
    def _parse_xml_content(self, xml_content: str) -> Tuple[Optional[str], Optional[str], Optional[pd.DataFrame]]:
        """
        Parse XML content and extract beginTime, endTime, and counter data
        Uses same business logic as FTP mode to handle 3GPP XML format with position-based measType elements
        Returns: (beginTime, endTime, dataframe)
        """
        try:
            root = ET.fromstring(xml_content)
            
            # Define namespace for 3GPP XML
            ns = {'ns': 'http://www.3gpp.org/ftp/specs/archive/32_series/32.435#measCollec'}
            
            # Extract beginTime and endTime from measInfo
            begin_time = None
            end_time = None
            
            # Find granularityPeriod element
            granularity_elem = root.find('.//{*}granPeriod')
            if granularity_elem is not None:
                duration = granularity_elem.get('duration', '')
                end_time_str = granularity_elem.get('endTime', '')
                
                if end_time_str:
                    end_time = end_time_str
                    
                    # Calculate begin time from duration (format: PT900S = 900 seconds)
                    if duration.startswith('PT') and duration.endswith('S'):
                        duration_seconds = int(duration[2:-1])
                        end_dt = datetime.fromisoformat(end_time_str.replace('Z', '+00:00'))
                        begin_dt = end_dt - timedelta(seconds=duration_seconds)
                        begin_time = begin_dt.isoformat()
            
            # Extract counter data using FTP mode's position-based parsing logic
            records = []
            
            # Find all measInfo elements
            for meas_info in root.findall('.//ns:measInfo', ns):
                # Extract measType elements with position attributes (3GPP format)
                # Format: <measType p="174">RRC.AttConnEstab</measType>
                meas_types = {}
                for meas_type in meas_info.findall('.//ns:measType', ns):
                    position = meas_type.get('p')
                    name = meas_type.text
                    # Only store counters that we care about (in COUNTER_AGGREGATION)
                    if position and name and name in COUNTER_AGGREGATION:
                        meas_types[position] = name
                
                if not meas_types:
                    continue  # Skip if no relevant counters found
                
                # Extract measValue elements (data rows)
                # Format: <r p="174">38</r>
                for meas_value in meas_info.findall('.//ns:measValue', ns):
                    # Get cellIdentity from measObjLdn attribute
                    # Example: measObjLdn="CellIdentity=26538789,SctpAssoc=1"
                    meas_obj_ldn = meas_value.get('measObjLdn', '')
                    if not meas_obj_ldn:
                        continue
                    
                    # Extract just the cell ID number from measObjLdn
                    # Pattern: CellIdentity=26538789 or LNCEL-123456
                    cell_identity = 'unknown'
                    cell_match = re.search(r'CellIdentity\s*=\s*(\d+)', meas_obj_ldn, re.IGNORECASE)
                    if cell_match:
                        cell_identity = cell_match.group(1)
                    else:
                        # Try LNCEL pattern as fallback
                        cell_match = re.search(r'LNCEL[_-]?(\d+)', meas_obj_ldn, re.IGNORECASE)
                        if cell_match:
                            cell_identity = cell_match.group(1)
                        else:
                            logger.warning(f"Could not extract cellIdentity from: {meas_obj_ldn}")
                    
                    record = {'cellIdentity': cell_identity, 'measObjLdn': meas_obj_ldn}
                    
                    # Extract all r elements (counter values indexed by position)
                    for r_elem in meas_value.findall('.//ns:r', ns):
                        position = r_elem.get('p')
                        value = r_elem.text
                        
                        # Match position to counter name
                        if position in meas_types:
                            counter_name = meas_types[position]
                            # Convert value to numeric if possible
                            if value and value != 'NIL':
                                try:
                                    record[counter_name] = float(value) if '.' in value else int(value)
                                except ValueError:
                                    record[counter_name] = 0
                            else:
                                record[counter_name] = 0
                    
                    # Only add record if it has counter data
                    if len(record) > 1:  # More than just cellIdentity
                        records.append(record)
            
            if not records:
                logger.warning("No counter data found in XML")
                return begin_time, end_time, None
            
            df = pd.DataFrame(records)
            return begin_time, end_time, df
            
        except Exception as e:
            logger.error(f"Error parsing XML: {e}")
            return None, None, None
    
    def _create_csv_filename(
        self,
        serial_number: str,
        site_name: str,
        begin_time: str,
        cell_identity: str,
        content_hash: str = None
    ) -> str:
        """
        Create CSV filename based on metadata - same format as FTP mode
        Format: {serial_number}_{site_name}_{cellIdentity}_{YYYYMMDD_HHMM}[_hash].csv
        Example: 00103000345_2C7AF4_26523429_20251227_0000.csv
        """
        try:
            # Remove timezone info from begin_time
            processed_time = re.sub(r'[+-]\d{2}:?\d{2}$', '', begin_time)
            
            # Parse begin time and format as YYYYMMDD_HHMM
            begin_dt = datetime.fromisoformat(processed_time)
            begin_formatted = begin_dt.strftime('%Y%m%d_%H%M')
            
            # Create filename: {serial}_{site}_{cellIdentity}_{begin_datetime}.csv
            # Do NOT add hash suffix - keep format simple and consistent with FTP mode
            filename = f"{serial_number}_{site_name}_{cell_identity}_{begin_formatted}.csv"
            
            return filename
        except Exception as e:
            logger.error(f"Error creating CSV filename: {e}")
            logger.error(f"Failed parsing begin_time: {begin_time}")
            # Fallback filename
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            fallback_hash = content_hash[:8] if content_hash else 'fallback'
            return f"{serial_number}_{site_name}_{cell_identity}_{timestamp}_{fallback_hash}.csv"
    
    def _generate_csv_files_from_dataframe(self, df: pd.DataFrame, serial_number: str, site_name: str, 
                                           begin_time: str, end_time: str) -> List[Tuple[str, bytes]]:
        """
        Generate CSV files from dataframe - one CSV per row (per cell)
        Same format as FTP mode: removes metadata columns, only counter data
        Returns: List of (csv_filename, csv_content_bytes) tuples
        """
        try:
            csv_files = []
            
            # Iterate through each row in the DataFrame (one CSV per cell)
            for idx, row in df.iterrows():
                cell_identity = row.get('cellIdentity', 'unknown')
                
                # Create single-row dataframe
                row_df = pd.DataFrame([row])
                
                # Remove metadata columns - keep only counter data (same as FTP mode)
                columns_to_drop = ['cellIdentity', 'measObjLdn']
                row_df = row_df.drop(columns=columns_to_drop, errors='ignore')
                
                # Generate CSV content with consistent formatting
                csv_buffer = io.StringIO()
                row_df.to_csv(csv_buffer, index=False, lineterminator='\n')
                csv_content = csv_buffer.getvalue()
                
                # Generate content hash for collision detection
                content_hash = generate_content_hash(csv_content)
                
                # Create CSV filename (same format as FTP mode)
                csv_filename = self._create_csv_filename(
                    serial_number,
                    site_name,
                    begin_time,
                    cell_identity,
                    None  # No hash suffix
                )
                
                csv_files.append((csv_filename, csv_content.encode('utf-8')))
            
            return csv_files
            
        except Exception as e:
            logger.error(f"Error generating CSV files: {e}")
            raise
    
    def _process_single_file(self, filename: str) -> bool:
        """Process a single XML file: download, parse, generate CSVs (one per cell), upload"""
        try:
            # Download XML
            xml_content = self._download_file(filename)
            
            # Extract serial and site from filename
            serial_number, site_name = self._extract_serial_and_site_from_filename(filename)
            if not serial_number:
                logger.warning(f"Could not extract serial number from {filename}, skipping")
                return False
            
            # Parse XML
            begin_time, end_time, df = self._parse_xml_content(xml_content)
            if df is None or df.empty:
                logger.warning(f"No data extracted from {filename}, skipping")
                return False
            
            # Generate CSV files (one per cell/row) - same as FTP mode
            csv_files = self._generate_csv_files_from_dataframe(
                df, serial_number, site_name, begin_time, end_time
            )
            
            # Upload all CSV files
            for csv_filename, csv_content in csv_files:
                self._upload_file(csv_filename, csv_content)
            
            logger.debug(f"Successfully processed {filename} -> Created {len(csv_files)} CSV files")
            return True
            
        except Exception as e:
            logger.error(f"Error processing {filename}: {e}")
            return False
    
    def _should_process_file(self, filename: str) -> bool:
        """Check if file should be processed"""
        with self._lock:
            return self._should_process_file_unlocked(filename)
    
    def _should_process_file_unlocked(self, filename: str) -> bool:
        """Check if file should be processed (without acquiring lock)"""
        # Check if already processed
        if filename in self.processed_files:
            return False
        
        # Check if permanently failed (max retries reached)
        if self.failed_files.get(filename, 0) >= self.max_file_retries:
            return False
        
        return True
    
    def _process_files_in_batches(self, files: List[str], batch_size: int) -> Tuple[int, int]:
        """Process files in batches with multi-threading"""
        total_files = len(files)
        processed_count = 0
        failed_count = 0
        
        for i in range(0, total_files, batch_size):
            if self._stop_event.is_set():
                logger.info("Stop event set, halting batch processing")
                break
            
            batch = files[i:i + batch_size]
            batch_num = (i // batch_size) + 1
            total_batches = (total_files + batch_size - 1) // batch_size
            
            logger.info(f"Processing batch {batch_num}/{total_batches} ({len(batch)} files)")
            
            batch_processed, batch_failed = self._process_file_batch(batch)
            processed_count += batch_processed
            failed_count += batch_failed
            
            # Save progress after each batch
            self._save_processed_files()
        
        return processed_count, failed_count
    
    def _process_file_batch(self, batch_files: List[str]) -> Tuple[int, int]:
        """Process a batch of files with multi-threading"""
        start_time = time.time()
        processed_count = 0
        failed_count = 0
        
        # Filter out files that should not be processed
        files_to_process = []
        with self._lock:
            for filename in batch_files:
                if self._should_process_file_unlocked(filename):
                    self._pending_processed.add(filename)
                    files_to_process.append(filename)
        
        batch_files = files_to_process
        if not batch_files:
            logger.debug("No new files to process in this batch")
            return 0, 0
        
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            # Submit files for processing
            future_to_file = {executor.submit(self._process_single_file, filename): filename 
                              for filename in batch_files}
            
            # Process completed files
            for future in as_completed(future_to_file):
                if self._stop_event.is_set():
                    executor.shutdown(wait=False, cancel_futures=True)
                    break
                
                filename = future_to_file[future]
                try:
                    success = future.result()
                    
                    with self._lock:
                        if success:
                            # Move from pending to processed only on success
                            self._pending_processed.discard(filename)
                            self.processed_files.add(filename)
                            self._processed_count += 1
                            self._total_processed += 1
                            processed_count += 1
                            
                            # Periodic progress log
                            if self._total_processed % 500 == 0 or (time.time() - self._last_progress_log) > 30:
                                if not self._start_time:
                                    self._start_time = time.time()
                                elapsed = time.time() - self._start_time
                                rate = self._total_processed / elapsed if elapsed > 0 else 0
                                remaining = 1_000_000 - self._total_processed
                                eta_seconds = remaining / rate if rate > 0 else 0
                                logger.info(f"Progress: {self._total_processed:,}/1M files | Rate: {rate:.1f}/sec | ETA: {eta_seconds/3600:.1f}h")
                                self._last_progress_log = time.time()
                        else:
                            # Remove from pending and track failure
                            self._pending_processed.discard(filename)
                            self.failed_files[filename] = self.failed_files.get(filename, 0) + 1
                            failed_count += 1
                            # Log permanent failures
                            if self.failed_files[filename] >= self.max_file_retries:
                                logger.error(f"File permanently failed after {self.max_file_retries} attempts: {filename}")
                                self._save_failed_files()  # Persist permanently failed file
                        
                except Exception as e:
                    logger.error(f"Error processing {filename}: {e}")
                    failed_count += 1
                    # Remove from pending and track failure
                    with self._lock:
                        self._pending_processed.discard(filename)
                        self.failed_files[filename] = self.failed_files.get(filename, 0) + 1
                        if self.failed_files[filename] >= self.max_file_retries:
                            logger.error(f"File permanently failed after {self.max_file_retries} attempts: {filename}")
                            self._save_failed_files()  # Persist permanently failed file
        
        elapsed = time.time() - start_time
        rate = processed_count / elapsed if elapsed > 0 else 0
        logger.info(f"Batch complete: {processed_count} files in {elapsed:.1f}s | Rate: {rate:.1f} files/sec")
        
        return processed_count, failed_count
    
    def watch(self):
        """Main watch loop: continuously monitor for new XML files and process them"""
        logger.info("Starting MinIO file watcher...")
        
        # Test connection on startup
        try:
            self.s3_client.head_bucket(Bucket=self.minio_bucket)
            logger.info(f"Successfully connected to MinIO bucket: {self.minio_bucket}")
        except Exception as e:
            logger.error(f"Failed to connect to MinIO bucket: {e}")
            logger.error("Will retry during file operations")
        
        while not self._stop_event.is_set():
            try:
                # Check if we should start processing (based on schedule)
                if not self._should_start_processing():
                    logger.debug(f"Waiting for scheduled start time: {self.start_time[0]:02d}:{self.start_time[1]:02d}")
                    time.sleep(60)  # Check every minute
                    continue
                
                # Check circuit breaker
                if should_skip_s3_operations():
                    logger.warning("Too many S3 failures, pausing operations...")
                    time.sleep(60)
                    continue
                
                logger.info("Scanning for new XML files...")
                
                # List all XML files
                all_xml_files = self._list_xml_files()
                
                # Filter out already processed files
                new_files = [f for f in all_xml_files if self._should_process_file(f)]
                
                if new_files:
                    logger.info(f"Found {len(new_files)} new files to process")
                    
                    # Process files in batches
                    processed, failed = self._process_files_in_batches(new_files, self.batch_size)
                    
                    logger.info(f"Completed processing: {processed} successful, {failed} failed")
                else:
                    logger.info("No new files to process")
                
                # Save progress
                self._save_processed_files(force=True)
                
                # Wait before next scan
                logger.info(f"Waiting {self.polling_interval} seconds before next scan...")
                self._stop_event.wait(self.polling_interval)
                
            except KeyboardInterrupt:
                logger.info("Received interrupt signal, stopping...")
                break
            except Exception as e:
                logger.error(f"Error in watch loop: {e}")
                logger.error(traceback.format_exc())
                # Wait before retrying
                time.sleep(self.retry_delay)
        
        logger.info("File watcher stopped")
    
    def start(self):
        """Start the file watcher in a background thread"""
        if self._thread and self._thread.is_alive():
            logger.warning("File watcher is already running")
            return
        
        self._stop_event.clear()
        self._thread = Thread(target=self.watch, daemon=True)
        self._thread.start()
        logger.info("File watcher started in background thread")
    
    def stop(self):
        """Stop the file watcher gracefully"""
        logger.info("Stopping file watcher...")
        self._stop_event.set()
        
        if self._thread:
            self._thread.join(timeout=10)
            if self._thread.is_alive():
                logger.warning("File watcher thread did not stop gracefully")
            else:
                logger.info("File watcher stopped successfully")
        
        # Save final state
        self._save_processed_files(force=True)
