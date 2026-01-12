"""
HTTP File Browser XML File Watcher Service

This service monitors an HTTP File Browser server for new XML files, processes them to extract
counter data organized by cellIdentity, and generates CSV files grouped by 
serial number, site, datetime, and cellIdentity.

Features:
- Multi-threaded processing for handling millions of XML files
- Session management with automatic reconnection
- Retry logic with exponential backoff
- processed_files.json tracking to avoid duplicate processing
- Same business logic as FTP and local mode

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
from queue import Queue
from functools import wraps
import hashlib
import threading
import os
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Configuration constants - Read from environment variables
DEFAULT_HTTP_TIMEOUT = int(os.getenv('HTTP_TIMEOUT', '30'))  # Read from .env
DEFAULT_MAX_RETRIES = 3   # More retries for better reliability
DEFAULT_RETRY_DELAY = 0.5   # Minimal delay for instant recovery
DEFAULT_MAX_WORKERS = int(os.getenv('HTTP_BROWSER_MAX_WORKERS', '50'))  # Read from .env
DEFAULT_BATCH_SIZE = int(os.getenv('HTTP_BROWSER_BATCH_SIZE', '2000'))  # Read from .env
DEFAULT_CONNECTION_POOL_SIZE = 100  # Massive connection pool
DEFAULT_SKIP_DUPLICATE_CHECK = os.getenv('HTTP_BROWSER_SKIP_DUPLICATE_CHECK', 'true').lower() == 'true'  # Read from .env
DEFAULT_SKIP_CONTENT_HASH = os.getenv('HTTP_BROWSER_SKIP_CONTENT_HASH', 'true').lower() == 'true'  # Read from .env

# Global HTTP failure tracking for circuit breaker
_http_failure_count = 0
_http_failure_lock = threading.Lock()
_last_http_failure_time = None
HTTP_FAILURE_THRESHOLD = 10  # Circuit breaker threshold
HTTP_FAILURE_RESET_TIME = 300  # Reset failure count after 5 minutes

def record_http_failure():
    """Record an HTTP failure for circuit breaker logic"""
    global _http_failure_count, _last_http_failure_time
    with _http_failure_lock:
        _http_failure_count += 1
        _last_http_failure_time = time.time()
        logger.warning(f"HTTP failure recorded. Total failures: {_http_failure_count}")


def should_skip_http_operations() -> bool:
    """Check if HTTP operations should be skipped due to too many failures"""
    global _http_failure_count, _last_http_failure_time
    
    with _http_failure_lock:
        # Reset counter if enough time has passed
        if _last_http_failure_time and (time.time() - _last_http_failure_time) > HTTP_FAILURE_RESET_TIME:
            logger.info(f"Resetting HTTP failure count after {HTTP_FAILURE_RESET_TIME}s timeout")
            _http_failure_count = 0
            _last_http_failure_time = None
        
        if _http_failure_count >= HTTP_FAILURE_THRESHOLD:
            logger.error(f"HTTP circuit breaker OPEN: {_http_failure_count} failures. Skipping HTTP operations.")
            return True
    
    return False


def record_http_success():
    """Record an HTTP success to help reset failure tracking"""
    global _http_failure_count
    with _http_failure_lock:
        if _http_failure_count > 0:
            _http_failure_count = max(0, _http_failure_count - 1)
            logger.debug(f"HTTP success recorded. Remaining failures: {_http_failure_count}")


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


def create_robust_http_session(timeout: int = DEFAULT_HTTP_TIMEOUT, pool_size: int = DEFAULT_CONNECTION_POOL_SIZE) -> requests.Session:
    """Create a robust HTTP session with retry logic and aggressive connection pooling for high concurrency"""
    session = requests.Session()
    
    # Configure retry strategy - aggressive for speed
    retry_strategy = Retry(
        total=2,  # Reduced for faster failure
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["HEAD", "GET", "PUT", "DELETE", "OPTIONS", "TRACE", "POST"],  # Updated from method_whitelist
        backoff_factor=0.5  # Faster backoff
    )
    
    adapter = HTTPAdapter(
        max_retries=retry_strategy,
        pool_connections=pool_size,  # High connection pool
        pool_maxsize=pool_size * 2   # Even higher max size
    )
    
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    
    # Set default timeout
    session.timeout = timeout
    
    return session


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


class HTTPBrowserFileWatcher:
    """
    Watches HTTP File Browser server for new XML files and processes them into CSV files
    """
    
    def __init__(
        self,
        browser_url: str,
        browser_username: str,
        browser_password: str,
        browser_upload_dir: str,
        browser_output_dir: str,
        local_tracking_file: str = "processed_files.json",
        polling_interval: int = 60,
        max_workers: int = DEFAULT_MAX_WORKERS,
        batch_size: int = DEFAULT_BATCH_SIZE,
        serial_site_mapping_file: str = "serial_site_mapping.json",
        http_timeout: int = DEFAULT_HTTP_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_delay: int = DEFAULT_RETRY_DELAY,
        start_time: Optional[str] = None,
        skip_duplicate_check: bool = DEFAULT_SKIP_DUPLICATE_CHECK,
        skip_content_hash: bool = DEFAULT_SKIP_CONTENT_HASH
    ):
        """
        Initialize the HTTP File Browser file watcher
        
        Args:
            browser_url: File Browser server URL (e.g., http://192.168.68.63:9000/)
            browser_username: File Browser username
            browser_password: File Browser password
            browser_upload_dir: Directory to monitor for XML files (e.g., nybsys/test_xml)
            browser_output_dir: Directory to save CSV files (e.g., nybsys/csv_output)
            local_tracking_file: Local file to track processed files
            polling_interval: Seconds between checks (default 60)
            max_workers: Number of concurrent workers (default 3)
            batch_size: Save progress every N files (default 25)
            serial_site_mapping_file: JSON file to store serial_number -> site_name mappings
            http_timeout: HTTP request timeout in seconds (default 30)
            max_retries: Maximum retry attempts for operations (default 2)
            retry_delay: Delay between retries in seconds (default 0.5)
            start_time: Optional scheduled start time in HH:MM format
            skip_duplicate_check: Skip file existence checks for speed (default True)
            skip_content_hash: Skip content hashing for speed (default True)
        """
        # Validate configuration
        if max_workers < 1 or max_workers > 50:
            raise ValueError("max_workers must be between 1 and 50")
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        if http_timeout < 5:
            raise ValueError("http_timeout must be at least 5 seconds")
        
        self.browser_url = browser_url.rstrip('/')
        self.browser_username = browser_username
        self.browser_password = browser_password
        self.browser_upload_dir = browser_upload_dir.strip('/')
        self.browser_output_dir = browser_output_dir.strip('/')
        self.local_tracking_file = local_tracking_file
        self.polling_interval = polling_interval
        self.max_workers = max_workers
        self.batch_size = batch_size
        self.serial_site_mapping_file = serial_site_mapping_file
        self.http_timeout = http_timeout
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.start_time = self._parse_start_time(start_time)
        self.skip_duplicate_check = skip_duplicate_check
        self.skip_content_hash = skip_content_hash
        
        # Create HTTP session with aggressive connection pooling for high concurrency
        self.session = create_robust_http_session(timeout=http_timeout, pool_size=max_workers * 3)
        self._auth_token = None
        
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
        
        logger.info(f"Initialized HTTP Browser File Watcher - EXTREME PERFORMANCE MODE")
        logger.info(f"Browser URL: {self.browser_url}")
        logger.info(f"Upload directory: {self.browser_upload_dir}")
        logger.info(f"Output directory: {self.browser_output_dir}")
        logger.info(f"Max workers: {self.max_workers}, Batch size: {self.batch_size}")
        logger.info(f"Performance: Skip duplicate check={self.skip_duplicate_check}, Skip hash={self.skip_content_hash}")
        if self.max_workers >= 50:
            logger.warning("Ultra-high concurrency mode (50+ workers) - ensure server can handle load!")
        
    def _parse_start_time(self, start_time_str: Optional[str]) -> Optional[tuple]:
        """Parse start time string in HH:MM format"""
        if not start_time_str or not start_time_str.strip():
            return None
        
        try:
            time_parts = start_time_str.strip().split(':')
            if len(time_parts) != 2:
                raise ValueError("Invalid time format")
            
            hour = int(time_parts[0])
            minute = int(time_parts[1])
            
            if not (0 <= hour <= 23) or not (0 <= minute <= 59):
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
    
    @retry_on_failure(max_retries=DEFAULT_MAX_RETRIES, delay=DEFAULT_RETRY_DELAY, exceptions=(requests.RequestException,))
    def _authenticate(self) -> str:
        """Authenticate with File Browser and get auth token"""
        try:
            auth_url = f"{self.browser_url}/api/login"
            payload = {
                "username": self.browser_username,
                "password": self.browser_password
            }
            
            response = self.session.post(auth_url, json=payload, timeout=self.http_timeout)
            response.raise_for_status()
            
            # File Browser returns token in response body or header
            token = response.text.strip().strip('"')
            
            if not token:
                raise ValueError("No authentication token received")
            
            self._auth_token = token
            logger.info("Successfully authenticated with File Browser")
            record_http_success()
            return token
            
        except Exception as e:
            logger.error(f"Authentication failed: {e}")
            record_http_failure()
            raise
    
    def _ensure_authenticated(self):
        """Ensure we have a valid authentication token"""
        if not self._auth_token:
            self._authenticate()
    
    def _get_auth_headers(self) -> dict:
        """Get headers with authentication token"""
        self._ensure_authenticated()
        return {
            "X-Auth": self._auth_token
        }
    
    @retry_on_failure(max_retries=DEFAULT_MAX_RETRIES, delay=DEFAULT_RETRY_DELAY, exceptions=(requests.RequestException,))
    def _list_directory(self, directory: str) -> List[dict]:
        """List files in a directory on File Browser"""
        try:
            # Ensure directory path starts with /
            if not directory.startswith('/'):
                directory = '/' + directory
            
            list_url = f"{self.browser_url}/api/resources{directory}"
            print(list_url)
            headers = self._get_auth_headers()
            
            response = self.session.get(list_url, headers=headers, timeout=self.http_timeout)
            
            # If unauthorized, try to re-authenticate
            if response.status_code == 401:
                logger.warning("Authentication token expired, re-authenticating...")
                self._authenticate()
                headers = self._get_auth_headers()
                response = self.session.get(list_url, headers=headers, timeout=self.http_timeout)
            
            response.raise_for_status()
            
            data = response.json()
            items = data.get('items', [])
            
            record_http_success()
            return items
            
        except Exception as e:
            logger.error(f"Error listing directory {directory}: {e}")
            record_http_failure()
            raise
    
    def _list_xml_files(self) -> List[str]:
        """List all XML files in the upload directory"""
        try:
            items = self._list_directory(self.browser_upload_dir)
            
            xml_files = []
            for item in items:
                if not item.get('isDir', False):
                    filename = item.get('name', '')
                    if filename.lower().endswith('.xml'):
                        xml_files.append(filename)
            
            logger.info(f"Found {len(xml_files)} XML files in {self.browser_upload_dir}")
            return xml_files
            
        except Exception as e:
            logger.error(f"Error listing XML files: {e}")
            return []
    
    @retry_on_failure(max_retries=DEFAULT_MAX_RETRIES, delay=DEFAULT_RETRY_DELAY, exceptions=(requests.RequestException,))
    def _download_file(self, filename: str) -> bytes:
        """Download a file from File Browser"""
        try:
            # Ensure path starts with /
            file_path = f"/{self.browser_upload_dir}/{filename}"
            
            download_url = f"{self.browser_url}/api/raw{file_path}"
            headers = self._get_auth_headers()
            
            response = self.session.get(download_url, headers=headers, timeout=self.http_timeout, stream=True)
            
            # If unauthorized, try to re-authenticate
            if response.status_code == 401:
                logger.warning("Authentication token expired, re-authenticating...")
                self._authenticate()
                headers = self._get_auth_headers()
                response = self.session.get(download_url, headers=headers, timeout=self.http_timeout, stream=True)
            
            response.raise_for_status()
            
            content = response.content
            logger.debug(f"Downloaded {filename} ({len(content)} bytes)")
            
            record_http_success()
            return content
            
        except Exception as e:
            logger.error(f"Error downloading file {filename}: {e}")
            record_http_failure()
            raise
    
    @retry_on_failure(max_retries=DEFAULT_MAX_RETRIES, delay=DEFAULT_RETRY_DELAY, exceptions=(requests.RequestException,))
    def _upload_file(self, filename: str, content: bytes):
        """Upload a file to File Browser"""
        try:
            # Ensure path starts with /
            file_path = f"/{self.browser_output_dir}/{filename}"
            
            upload_url = f"{self.browser_url}/api/resources{file_path}"
            headers = self._get_auth_headers()
            headers['Content-Type'] = 'text/csv'
            
            response = self.session.post(upload_url, data=content, headers=headers, timeout=self.http_timeout)
            
            # If unauthorized, try to re-authenticate
            if response.status_code == 401:
                logger.warning("Authentication token expired, re-authenticating...")
                self._authenticate()
                headers = self._get_auth_headers()
                headers['Content-Type'] = 'text/csv'
                response = self.session.post(upload_url, data=content, headers=headers, timeout=self.http_timeout)
            
            response.raise_for_status()
            
            logger.debug(f"Uploaded {filename} ({len(content)} bytes)")
            record_http_success()
            
        except Exception as e:
            logger.error(f"Error uploading file {filename}: {e}")
            record_http_failure()
            raise
    
    def _check_file_exists(self, filename: str) -> bool:
        """Check if a file exists in the output directory"""
        try:
            file_path = f"/{self.browser_output_dir}/{filename}"
            check_url = f"{self.browser_url}/api/resources{file_path}"
            headers = self._get_auth_headers()
            
            response = self.session.get(check_url, headers=headers, timeout=self.http_timeout)
            
            # 200 = exists, 404 = doesn't exist
            return response.status_code == 200
            
        except Exception as e:
            logger.debug(f"Error checking file existence {filename}: {e}")
            return False
    
    def _upload_csv_safe(self, csv_filename: str, csv_content: str):
        """Upload CSV file with optional duplicate detection (skippable for performance)"""
        try:
            # In extreme performance mode, skip duplicate check and locking
            if self.skip_duplicate_check:
                # Direct upload without existence check
                csv_bytes = csv_content.encode('utf-8')
                self._upload_file(csv_filename, csv_bytes)
                record_http_success()
                return
            
            # Standard mode with duplicate detection
            csv_lock = get_csv_creation_lock(csv_filename)
            
            with csv_lock:
                # Double-check if file already exists
                if self._check_file_exists(csv_filename):
                    cleanup_csv_creation_lock(csv_filename)
                    return
                
                # Upload the CSV file
                csv_bytes = csv_content.encode('utf-8')
                self._upload_file(csv_filename, csv_bytes)
                
                cleanup_csv_creation_lock(csv_filename)
                record_http_success()
                
        except Exception as e:
            logger.error(f"Error uploading CSV {csv_filename}: {e}")
            
            # Check if this is a network error for failure tracking
            error_str = str(e).lower()
            is_network_error = any(error_code in error_str for error_code in ['connection', 'timeout', 'network', 'refused'])
            if is_network_error:
                record_http_failure()
            
            cleanup_csv_creation_lock(csv_filename)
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
                    'last_updated': datetime.now().isoformat(),
                    'total_count': len(self.processed_files)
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
                logger.debug(f"Saved serial-site mapping to {self.serial_site_mapping_file}")
        except Exception as e:
            logger.error(f"Error saving serial-site mapping: {e}")
    
    def _update_serial_site_mapping(self, serial_number: str, site_name: str):
        """Update serial number to site name mapping"""
        with self._lock:
            current_mapping = self.serial_site_mapping.get(serial_number)
            if current_mapping != site_name:
                self.serial_site_mapping[serial_number] = site_name
                self._save_serial_site_mapping()
                logger.debug(f"Updated mapping: {serial_number} -> {site_name}")
    
    def _get_site_name(self, serial_number: str, filename_site_name: str) -> str:
        """Get site name for a serial number (from mapping or filename)"""
        mapped_site = self.serial_site_mapping.get(serial_number)
        
        if mapped_site:
            # If filename has a different site name, update the mapping
            if mapped_site != filename_site_name:
                self._update_serial_site_mapping(serial_number, filename_site_name)
                return filename_site_name
            return mapped_site
        else:
            # New serial number, add to mapping
            self._update_serial_site_mapping(serial_number, filename_site_name)
            return filename_site_name
    
    def _parse_filename(self, filename: str) -> Optional[Dict[str, str]]:
        """
        Parse XML filename to extract metadata
        
        Expected format: A20251227.0000--600-0005--600_2C7AF4.00103000345
        Returns: {'serial_number': '00103000345', 'site_name': '600_2C7AF4'}
        """
        try:
            # Remove .xml extension
            name_without_ext = filename.replace('.xml', '')
            
            # Split by '.' to get the last part (serial number)
            parts = name_without_ext.split('.')
            if len(parts) < 2:
                logger.warning(f"Filename doesn't match expected format: {filename}")
                return None
            
            serial_number = parts[-1]  # Last part after final dot
            
            # Extract site name (part between last '--' and final '.')
            # Example: A20251227.0000--600-0005--600_2C7AF4.00103000345
            #                                    ^^^^^^^^^^
            remaining = '.'.join(parts[:-1])  # Everything except serial number
            if '--' in remaining:
                site_name = remaining.split('--')[-1]  # Last part after '--'
            else:
                site_name = 'unknown_site'
            
            return {
                'serial_number': serial_number,
                'site_name': site_name
            }
            
        except Exception as e:
            logger.error(f"Error parsing filename {filename}: {e}")
            return None
    
    def _parse_xml_content(self, xml_content: bytes) -> Tuple[Optional[pd.DataFrame], Optional[Dict[str, str]]]:
        """
        Parse XML content and extract counter data organized by measObjLdn (cellIdentity)
        
        Returns:
            Tuple of (DataFrame with counter data, datetime_info dict)
        """
        try:
            # Parse XML
            root = ET.fromstring(xml_content)
            
            # Define namespace
            ns = {'ns': 'http://www.3gpp.org/ftp/specs/archive/32_series/32.435#measCollec'}
            
            # Extract datetime information
            datetime_info = {}
            measCollec = root.find('.//ns:measCollec', ns)
            if measCollec is not None:
                datetime_info['beginTime'] = measCollec.get('beginTime', '')
                
            granPeriod = root.find('.//ns:granPeriod', ns)
            if granPeriod is not None:
                datetime_info['endTime'] = granPeriod.get('endTime', '')
            
            # Extract measInfo elements
            all_data = []
            
            for measInfo in root.findall('.//ns:measInfo', ns):
                # Extract measType mapping (position -> counter name)
                measTypes = {}
                for measType in measInfo.findall('.//ns:measType', ns):
                    position = measType.get('p')
                    counter_name = measType.text
                    measTypes[position] = counter_name
                
                # Extract measValue elements (one per cellIdentity/measObjLdn)
                for measValue in measInfo.findall('.//ns:measValue', ns):
                    row_data = {}
                    
                    # Extract measObjLdn (contains cellIdentity)
                    measObjLdn = measValue.get('measObjLdn')
                    if measObjLdn:
                        row_data['measObjLdn'] = measObjLdn
                        # Extract cellIdentity from measObjLdn
                        # Example: PLMN-PLMN/MRBTS-111111/LNBTS-111111/LNCEL-26523429
                        match = re.search(r'LNCEL-(\d+)', measObjLdn)
                        if match:
                            row_data['cellIdentity'] = match.group(1)
                        else:
                            # Fallback: try other patterns or use 'unknown'
                            logger.warning(f"Could not extract cellIdentity from: {measObjLdn}")
                            row_data['cellIdentity'] = 'unknown'
                    else:
                        logger.warning("measObjLdn attribute not found in measValue")
                        row_data['measObjLdn'] = ''
                        row_data['cellIdentity'] = 'unknown'
                    
                    # Extract all r elements (counter values)
                    for r in measValue.findall('.//ns:r', ns):
                        position = r.get('p')
                        value = r.text
                        
                        if position in measTypes:
                            counter_name = measTypes[position]
                            # Only include counters that are in COUNTER_AGGREGATION
                            if counter_name not in COUNTER_AGGREGATION:
                                continue
                            # Convert value to numeric if possible
                            if value and value != 'NIL':
                                try:
                                    row_data[counter_name] = float(value) if '.' in value else int(value)
                                except ValueError:
                                    row_data[counter_name] = value
                            else:
                                row_data[counter_name] = 0
                    
                    all_data.append(row_data)
            
            # Create DataFrame
            if all_data:
                df = pd.DataFrame(all_data)
                return df, datetime_info
            else:
                logger.warning("No data extracted from XML")
                return None, None
                
        except Exception as e:
            logger.error(f"Error parsing XML content: {e}")
            logger.error(traceback.format_exc())
            return None, None
    
    def _format_datetime(self, datetime_str: str) -> str:
        """
        Convert ISO datetime to readable format
        Example: 2025-12-27T00:00:00-06:00 -> 2025-12-27 06:00
        """
        try:
            # Remove timezone patterns
            import re
            processed_time = re.sub(r'[+-]\d{2}:?\d{2}$', '', datetime_str)
            
            # Parse ISO datetime
            dt = datetime.fromisoformat(processed_time)
            # Format as YYYY-MM-DD HH:MM
            return dt.strftime('%Y-%m-%d %H:%M')
        except Exception as e:
            logger.warning(f"Could not parse datetime {datetime_str}: {e}")
            return datetime_str
    
    def _create_csv_filename(
        self,
        serial_number: str,
        site_name: str,
        begin_time: str,
        end_time: str,
        cell_identity: str,
        content_hash: str = None
    ) -> str:
        """
        Create CSV filename based on metadata with collision detection
        
        Format: {serial_number}_{site_name}_{cellIdentity}_{datetime_range}[_hash].csv
        Example: 00103000345_2C7AF4_26523429_20251227_0000.csv
        """
        try:
            # Remove timezone patterns
            import re
            processed_time = re.sub(r'[+-]\d{2}:?\d{2}$', '', begin_time)
            
            # Parse begin time and format as YYYYMMDD_HHMM
            begin_dt = datetime.fromisoformat(processed_time)
            begin_formatted = begin_dt.strftime('%Y%m%d_%H%M')
            
            # Create base filename
            base_filename = f"{serial_number}_{site_name}_{cell_identity}_{begin_formatted}.csv"
            
            # Add content hash suffix if provided (for collision resolution)
            if content_hash:
                name_part = base_filename.rsplit('.', 1)[0]
                extension = base_filename.rsplit('.', 1)[1]
                filename = f"{name_part}_{content_hash}.{extension}"
            else:
                filename = base_filename
            
            return filename
        except Exception as e:
            logger.error(f"Error creating CSV filename: {e}")
            # Fallback filename
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            fallback_hash = content_hash[:8] if content_hash else 'fallback'
            return f"{serial_number}_{site_name}_{cell_identity}_{timestamp}_{fallback_hash}.csv"
    
    def _process_single_file(self, xml_filename: str) -> bool:
        """
        Process a single XML file: download, parse, create CSV, upload
        Optimized for high-throughput processing of millions of files
        
        Returns:
            True if successful, False otherwise
        """
        try:
            
            # Parse filename to extract metadata
            file_info = self._parse_filename(xml_filename)
            if not file_info:
                logger.warning(f"Skipping file with invalid name format: {xml_filename}")
                return False
            
            serial_number = file_info['serial_number']
            site_name = self._get_site_name(serial_number, file_info['site_name'])
            
            # Download XML file
            xml_content = self._download_file(xml_filename)
            
            if len(xml_content) == 0:
                logger.warning(f"Empty file: {xml_filename}")
                return False
            
            # Parse XML content
            df, datetime_info = self._parse_xml_content(xml_content)
            
            if df is None or df.empty:
                logger.warning(f"No data extracted from: {xml_filename}")
                return False
            
            # Add metadata columns
            df['serial_number'] = serial_number
            df['site_name'] = site_name
            
            if datetime_info:
                df['beginTime'] = datetime_info.get('beginTime', '')
                df['endTime'] = datetime_info.get('endTime', '')
            
            # Create one CSV file per row (per measObjLdn/cellIdentity)
            begin_time = datetime_info.get('beginTime', '') if datetime_info else ''
            end_time = datetime_info.get('endTime', '') if datetime_info else ''
            
            csv_files_created = 0
            
            # Iterate through each row in the DataFrame
            for idx, row in df.iterrows():
                cell_identity = row.get('cellIdentity', 'unknown')
                
                # Generate content for this specific row
                row_df = pd.DataFrame([row])
                # Remove metadata columns (they're in the filename)
                row_df = row_df.drop(columns=['measObjLdn', 'cellIdentity', 'serial_number', 'site_name', 'beginTime', 'endTime'], errors='ignore')
                
                # Generate CSV content
                csv_content = row_df.to_csv(index=False, lineterminator='\n')
                
                # Skip expensive content hash in performance mode
                if self.skip_content_hash:
                    content_hash = None
                else:
                    content_hash = generate_content_hash(csv_content)
                
                # Create CSV filename
                csv_filename = self._create_csv_filename(
                    serial_number,
                    site_name,
                    begin_time,
                    end_time,
                    cell_identity,
                    content_hash if (content_hash and len(csv_content) < 1000) else None
                )
                
                # Upload CSV with duplicate detection
                self._upload_csv_safe(csv_filename, csv_content)
                csv_files_created += 1
            
            # Skip debug logging for performance - only log on error
            return True
            
        except Exception as e:
            # Only log errors in extreme performance mode
            if self._total_processed % 100 == 0:  # Log every 100th error
                logger.error(f"Error processing file {xml_filename}: {e}")
            return False
    
    def _process_files_in_batches(self, files: List[str], batch_size: int = 1000) -> Tuple[int, int]:
        """Process files in smaller batches to manage memory and provide better progress tracking"""
        total_files = len(files)
        processed_count = 0
        failed_count = 0
        
        logger.info(f"Processing {total_files} files in batches of {batch_size}")
        
        for i in range(0, total_files, batch_size):
            if self._stop_event.is_set():
                logger.info("Stop event detected, halting batch processing")
                break
            
            batch = files[i:i + batch_size]
            batch_num = (i // batch_size) + 1
            total_batches = (total_files + batch_size - 1) // batch_size
            
            logger.info(f"Processing batch {batch_num}/{total_batches} ({len(batch)} files)")
            
            # Process this batch
            batch_processed, batch_failed = self._process_file_batch(batch)
            processed_count += batch_processed
            failed_count += batch_failed
            
            # Force save progress after each batch
            self._save_processed_files(force=True)
            
            logger.info(f"Batch {batch_num} complete: {batch_processed} processed, {batch_failed} failed")
        
        return processed_count, failed_count
    
    def _process_file_batch(self, batch_files: List[str]) -> Tuple[int, int]:
        """Process a batch of files with parallel processing optimized for massive scale"""
        processed_count = 0
        failed_count = 0
        start_time = time.time()
        
        # Log progress for large-scale operations
        if self._total_processed > 0 and self._total_processed % 10000 == 0:
            elapsed = time.time() - self._start_time if self._start_time else 0
            rate = self._total_processed / elapsed if elapsed > 0 else 0
            eta_seconds = (len(self.processed_files) + len(self._pending_processed)) / rate if rate > 0 else 0
            logger.info(f"Progress: {self._total_processed:,} files processed, Rate: {rate:.1f} files/sec, ETA: {eta_seconds/60:.1f} min")
        
        # Pre-mark only unprocessed files as pending
        files_to_process = []
        with self._lock:
            for filename in batch_files:
                if self._should_process_file_unlocked(filename):
                    self._pending_processed.add(filename)
                    files_to_process.append(filename)
                # Skip debug logging for performance
        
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
                            
                            # Periodic progress log (every 500 files or 30 seconds for reduced overhead)
                            if self._total_processed % 500 == 0 or (time.time() - self._last_progress_log) > 30:
                                if not self._start_time:
                                    self._start_time = time.time()
                                elapsed = time.time() - self._start_time
                                rate = self._total_processed / elapsed if elapsed > 0 else 0
                                remaining = 1_000_000 - self._total_processed  # Assume 1M target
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
                        
                except Exception as e:
                    logger.error(f"Error processing {filename}: {e}")
                    failed_count += 1
                    # Remove from pending and track failure
                    with self._lock:
                        self._pending_processed.discard(filename)
                        self.failed_files[filename] = self.failed_files.get(filename, 0) + 1
                        if self.failed_files[filename] >= self.max_file_retries:
                            logger.error(f"File permanently failed after {self.max_file_retries} attempts: {filename}")
        
        elapsed = time.time() - start_time
        rate = processed_count / elapsed if elapsed > 0 else 0
        logger.info(f"Batch complete: {processed_count} files in {elapsed:.1f}s | Rate: {rate:.1f} files/sec")
        
        return processed_count, failed_count
    
    def _should_process_file(self, filename: str) -> bool:
        """Check if a file should be processed (not already processed or pending)"""
        with self._lock:
            return self._should_process_file_unlocked(filename)
    
    def _should_process_file_unlocked(self, filename: str) -> bool:
        """Internal method to check if file should be processed (without lock)"""
        # Skip if already processed
        if filename in self.processed_files:
            return False
        # Skip if currently being processed
        if filename in self._pending_processed:
            return False
        # Skip if failed too many times (permanently failed)
        if self.failed_files.get(filename, 0) >= self.max_file_retries:
            return False
        return True
    
    def watch(self):
        """
        Main watch loop: continuously monitor for new XML files and process them
        """
        logger.info("Starting HTTP Browser file watcher...")
        
        # Authenticate on startup
        try:
            self._authenticate()
        except Exception as e:
            logger.error(f"Initial authentication failed: {e}")
            logger.error("Will retry authentication during file operations")
        
        while not self._stop_event.is_set():
            try:
                # Check if we should start processing (based on schedule)
                if not self._should_start_processing():
                    logger.debug(f"Waiting for scheduled start time: {self.start_time[0]:02d}:{self.start_time[1]:02d}")
                    time.sleep(60)  # Check every minute
                    continue
                
                # Check circuit breaker
                if should_skip_http_operations():
                    logger.warning("Too many HTTP failures, pausing operations...")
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
        
        # Close session
        if self.session:
            self.session.close()
    
    def is_running(self) -> bool:
        """Check if the file watcher is currently running"""
        return self._thread is not None and self._thread.is_alive()


# Example usage
if __name__ == "__main__":
    import os
    from dotenv import load_dotenv
    
    # Load environment variables
    load_dotenv()
    
    # Configuration from environment
    browser_url = os.getenv('FILE_BROWSER_URL', 'http://192.168.68.63:9000/')
    browser_username = os.getenv('FILE_BROWSER_USERNAME', 'nybsys')
    browser_password = os.getenv('FILE_BROWSER_PASSWORD', 'NybSys@1234!')
    browser_upload_dir = os.getenv('BROWSER_UPLOAD_DIR', 'nybsys/test_xml')
    browser_output_dir = os.getenv('BROWSER_OUTPUT_DIR', 'nybsys/csv_output')
    http_timeout = int(os.getenv('HTTP_TIMEOUT', '30'))
    
    # Create and start watcher
    watcher = HTTPBrowserFileWatcher(
        browser_url=browser_url,
        browser_username=browser_username,
        browser_password=browser_password,
        browser_upload_dir=browser_upload_dir,
        browser_output_dir=browser_output_dir,
        http_timeout=http_timeout,
        max_workers=3,
        batch_size=25
    )
    
    try:
        watcher.watch()
    except KeyboardInterrupt:
        logger.info("Shutting down...")
        watcher.stop()
