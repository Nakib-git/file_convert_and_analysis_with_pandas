"""
XML File Watcher Service for FTP Server

This service monitors an FTP server for new XML files, processes them to extract
counter data organized by cellIdentity, and generates CSV files grouped by 
serial number, site, datetime, and cellIdentity.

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
from ftplib import FTP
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


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Configuration constants
DEFAULT_FTP_TIMEOUT = 45  # Increased timeout for unstable connections
DEFAULT_MAX_RETRIES = 5   # Increased retries for network issues
DEFAULT_RETRY_DELAY = 3   # Reduced initial delay, exponential backoff will increase it
DEFAULT_MAX_WORKERS = 3   # Reduced workers to lower FTP server load
DEFAULT_BATCH_SIZE = 25   # Smaller batches for better error isolation

# Global FTP failure tracking
_ftp_failure_count = 0
_ftp_failure_lock = threading.Lock()
_last_ftp_failure_time = None
FTP_FAILURE_THRESHOLD = 10  # Circuit breaker threshold
FTP_FAILURE_RESET_TIME = 300  # Reset failure count after 5 minutes

def record_ftp_failure():
    """Record an FTP failure for circuit breaker logic"""
    global _ftp_failure_count, _last_ftp_failure_time
    with _ftp_failure_lock:
        _ftp_failure_count += 1
        _last_ftp_failure_time = time.time()
        logger.warning(f"FTP failure recorded. Total failures: {_ftp_failure_count}")


def should_skip_ftp_operations() -> bool:
    """Check if FTP operations should be skipped due to too many failures"""
    global _ftp_failure_count, _last_ftp_failure_time
    
    with _ftp_failure_lock:
        # Reset counter if enough time has passed
        if _last_ftp_failure_time and (time.time() - _last_ftp_failure_time) > FTP_FAILURE_RESET_TIME:
            logger.info(f"Resetting FTP failure count after {FTP_FAILURE_RESET_TIME}s timeout")
            _ftp_failure_count = 0
            _last_ftp_failure_time = None
        
        if _ftp_failure_count >= FTP_FAILURE_THRESHOLD:
            logger.error(f"FTP circuit breaker OPEN: {_ftp_failure_count} failures. Skipping FTP operations.")
            return True
    
    return False


def record_ftp_success():
    """Record an FTP success to help reset failure tracking"""
    global _ftp_failure_count
    with _ftp_failure_lock:
        if _ftp_failure_count > 0:
            _ftp_failure_count = max(0, _ftp_failure_count - 1)
            logger.debug(f"FTP success recorded. Remaining failures: {_ftp_failure_count}")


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
                    is_network_error = any(error_code in str(e) for error_code in ['10053', '10054', '10060', '10061', 'Connection', 'timeout'])
                    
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


def create_robust_ftp_connection(host: str, port: int, user: str, password: str, timeout: int = DEFAULT_FTP_TIMEOUT) -> FTP:
    """Create a robust FTP connection with better error handling"""
    try:
        ftp = FTP()
        ftp.connect(host, port, timeout=timeout)
        ftp.login(user, password)
        # Set passive mode to handle firewalls better
        ftp.set_pasv(True)
        # Set a shorter timeout for data transfers
        ftp.sock.settimeout(timeout)
        logger.debug(f"Successfully connected to FTP server {host}:{port}")
        return ftp
    except Exception as e:
        logger.error(f"Failed to create FTP connection to {host}:{port}: {str(e)}")
        raise


def is_ftp_connection_alive(ftp: FTP) -> bool:
    """Check if FTP connection is still alive"""
    try:
        ftp.voidcmd("NOOP")  # Send a no-operation command
        return True
    except:
        return False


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


class XMLFileWatcher:
    """
    Watches FTP server for new XML files and processes them into CSV files
    """
    
    def __init__(
        self,
        ftp_host: Optional[str] = None,
        ftp_username: Optional[str] = None,
        ftp_password: Optional[str] = None,
        ftp_port: int = 21,
        ftp_source_directory: str = "/xml_files",
        ftp_output_directory: str = "/csv_files",
        folder_source_path: Optional[str] = None,
        folder_output_path: Optional[str] = None,
        local_tracking_file: str = "processed_files.json",
        polling_interval: int = 60,
        max_workers: int = DEFAULT_MAX_WORKERS,
        batch_size: int = DEFAULT_BATCH_SIZE,
        serial_site_mapping_file: str = "serial_site_mapping.json",
        ftp_timeout: int = DEFAULT_FTP_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_delay: int = DEFAULT_RETRY_DELAY,
        start_time: Optional[str] = None
    ):
        """
        Initialize the file watcher
        
        Args:
            ftp_host: FTP server hostname (optional if using folder_source_path)
            ftp_username: FTP username (optional if using folder_source_path)
            ftp_password: FTP password (optional if using folder_source_path)
            ftp_port: FTP port (default 21)
            ftp_source_directory: Directory to monitor for XML files on FTP
            ftp_output_directory: Directory to save CSV files on FTP
            folder_source_path: Local folder path for XML files (if set, FTP is not used)
            folder_output_path: Local folder path for CSV output (if set, FTP is not used)
            local_tracking_file: Local file to track processed files
            polling_interval: Seconds between checks (default 60)
            max_workers: Number of concurrent workers (default 5)
            batch_size: Save progress every N files (default 50)
            serial_site_mapping_file: JSON file to store serial_number -> site_name mappings
            ftp_timeout: FTP connection timeout in seconds (default 30)
            max_retries: Maximum retry attempts for operations (default 3)
            retry_delay: Delay between retries in seconds (default 5)
        """
        # Validate configuration
        if max_workers < 1 or max_workers > 50:
            raise ValueError("max_workers must be between 1 and 50")
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        if ftp_timeout < 5:
            raise ValueError("ftp_timeout must be at least 5 seconds")
        
        self.ftp_host = ftp_host
        self.ftp_username = ftp_username
        self.ftp_password = ftp_password
        self.ftp_port = ftp_port
        self.ftp_source_directory = ftp_source_directory
        self.ftp_output_directory = ftp_output_directory
        self.folder_source_path = folder_source_path
        self.folder_output_path = folder_output_path
        self.local_tracking_file = local_tracking_file
        self.polling_interval = polling_interval
        self.max_workers = max_workers  # Number of concurrent workers
        self.batch_size = batch_size  # Number of files to process before saving progress
        self.serial_site_mapping_file = serial_site_mapping_file
        self.ftp_timeout = ftp_timeout  # FTP connection timeout
        self.max_retries = max_retries  # Maximum retry attempts
        self.retry_delay = retry_delay  # Delay between retries
        self.start_time = self._parse_start_time(start_time)  # Scheduled start time
        
        # Determine mode: Check USE_FTP_MODE environment variable first
        import os
        use_ftp_mode_env = os.getenv('USE_FTP_MODE', 'false').lower().strip()
        self.use_ftp_mode = use_ftp_mode_env in ('true', '1', 'yes', 'on')
        
        if self.use_ftp_mode:
            logger.info("Using FTP MODE (controlled by USE_FTP_MODE=true)")
            # Validate FTP credentials are provided
            if not all([ftp_host, ftp_username, ftp_password]):
                raise ValueError("FTP mode requires: FTP_HOST, FTP_USERNAME, FTP_PASSWORD")
            if not ftp_source_directory:
                raise ValueError("FTP mode requires: FTP_SOURCE_DIR")
        else:
            logger.info("Using LOCAL FOLDER MODE (controlled by USE_FTP_MODE=false)")
            # Validate local folder paths are provided
            if not folder_source_path:
                raise ValueError("Local mode requires: FOLDER_SOURCE_PATH")
            if not Path(folder_source_path).exists():
                raise ValueError(f"FOLDER_SOURCE_PATH does not exist: {folder_source_path}")
            if not folder_output_path:
                raise ValueError("Local mode requires: FOLDER_OUTPUT_PATH")
            # Create output folder if needed
            Path(folder_output_path).mkdir(parents=True, exist_ok=True)
        
        self.use_local_folder = not self.use_ftp_mode  # For backward compatibility
        
        # Load processed files from tracking file
        self.processed_files: Set[str] = self._load_processed_files()
        
        # Load and manage serial-to-site name mapping
        self.serial_site_mapping: Dict[str, str] = self._load_serial_site_mapping()
        
        # Thread-safe lock for updating processed files and mapping
        self._lock = Lock()
        
        # Batch tracking
        self._pending_processed: Set[str] = set()
        self._processed_count = 0
        self._last_save_time = time.time()
        self._auto_save_interval = 30  # Auto-save every 30 seconds for safety
        
        # Stop event for graceful shutdown
        self._stop_event = Event()
        self._thread: Optional[Thread] = None
        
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
            logger.error(f"Invalid START_TIME format '{start_time_str}': {e}. Expected format: HH:MM (24-hour)")
            return None
    
    def _wait_until_start_time(self):
        """Wait until the specified start time before beginning monitoring"""
        if not self.start_time:
            return  # No start time specified, start immediately
        
        start_hour, start_minute = self.start_time
        now = datetime.now()
        
        # Calculate target start time for today
        target_time = now.replace(hour=start_hour, minute=start_minute, second=0, microsecond=0)
        
        # If target time has already passed today, schedule for tomorrow
        if target_time <= now:
            target_time += timedelta(days=1)
        
        wait_seconds = (target_time - now).total_seconds()
        
        logger.info(f"Scheduler: Waiting until {target_time.strftime('%Y-%m-%d %H:%M:%S')} to start monitoring")
        logger.info(f"Scheduler: Will wait {wait_seconds:.0f} seconds ({wait_seconds/3600:.1f} hours)")
        
        # Wait until start time or until stop event is set
        if self._stop_event.wait(wait_seconds):
            logger.info("Scheduler: Stop event received while waiting for start time")
            return
        
        logger.info(f"Scheduler: Starting monitoring at scheduled time {target_time.strftime('%H:%M')}")
        
    def _load_processed_files(self) -> Set[str]:
        """Load list of already processed files from tracking file"""
        try:
            if Path(self.local_tracking_file).exists():
                with open(self.local_tracking_file, 'r') as f:
                    data = json.load(f)
                    return set(data.get('processed_files', []))
        except Exception as e:
            logger.warning(f"Could not load tracking file: {e}")
        return set()
    
    def _load_serial_site_mapping(self) -> Dict[str, str]:
        """Load serial number to site name mapping from file"""
        try:
            if Path(self.serial_site_mapping_file).exists():
                with open(self.serial_site_mapping_file, 'r') as f:
                    mapping = json.load(f)
                    logger.info(f"Loaded {len(mapping)} serial-to-site mappings from {self.serial_site_mapping_file}")
                    return mapping
        except Exception as e:
            logger.warning(f"Could not load serial-site mapping file: {e}")
        return {}
    
    def _save_serial_site_mapping(self):
        """Save serial number to site name mapping to file"""
        try:
            with self._lock:
                with open(self.serial_site_mapping_file, 'w') as f:
                    json.dump(self.serial_site_mapping, f, indent=2, sort_keys=True)
                logger.info(f"Saved {len(self.serial_site_mapping)} serial-to-site mappings to {self.serial_site_mapping_file}")
        except Exception as e:
            logger.error(f"Could not save serial-site mapping file: {e}")
    
    def _update_serial_site_mapping(self, serial_number: str, site_name: str):
        """Update serial-to-site mapping with new entry
        
        Args:
            serial_number: Serial number from filename
            site_name: Site name from filename
        """
        with self._lock:
            # Only update if not already mapped or if site_name is more specific
            if serial_number and site_name:
                existing = self.serial_site_mapping.get(serial_number)
                if not existing:
                    # New serial number - assign "Unknown" instead of parsed site_name
                    self.serial_site_mapping[serial_number] = "Unknown"
                elif len(site_name) > len(existing):
                    # Only update with longer/more specific site name if not "Unknown"
                    if existing != "Unknown":
                        self.serial_site_mapping[serial_number] = site_name
    
    def _get_site_name(self, serial_number: str, fallback_site: str) -> str:
        """Get site name for a serial number from mapping, with fallback
        
        Args:
            serial_number: Serial number to look up
            fallback_site: Fallback site name from filename if not in mapping
            
        Returns:
            Mapped site name or fallback
        """
        return self.serial_site_mapping.get(serial_number, fallback_site)
    
    def _save_processed_files(self, force: bool = False):
        """Save list of processed files to tracking file
        
        Args:
            force: If True, save immediately. Otherwise save based on batch size or time.
        """
        try:
            with self._lock:
                # If no pending files, skip
                if not self._pending_processed and not force:
                    return
                
                # Add pending files to main set
                if self._pending_processed:
                    self.processed_files.update(self._pending_processed)
                
                # Calculate time since last save
                time_since_save = time.time() - self._last_save_time
                
                # Save if:
                # 1. Forced (end of cycle, shutdown)
                # 2. Batch is full
                # 3. Auto-save interval exceeded (safety mechanism)
                should_save = (
                    force or 
                    len(self._pending_processed) >= self.batch_size or
                    time_since_save >= self._auto_save_interval
                )
                
                if should_save:
                    # Write to temp file first, then rename (atomic operation)
                    temp_file = self.local_tracking_file + '.tmp'
                    with open(temp_file, 'w') as f:
                        json.dump({
                            'processed_files': sorted(list(self.processed_files)),
                            'last_updated': datetime.now().isoformat(),
                            'total_processed': len(self.processed_files)
                        }, f, indent=2)
                    
                    # Atomic rename - ensures file is never corrupted
                    import os
                    if os.path.exists(self.local_tracking_file):
                        os.replace(temp_file, self.local_tracking_file)
                    else:
                        os.rename(temp_file, self.local_tracking_file)
                    
                    logger.info(f"✓ Saved progress: {len(self.processed_files)} total files processed")
                    self._pending_processed.clear()
                    self._last_save_time = time.time()
        except Exception as e:
            logger.error(f"Could not save tracking file: {e}")
    
    @retry_on_failure(max_retries=DEFAULT_MAX_RETRIES)
    def _connect_to_ftp(self) -> FTP:
        """Connect to FTP server with timeout and retry using robust connection"""
        try:
            # Validate FTP credentials are not None
            if not self.ftp_host or not self.ftp_username or not self.ftp_password:
                raise ValueError("FTP credentials (host, username, password) are required for FTP operations")
            
            ftp = create_robust_ftp_connection(
                self.ftp_host, 
                self.ftp_port, 
                self.ftp_username, 
                self.ftp_password, 
                timeout=self.ftp_timeout
            )
            logger.debug(f"Connected to FTP server: {self.ftp_host}")
            return ftp
        except Exception as e:
            logger.error(f"Failed to connect to FTP: {e}")
            raise
    
    def _parse_filename(self, filename: str) -> Optional[Dict]:
        """
        Parse XML filename to extract metadata
        
        Example: A20251227.0000--600-0005--600_2C7AF4.00103000345
        
        Returns:
            dict with serial_number, site_name, date_str, start_time
        """
        try:
            # Remove .xml extension and 'A' prefix
            name = filename.replace('.xml', '').replace('A', '', 1)
            
            # Split by underscore to separate parts
            parts = name.split('_')
            
            if len(parts) < 2:
                logger.warning(f"Cannot parse filename: {filename}")
                return None
            
            # Extract date and times from first part (handle both formats)
            # Format 1: 20251227.0000--600-0005--600
            # Format 2: 20260104.1140+0600-1145+0600  
            date_time_part = parts[0]
            
            # Extract serial number from last part: 2C7AF4.00103000345
            serial_part = parts[-1]
            serial_number = serial_part.split('.')[-1] if '.' in serial_part else None
            
            # Extract site name from the second-to-last part before the dot
            # For: 20260104.1140+0600-1145+0600_2C7AF4.00103000397
            # site_name should be 2C7AF4
            if '.' in serial_part:
                site_name = serial_part.split('.')[0]  # Get 2C7AF4 from 2C7AF4.00103000397
            else:
                # Fallback: use the old logic for other formats
                full_site = '_'.join(parts[:-1]).split('--')[-1] if len(parts) > 1 else None
                site_name = full_site.split('_')[-1] if full_site and '_' in full_site else full_site
            
            # Parse start date and time from the first part
            # Handle both: 20251227.0000 and 20260104.1140+0600-1145+0600
            import re
            date_time_match = re.match(r'(\d{8})\.(\d{4})', date_time_part)
            if not date_time_match:
                logger.warning(f"Cannot extract date/time from filename: {filename}")
                return None
            
            date_str = date_time_match.group(1)  # 20260104
            time_str = date_time_match.group(2)  # 1140
            
            result = {
                'serial_number': serial_number,
                'site_name': site_name,
                'date_str': date_str,
                'start_time': time_str,
                'filename': filename
            }
            
            # Update serial-to-site mapping
            if serial_number and site_name:
                self._update_serial_site_mapping(serial_number, site_name)
            
            return result
        except Exception as e:
            logger.error(f"Error parsing filename {filename}: {e}")
            return None
    
    def _parse_xml_content(self, xml_content: bytes) -> Tuple[Optional[pd.DataFrame], Optional[Dict]]:
        """
        Parse XML content and extract counter data grouped by cellIdentity
        
        Returns:
            Tuple of (DataFrame with counter data, dict with datetime info)
        """
        try:
            root = ET.fromstring(xml_content)
            
            # Define namespace
            ns = {'ns': 'http://www.3gpp.org/ftp/specs/archive/32_series/32.435#measCollec'}
            
            # Extract datetime information
            datetime_info = {}
            
            # Get beginTime from measCollec element
            meas_collec = root.find('.//ns:measCollec', ns)
            if meas_collec is not None:
                begin_time = meas_collec.get('beginTime')
                if begin_time:
                    datetime_info['beginTime'] = begin_time
            
            # Get endTime from granPeriod element
            gran_period = root.find('.//ns:granPeriod', ns)
            if gran_period is not None:
                end_time = gran_period.get('endTime')
                if end_time:
                    datetime_info['endTime'] = end_time
            
            # Find all measInfo sections
            all_data = []
            
            for measInfo in root.findall('.//ns:measInfo', ns):
                # Extract measType elements (column names)
                measTypes = {}
                for measType in measInfo.findall('.//ns:measType', ns):
                    position = measType.get('p')
                    name = measType.text
                    if position and name:
                        measTypes[position] = name
                
                # Extract measValue elements (data rows)
                for measValue in measInfo.findall('.//ns:measValue', ns):
                    row_data = {}
                    
                    # Extract measObjLdn attribute to get cellIdentity
                    # Example: <measValue measObjLdn="CellIdentity=26523429,SctpAssoc=1">
                    ldn = measValue.get('measObjLdn')
                    if ldn:
                        ldn = ldn.strip()
                        row_data['measObjLdn'] = ldn
                        
                        # Try to extract cell identity from CellIdentity=XXXXXX pattern
                        cell_match = re.search(r'CellIdentity\s*=\s*(\d+)', ldn, re.IGNORECASE)
                        if cell_match:
                            row_data['cellIdentity'] = cell_match.group(1)
                        else:
                            # Fallback: try LNCEL pattern
                            cell_match = re.search(r'LNCEL[_-]?(\d+)', ldn, re.IGNORECASE)
                            if cell_match:
                                row_data['cellIdentity'] = cell_match.group(1)
                            else:
                                logger.warning(f"Could not extract cellIdentity from: {ldn}")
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
        Example: 2025-12-27T00:00:00+0600 -> 2025-12-27 06:00
        """
        try:
            # Handle different timezone formats: -06:00, +0600, etc.
            import re
            # Remove timezone patterns: -06:00, +0600, -0600, +06:00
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
        Example: 00103000345_2C7AF4_26523429_2025-12-27_00-00.csv
        """
        try:
            # Handle different timezone formats: -06:00, +0600, etc.
            processed_time = begin_time
            
            # Remove various timezone formats
            import re
            # Remove timezone patterns: -06:00, +0600, -0600, +06:00
            processed_time = re.sub(r'[+-]\d{2}:?\d{2}$', '', processed_time)
            
            # Parse begin time and format as YYYYMMDD_HHMM
            begin_dt = datetime.fromisoformat(processed_time)
            begin_formatted = begin_dt.strftime('%Y%m%d_%H%M')
            
            # Create base filename: {serial}_{site}_{cellIdentity}_{begin_datetime}.csv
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
            logger.error(f"Failed parsing begin_time: {begin_time}")
            # Fallback filename with timestamp and hash
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            fallback_hash = content_hash[:8] if content_hash else 'fallback'
            return f"{serial_number}_{site_name}_{cell_identity}_{timestamp}_{fallback_hash}.csv"
    
    def _process_single_file(self, xml_filename: str) -> bool:
        """
        Process a single XML file from FTP: download, parse, create CSV, upload
        Each call creates its own FTP connection for parallel processing.
        
        Returns:
            True if successful, False otherwise
        """
        ftp = None
        try:
            logger.debug(f"Processing FTP file: {xml_filename}")
            
            # Create dedicated FTP connection for this file
            ftp = self._connect_to_ftp()
            ftp.cwd(self.ftp_source_directory)
            
            # Parse filename to extract metadata
            file_info = self._parse_filename(xml_filename)
            if not file_info:
                logger.warning(f"Skipping file with invalid name format: {xml_filename}")
                return False
            
            serial_number = file_info['serial_number']
            # Use mapped site name (most common/recent) instead of filename-based
            site_name = self._get_site_name(serial_number, file_info['site_name'])
            
            # Download XML file from FTP
            xml_data = io.BytesIO()
            ftp.retrbinary(f'RETR {xml_filename}', xml_data.write)
            xml_data.seek(0)
            xml_content = xml_data.read()
            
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
            
            # Create one CSV file per row (per measObjLdn)
            begin_time = datetime_info.get('beginTime', '') if datetime_info else ''
            end_time = datetime_info.get('endTime', '') if datetime_info else ''
            
            csv_files_created = 0
            
            # Iterate through each row in the DataFrame
            for idx, row in df.iterrows():
                cell_identity = row.get('cellIdentity', 'unknown')
                
                # Generate content for this specific row to detect duplicates
                row_df = pd.DataFrame([row])
                # Remove metadata columns (they're in the filename)
                row_df = row_df.drop(columns=['measObjLdn', 'cellIdentity', 'serial_number', 'site_name', 'beginTime', 'endTime'], errors='ignore')
                
                # Generate CSV content with consistent formatting
                csv_content = row_df.to_csv(index=False, lineterminator='\n')
                
                # Generate content hash for collision detection
                content_hash = generate_content_hash(csv_content)
                
                # Create CSV filename with potential hash suffix for uniqueness
                csv_filename = self._create_csv_filename(
                    serial_number,
                    site_name,
                    begin_time,
                    end_time,
                    cell_identity,
                    content_hash if len(csv_content) < 1000 else None  # Only add hash for small files
                )
                
                # Upload CSV to FTP server with duplicate detection
                self._upload_csv_to_ftp_safe(ftp, csv_filename, csv_content)
                csv_files_created += 1
            
            logger.debug(f"Successfully processed {xml_filename} -> Created {csv_files_created} CSV files")
            return True
            
        except Exception as e:
            logger.error(f"Error processing file {xml_filename}: {e}")
            return False
        finally:
            if ftp:
                try:
                    ftp.quit()
                except:
                    pass
    
    @retry_on_failure(max_retries=5, delay=2, backoff_multiplier=1.5)
    def _upload_csv_to_ftp_safe(self, ftp: FTP, csv_filename: str, csv_content: str):
        """Upload CSV file to FTP server with collision detection and content verification"""
        
        # Check circuit breaker
        if should_skip_ftp_operations():
            raise Exception("FTP circuit breaker is OPEN - too many recent failures")
        
        try:
            # Check if connection is alive, reconnect if needed
            if not is_ftp_connection_alive(ftp):
                logger.warning("FTP connection lost, attempting to reconnect...")
                ftp = self._connect_to_ftp()
                
            # Get lock for this specific CSV filename to prevent concurrent creation
            csv_lock = get_csv_creation_lock(csv_filename)
            
            with csv_lock:
                # Navigate to output directory
                try:
                    ftp.cwd(self.ftp_output_directory)
                except:
                    # Create directory if it doesn't exist
                    logger.info(f"Creating output directory: {self.ftp_output_directory}")
                    self._create_ftp_directory(ftp, self.ftp_output_directory)
                    ftp.cwd(self.ftp_output_directory)
                
                # Check if file already exists and compare content if it does
                existing_files = ftp.nlst()
                if csv_filename in existing_files:
                    logger.info(f"CSV file {csv_filename} already exists, checking for content differences")
                    
                    # Download existing file to compare
                    try:
                        existing_buffer = io.BytesIO()
                        ftp.retrbinary(f'RETR {csv_filename}', existing_buffer.write)
                        existing_buffer.seek(0)
                        existing_content = existing_buffer.read().decode('utf-8')
                        
                        # Compare content hashes
                        existing_hash = generate_content_hash(existing_content)
                        new_hash = generate_content_hash(csv_content)
                        
                        if existing_hash == new_hash:
                            logger.info(f"CSV file {csv_filename} has identical content, skipping upload")
                            ftp.cwd(self.ftp_source_directory)
                            cleanup_csv_creation_lock(csv_filename)
                            return
                        else:
                            # Content differs - create new filename with hash suffix
                            logger.warning(f"CSV file {csv_filename} exists with different content, creating unique version")
                            name_part = csv_filename.rsplit('.', 1)[0]
                            extension = csv_filename.rsplit('.', 1)[1]
                            csv_filename = f"{name_part}_v{new_hash}.{extension}"
                            logger.info(f"New filename: {csv_filename}")
                            
                    except Exception as e:
                        logger.warning(f"Could not check existing file {csv_filename}: {e}")
                        # Continue with original filename if we can't check
                
                # Upload CSV file with atomic-like operation
                temp_filename = f"temp_{int(time.time())}_{csv_filename}"
                
                # Upload to temporary name first
                csv_bytes = csv_content.encode('utf-8')
                csv_buffer = io.BytesIO(csv_bytes)
                ftp.storbinary(f'STOR {temp_filename}', csv_buffer)
                
                # Verify upload integrity
                verify_buffer = io.BytesIO()
                ftp.retrbinary(f'RETR {temp_filename}', verify_buffer.write)
                verify_buffer.seek(0)
                uploaded_content = verify_buffer.read().decode('utf-8')
                
                # Compare normalized content hashes
                uploaded_hash = generate_content_hash(uploaded_content)
                expected_hash = generate_content_hash(csv_content)
                
                if uploaded_hash != expected_hash:
                    logger.error(f"Upload verification failed for {csv_filename} - content mismatch")
                    logger.error(f"Expected hash: {expected_hash}, Got hash: {uploaded_hash}")
                    logger.error(f"Original length: {len(csv_content)}, Uploaded length: {len(uploaded_content)}")
                    try:
                        ftp.delete(temp_filename)
                    except:
                        pass
                    raise Exception("Upload verification failed")
                
                # Rename temp file to final name (atomic on most FTP servers)
                ftp.rename(temp_filename, csv_filename)
                
                logger.info(f"Uploaded CSV: {csv_filename} (verified, {len(csv_content)} bytes)")
                
                # Return to source directory
                ftp.cwd(self.ftp_source_directory)
                
                # Clean up the lock
                cleanup_csv_creation_lock(csv_filename)
                
                # Record success for circuit breaker
                record_ftp_success()
                
        except Exception as e:
            logger.error(f"Error uploading CSV {csv_filename}: {e}")
            
            # Check if this is a network error for failure tracking
            error_str = str(e).lower()
            is_network_error = any(error_code in error_str for error_code in ['10053', '10054', '10060', '10061', 'connection', 'timeout', 'network'])
            if is_network_error:
                record_ftp_failure()
            
            cleanup_csv_creation_lock(csv_filename)
            raise
    
    def _create_ftp_directory(self, ftp: FTP, directory: str):
        """Create directory on FTP server (with parent directories if needed)"""
        try:
            parts = directory.strip('/').split('/')
            current_path = ''
            
            for part in parts:
                current_path += '/' + part
                try:
                    ftp.mkd(current_path)
                except:
                    # Directory might already exist
                    pass
        except Exception as e:
            logger.warning(f"Could not create directory {directory}: {e}")

    def _list_ftp_files_chunked(self, ftp: FTP, chunk_size: int = 10000) -> List[str]:
        """List FTP files in chunks to avoid memory issues with large directories"""
        try:
            import psutil
            process = psutil.Process()
            initial_memory = process.memory_info().rss / 1024 / 1024  # MB
            
            # Skip STAT command for large directories (can cause timeouts)
            
            # Get all files (this is unavoidable with standard FTP)
            logger.info("Listing files from FTP server...")
            all_files = ftp.nlst()
            xml_files = [f for f in all_files if f.lower().endswith('.xml')]
            
            current_memory = process.memory_info().rss / 1024 / 1024  # MB
            memory_used = current_memory - initial_memory
            
            logger.info(f"Listed {len(xml_files)} XML files (Memory used: {memory_used:.1f} MB)")
            
            # If memory usage is high, warn about potential issues
            if memory_used > 500:  # More than 500MB for file listing
                logger.warning(f"High memory usage for file listing: {memory_used:.1f} MB")
                logger.warning("Consider using smaller FTP directories or chunked processing")
            
            return xml_files
            
        except ImportError:
            logger.warning("psutil not available for memory monitoring")
            # Fallback to normal listing
            all_files = ftp.nlst()
            xml_files = [f for f in all_files if f.lower().endswith('.xml')]
            logger.info(f"Listed {len(xml_files)} XML files")
            return xml_files
        except Exception as e:
            logger.error(f"Error listing FTP files: {e}")
            return []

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
            
            # Log batch progress with memory usage
            try:
                import psutil
                process = psutil.Process()
                memory_mb = process.memory_info().rss / 1024 / 1024
                logger.info(f"Batch {batch_num} complete: {batch_processed} processed, {batch_failed} failed (Memory: {memory_mb:.1f} MB)")
            except ImportError:
                logger.info(f"Batch {batch_num} complete: {batch_processed} processed, {batch_failed} failed")
        
        return processed_count, failed_count

    def _process_file_batch(self, batch_files: List[str]) -> Tuple[int, int]:
        """Process a batch of files with parallel processing"""
        processed_count = 0
        failed_count = 0
        start_time = time.time()
        
        # Pre-mark only unprocessed files as pending to prevent duplicate processing
        files_to_process = []
        with self._lock:
            for filename in batch_files:
                if self._should_process_file_unlocked(filename):
                    self._pending_processed.add(filename)
                    files_to_process.append(filename)
                else:
                    logger.debug(f"Skipping already processed/pending file: {filename}")
        
        batch_files = files_to_process
        if not batch_files:
            logger.debug("No new files to process in this batch")
            return 0, 0
        
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            # Submit files for processing
            if self.use_ftp_mode:
                future_to_file = {executor.submit(self._process_single_file, filename): filename 
                                  for filename in batch_files}
            else:
                future_to_file = {executor.submit(self._process_single_file_local, filename): filename 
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
                            processed_count += 1
                            logger.debug(f"Successfully processed and marked: {filename}")
                        else:
                            # Remove from pending if processing failed
                            self._pending_processed.discard(filename)
                            failed_count += 1
                            logger.debug(f"Failed to process, not marking as processed: {filename}")
                        
                except Exception as e:
                    logger.error(f"Error processing {filename}: {e}")
                    
                    # Check if this is a network error that might affect other files
                    is_network_error = any(error_code in str(e) for error_code in ['10053', '10054', '10060', '10061', 'Connection', 'timeout'])
                    if is_network_error:
                        logger.warning(f"Network error detected: {str(e)}. This may affect other files in this batch.")
                        # Add a small delay to let network issues settle
                        time.sleep(1)
                    
                    failed_count += 1
                    # Remove from pending if processing failed
                    with self._lock:
                        self._pending_processed.discard(filename)
        
        elapsed = time.time() - start_time
        rate = processed_count / elapsed if elapsed > 0 else 0
        logger.info(f"Batch processing rate: {rate:.1f} files/sec")
        
        return processed_count, failed_count
    
    def _mark_file_processed(self, filename: str):
        """Mark a file as successfully processed with thread safety and duplicate prevention"""
        with _processed_xml_lock:
            if filename not in self.processed_files:
                # Remove from pending and add to processed
                self._pending_processed.discard(filename)
                self.processed_files.add(filename)
                logger.debug(f"Marked {filename} as successfully processed")
            else:
                logger.warning(f"File {filename} already marked as processed - potential duplicate processing attempt")
    
    def _should_process_file(self, filename: str) -> bool:
        """Check if a file should be processed (not already processed or pending)"""
        with self._lock:
            return filename not in self.processed_files and filename not in self._pending_processed
    
    def _should_process_file_unlocked(self, filename: str) -> bool:
        """Check if a file should be processed (assumes lock is already held)"""
        return filename not in self.processed_files and filename not in self._pending_processed
    
    def _add_file_lock_protection(self):
        """Add additional protection against multiple instances"""
        import os
        
        try:
            # Create a lock file to prevent multiple instances
            lock_file_path = f"{self.local_tracking_file}.lock"
            self._instance_lock = open(lock_file_path, 'w')
            
            if os.name != 'nt':  # Unix/Linux
                try:
                    import fcntl
                    fcntl.flock(self._instance_lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    logger.info("Unix file lock acquired successfully")
                except ImportError:
                    logger.warning("fcntl not available - file locking disabled")
            else:  # Windows
                # On Windows, just check if file exists and is recent
                if os.path.exists(lock_file_path):
                    try:
                        stat = os.stat(lock_file_path)
                        # If lock file is older than 5 minutes, consider it stale
                        if (time.time() - stat.st_mtime) < 300:
                            raise IOError("Recent lock file found")
                        else:
                            logger.info("Removing stale lock file")
                            os.unlink(lock_file_path)
                            self._instance_lock = open(lock_file_path, 'w')
                    except OSError:
                        pass
                logger.info("Windows instance check completed")
            
            self._instance_lock.write(f"PID: {os.getpid()}\nStarted: {time.time()}\n")
            self._instance_lock.flush()
            logger.info("Instance lock protection activated")
            
        except (IOError, OSError) as e:
            logger.error(f"Another instance may be running: {e}")
            if hasattr(self, '_instance_lock'):
                try:
                    self._instance_lock.close()
                except:
                    pass
            raise RuntimeError("Another file watcher instance is already running")
    
    def _list_local_xml_files(self) -> List[str]:
        """List all XML files in local folder"""
        try:
            if not self.folder_source_path:
                raise ValueError("folder_source_path is required for local file listing")
            
            folder_path = Path(self.folder_source_path)
            xml_files = [f.name for f in folder_path.glob('*.xml')]
            return xml_files
        except Exception as e:
            logger.error(f"Error listing local files: {e}")
            return []
    
    def _process_single_file_local(self, xml_filename: str) -> bool:
        """
        Process a single XML file from local folder: read, parse, create CSV, save locally
        
        Returns:
            True if successful, False otherwise
        """
        try:
            logger.debug(f"Processing local file: {xml_filename}")
            
            # Validate folder paths are not None
            if not self.folder_source_path or not self.folder_output_path:
                raise ValueError("folder_source_path and folder_output_path are required for local processing")
            
            # Read XML file from local folder
            xml_path = Path(self.folder_source_path) / xml_filename
            with open(xml_path, 'rb') as f:
                xml_content = f.read()
            
            if len(xml_content) == 0:
                logger.warning(f"Empty file: {xml_filename}")
                return False
            
            # Parse filename to extract metadata
            file_info = self._parse_filename(xml_filename)
            if not file_info:
                logger.warning(f"Skipping file with invalid name format: {xml_filename}")
                return False
            
            serial_number = file_info['serial_number']
            # Use mapped site name (most common/recent) instead of filename-based
            site_name = self._get_site_name(serial_number, file_info['site_name'])
            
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
            
            # Create one CSV file per row (per measObjLdn)
            begin_time = datetime_info.get('beginTime', '') if datetime_info else ''
            end_time = datetime_info.get('endTime', '') if datetime_info else ''
            
            csv_files_created = 0
            
            # Iterate through each row in the DataFrame
            for idx, row in df.iterrows():
                cell_identity = row.get('cellIdentity', 'unknown')
                
                # Convert single row to CSV and generate content hash
                row_df = pd.DataFrame([row])
                # Remove metadata columns (they're in the filename)
                row_df = row_df.drop(columns=['measObjLdn', 'cellIdentity', 'serial_number', 'site_name', 'beginTime', 'endTime'], errors='ignore')
                
                # Generate CSV content with consistent formatting
                csv_content = row_df.to_csv(index=False, lineterminator='\n')
                content_hash = generate_content_hash(csv_content)
                
                # Create CSV filename with potential collision handling
                csv_filename = self._create_csv_filename(
                    serial_number,
                    site_name,
                    begin_time,
                    end_time,
                    cell_identity
                )
                
                # Use file-level locking to prevent concurrent creation of same CSV
                csv_lock = get_csv_creation_lock(csv_filename)
                
                with csv_lock:
                    csv_path = Path(self.folder_output_path) / csv_filename
                    
                    # Check if file already exists and compare content
                    if csv_path.exists():
                        try:
                            with open(csv_path, 'r', encoding='utf-8') as f:
                                existing_content = f.read()
                            existing_hash = generate_content_hash(existing_content)
                            
                            if existing_hash == content_hash:
                                logger.debug(f"CSV file {csv_filename} already exists with identical content, skipping")
                                cleanup_csv_creation_lock(csv_filename)
                                continue
                            else:
                                # Content differs - create unique filename
                                logger.warning(f"CSV file {csv_filename} exists with different content, creating unique version")
                                name_part = csv_filename.rsplit('.', 1)[0]
                                extension = csv_filename.rsplit('.', 1)[1]
                                csv_filename = f"{name_part}_v{content_hash}.{extension}"
                                csv_path = Path(self.folder_output_path) / csv_filename
                                logger.info(f"New filename: {csv_filename}")
                        except Exception as e:
                            logger.warning(f"Could not check existing file {csv_filename}: {e}")
                    
                    # Atomic write: write to temp file then rename
                    temp_path = csv_path.with_suffix('.tmp')
                    try:
                        # Write with explicit encoding and ensure content is flushed
                        with open(temp_path, 'w', encoding='utf-8', newline='') as f:
                            f.write(csv_content)
                            f.flush()  # Ensure content is written to disk
                            os.fsync(f.fileno())  # Force OS to write to disk
                        
                        # Small delay to ensure file system consistency
                        time.sleep(0.1)
                        
                        # Verify written content with same encoding
                        with open(temp_path, 'r', encoding='utf-8', newline='') as f:
                            written_content = f.read()
                        
                        # Compare normalized content hashes
                        written_hash = generate_content_hash(written_content)
                        expected_hash = generate_content_hash(csv_content)
                        
                        if written_hash != expected_hash:
                            logger.error(f"File write verification failed for {csv_filename}")
                            logger.error(f"Expected hash: {expected_hash}, Got hash: {written_hash}")
                            logger.error(f"Original length: {len(csv_content)}, Written length: {len(written_content)}")
                            # Log first few characters for debugging
                            logger.error(f"Original start: {repr(csv_content[:100])}")
                            logger.error(f"Written start: {repr(written_content[:100])}")
                            temp_path.unlink()
                            cleanup_csv_creation_lock(csv_filename)
                            continue
                        
                        # Atomic rename
                        temp_path.rename(csv_path)
                        logger.debug(f"Created CSV: {csv_filename} (verified, {len(csv_content)} bytes)")
                        
                    except Exception as e:
                        logger.error(f"Error writing CSV file {csv_filename}: {e}")
                        # Log additional debugging information for verification failures
                        if "verification failed" in str(e).lower():
                            logger.error(f"Verification failure details - CSV content preview: {repr(csv_content[:200])}")
                            logger.error(f"File system: {temp_path.parent.stat() if temp_path.parent.exists() else 'parent missing'}")
                        
                        if temp_path.exists():
                            try:
                                # Log temp file size for debugging
                                temp_size = temp_path.stat().st_size
                                logger.error(f"Temp file size before cleanup: {temp_size} bytes")
                                temp_path.unlink()
                            except Exception as cleanup_error:
                                logger.error(f"Error cleaning up temp file: {cleanup_error}")
                        cleanup_csv_creation_lock(csv_filename)
                        continue
                    
                    cleanup_csv_creation_lock(csv_filename)
                    csv_files_created += 1
            
            logger.debug(f"Successfully processed {xml_filename} -> Created {csv_files_created} CSV files")
            return True
            
        except Exception as e:
            logger.error(f"Error processing file {xml_filename}: {e}")
            return False
    
    def _scan_and_process_files(self):
        """Scan FTP server or local folder for new XML files and process them in parallel"""
        
        if self.use_ftp_mode:
            self._scan_and_process_ftp_files()
        else:
            self._scan_and_process_local_files()
    
    def _scan_and_process_local_files(self):
        """Scan local folder for new XML files and process them in parallel with batch processing"""
        try:
            # List all XML files in local folder
            xml_files = self._list_local_xml_files()
            
            if not xml_files:
                logger.info("No XML files found in local folder")
                return
            
            logger.info(f"Found {len(xml_files)} XML files in local folder")
            
            # Filter out already processed files (thread-safe)
            with self._lock:
                new_files = [f for f in xml_files if self._should_process_file_unlocked(f)]
            
            if not new_files:
                logger.info("No new files to process")
                return
            
            total_files = len(new_files)
            logger.info(f"Found {total_files} new files to process")
            
            # Process files in batches for better memory management
            batch_size = min(self.batch_size * 10, 1000)  # Larger batches for efficiency
            processed_count, failed_count = self._process_files_in_batches(new_files, batch_size)
            
            # Save serial-site mapping
            self._save_serial_site_mapping()
            
            # Final progress report
            logger.info(f"✓ Local Processing complete: {processed_count} successful, {failed_count} failed")
            logger.info(f"✓ Total files tracked: {len(self.processed_files)}")
            
            # Memory cleanup
            import gc
            gc.collect()
            
        except Exception as e:
            logger.error(f"Error in local scan and process: {e}")
            logger.error(traceback.format_exc())
    
    def _scan_and_process_ftp_files(self):
        """Scan FTP server for new XML files and process them in parallel with chunked processing"""
        ftp = None
        try:
            # Connect to FTP to get file list
            ftp = self._connect_to_ftp()
            
            # Navigate to source directory
            try:
                ftp.cwd(self.ftp_source_directory)
            except Exception as e:
                logger.error(f"Cannot access directory {self.ftp_source_directory}: {e}")
                return
            
            # List XML files using chunked method for large directories
            logger.info("Scanning FTP directory for XML files...")
            xml_files = self._list_ftp_files_chunked(ftp)
            
            if not xml_files:
                logger.info("No XML files found in FTP directory")
                return
            
            logger.info(f"Found {len(xml_files)} XML files in FTP directory")
            
            # Filter out already processed files (thread-safe)
            with self._lock:
                new_files = [f for f in xml_files if self._should_process_file_unlocked(f)]
            
            if not new_files:
                logger.info("No new files to process")
                return
            
            total_files = len(new_files)
            logger.info(f"Found {total_files} new files to process")
            
            # Close the listing connection
            ftp.quit()
            ftp = None
            
            # Process files in batches for better memory management
            batch_size = min(self.batch_size * 10, 1000)  # Larger batches for efficiency
            processed_count, failed_count = self._process_files_in_batches(new_files, batch_size)
            
            # Save serial-site mapping
            self._save_serial_site_mapping()
            
            # Final progress report
            logger.info(f"✓ FTP Processing complete: {processed_count} successful, {failed_count} failed")
            logger.info(f"✓ Total files tracked: {len(self.processed_files)}")
            
            # Memory cleanup
            import gc
            gc.collect()
            
        except Exception as e:
            logger.error(f"Error in FTP scan and process: {e}")
            logger.error(traceback.format_exc())
        finally:
            if ftp:
                try:
                    ftp.quit()
                except:
                    pass
    
    def _watch_loop(self):
        """Main watch loop - runs in background thread"""
        logger.info("File watcher started")
        
        # Wait until scheduled start time (if specified)
        self._wait_until_start_time()
        
        # Check if stop was requested during wait
        if self._stop_event.is_set():
            logger.info("File watcher stopped before monitoring began")
            return
        
        logger.info("Starting file monitoring loop")
        
        while not self._stop_event.is_set():
            try:
                self._scan_and_process_files()
            except Exception as e:
                logger.error(f"Error in watch loop: {e}")
            
            # Wait for next polling interval or until stop event
            self._stop_event.wait(self.polling_interval)
        
        logger.info("File watcher stopped")
    
    def start(self):
        """Start the file watcher in a background thread"""
        if self._thread and self._thread.is_alive():
            logger.warning("File watcher is already running")
            return
        
        # Add instance lock protection
        try:
            self._add_file_lock_protection()
        except RuntimeError as e:
            logger.error(str(e))
            return
        
        self._stop_event.clear()
        self._thread = Thread(target=self._watch_loop, daemon=False)  # Non-daemon for graceful shutdown
        self._thread.start()
        logger.info("File watcher thread started")
    
    def stop(self):
        """Stop the file watcher"""
        logger.info("Stopping file watcher...")
        self._stop_event.set()
        
        if self._thread:
            self._thread.join(timeout=30)
        
        # Save any pending progress
        self._save_processed_files(force=True)
        
        # Release instance lock
        if hasattr(self, '_instance_lock'):
            try:
                self._instance_lock.close()
                import os
                lock_file_path = f"{self.local_tracking_file}.lock"
                if os.path.exists(lock_file_path):
                    os.unlink(lock_file_path)
                logger.info("Instance lock released")
            except Exception as e:
                logger.warning(f"Error releasing instance lock: {e}")
        
        logger.info("File watcher stopped")
    
    def run_once(self):
        """Run a single scan and process cycle (useful for testing)"""
        logger.info("Running single scan and process cycle")
        self._scan_and_process_files()


# Example usage
if __name__ == "__main__":
    # Configuration
    FTP_HOST = "your-ftp-server.com"
    FTP_USERNAME = "your-username"
    FTP_PASSWORD = "your-password"
    FTP_PORT = 21
    FTP_SOURCE_DIR = "/xml_files"
    FTP_OUTPUT_DIR = "/csv_files"
    TRACKING_FILE = "processed_files.json"
    POLLING_INTERVAL = 60  # seconds
    
    # Create watcher instance
    watcher = XMLFileWatcher(
        ftp_host=FTP_HOST,
        ftp_username=FTP_USERNAME,
        ftp_password=FTP_PASSWORD,
        ftp_port=FTP_PORT,
        ftp_source_directory=FTP_SOURCE_DIR,
        ftp_output_directory=FTP_OUTPUT_DIR,
        local_tracking_file=TRACKING_FILE,
        polling_interval=POLLING_INTERVAL,
        max_workers=10,  # Process 10 files concurrently
        batch_size=100   # Save progress every 100 files
    )
    
    try:
        # Option 1: Run once (for testing)
        # watcher.run_once()
        
        # Option 2: Run continuously
        watcher.start()
        
        # Keep main thread alive
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Received keyboard interrupt")
        watcher.stop()
