import os
import pandas as pd
from pathlib import Path
from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from ftplib import FTP
import io
import logging
from logging.handlers import RotatingFileHandler
from dotenv import load_dotenv
from concurrent.futures import ThreadPoolExecutor, as_completed
import time
from functools import wraps
import hashlib
import json
import shutil
from typing import Optional, Dict, List, Tuple
import sys
import platform
import signal
import threading
from dataclasses import dataclass
from enum import Enum

# Load environment variables from .env file
load_dotenv()

# Production-grade configuration validation
class ConfigValidationError(Exception):
    """Raised when configuration validation fails"""
    pass

class SystemState(Enum):
    """System state for graceful shutdown management"""
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    ERROR = "error"

@dataclass
class CircuitBreakerState:
    """Circuit breaker for external dependencies"""
    failure_count: int = 0
    last_failure_time: Optional[datetime] = None
    state: str = "closed"  # closed, open, half_open
    failure_threshold: int = 5
    recovery_timeout: int = 60  # seconds

# Global system state and shutdown event
system_state = SystemState.STARTING
shutdown_event = threading.Event()
ftp_circuit_breaker = CircuitBreakerState()

def validate_configuration() -> Dict[str, any]:
    """Validate all required configuration parameters at startup"""
    config = {}
    errors = []
    warnings = []
    
    # Check USE_FTP_MODE flag
    use_ftp_mode_env = get_env('USE_FTP_MODE', 'false').lower().strip()
    use_ftp = use_ftp_mode_env in ('true', '1', 'yes', 'on')
    config['use_ftp_mode'] = use_ftp
    
    if use_ftp:
        # Validate FTP configuration
        required_ftp_params = {
            'FTP_HOST': get_env('FTP_HOST'),
            'FTP_USERNAME': get_env('FTP_USERNAME'), 
            'FTP_PASSWORD': get_env('FTP_PASSWORD'),
            'FTP_OUTPUT_DIR': get_env('FTP_OUTPUT_DIR'),
            'FTP_MERGE_OUTPUT_DIR': get_env('FTP_MERGE_OUTPUT_DIR')
        }
        
        for param, value in required_ftp_params.items():
            if not value:
                errors.append(f"FTP mode requires {param}")
            config[param.lower()] = value
        
        # Optional FTP parameters with defaults
        config['ftp_port'] = int(get_env('FTP_PORT', '21'))
        config['ftp_timeout'] = int(get_env('FTP_TIMEOUT', '30'))
    else:
        # Validate local configuration
        required_local_params = {
            'FOLDER_OUTPUT_PATH': get_env('FOLDER_OUTPUT_PATH'),
            'MERGE_OUTPUT_PATH': get_env('MERGE_OUTPUT_PATH')
        }
        
        for param, value in required_local_params.items():
            if not value:
                errors.append(f"Local mode requires {param}")
            elif param == 'FOLDER_OUTPUT_PATH' and not Path(value).exists():
                errors.append(f"FOLDER_OUTPUT_PATH does not exist: {value}")
            config[param.lower()] = value
    
    # Validate numeric parameters
    numeric_params = {
        'MERGE_MAX_WORKERS': (1, 50, 5),
        'MEMORY_LIMIT_MB': (512, 32768, 2048),
        'FILE_BATCH_SIZE': (100, 10000, 1000),
        'CHUNK_SIZE': (1000, 100000, 10000)
    }
    
    for param, (min_val, max_val, default) in numeric_params.items():
        try:
            value = int(get_env(param, str(default)))
            if not (min_val <= value <= max_val):
                warnings.append(f"{param}={value} outside recommended range [{min_val}-{max_val}]")
            config[param.lower()] = value
        except ValueError:
            errors.append(f"Invalid numeric value for {param}: {get_env(param)}")
    
    # Validate directories exist or can be created
    log_dir = Path(get_env('LOG_DIR', 'logs'))
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        config['log_dir'] = str(log_dir)
    except Exception as e:
        errors.append(f"Cannot create log directory: {e}")
    
    if errors:
        raise ConfigValidationError(f"Configuration validation failed: {'; '.join(errors)}")
    
    if warnings:
        logger.warning(f"Configuration warnings: {'; '.join(warnings)}")
    
    return config


def setup_signal_handlers():
    """Setup graceful shutdown signal handlers for production"""
    def signal_handler(signum, frame):
        global system_state
        signal_name = signal.Signals(signum).name
        logger.info(f"Received {signal_name} signal - initiating graceful shutdown")
        system_state = SystemState.STOPPING
        shutdown_event.set()
    
    # Register signal handlers for graceful shutdown
    signal.signal(signal.SIGINT, signal_handler)   # Ctrl+C
    signal.signal(signal.SIGTERM, signal_handler)  # Termination signal
    
    if platform.system() != 'Windows':
        signal.signal(signal.SIGHUP, signal_handler)  # Hangup signal (Unix only)


def check_circuit_breaker(operation: str) -> bool:
    """Check if operation should proceed based on circuit breaker state"""
    global ftp_circuit_breaker
    
    if ftp_circuit_breaker.state == "open":
        # Check if we should try to recover
        if (datetime.now() - ftp_circuit_breaker.last_failure_time).seconds > ftp_circuit_breaker.recovery_timeout:
            ftp_circuit_breaker.state = "half_open"
            logger.info(f"Circuit breaker for {operation} moving to half-open state")
            return True
        else:
            logger.warning(f"Circuit breaker OPEN - blocking {operation}")
            return False
    
    return True


def record_circuit_breaker_success(operation: str):
    """Record successful operation for circuit breaker"""
    global ftp_circuit_breaker
    
    if ftp_circuit_breaker.state == "half_open":
        ftp_circuit_breaker.state = "closed"
        ftp_circuit_breaker.failure_count = 0
        logger.info(f"Circuit breaker for {operation} closed - service recovered")


def record_circuit_breaker_failure(operation: str, error: Exception):
    """Record failed operation for circuit breaker"""
    global ftp_circuit_breaker
    
    ftp_circuit_breaker.failure_count += 1
    ftp_circuit_breaker.last_failure_time = datetime.now()
    
    if ftp_circuit_breaker.failure_count >= ftp_circuit_breaker.failure_threshold:
        ftp_circuit_breaker.state = "open"
        logger.error(f"Circuit breaker OPENED for {operation} after {ftp_circuit_breaker.failure_count} failures")
        logger.error(f"Last error: {error}")


class ProductionMetrics:
    """Production-grade metrics collection"""
    def __init__(self):
        self.start_time = None
        self.metrics = {
            'files_processed': 0,
            'rows_processed': 0,
            'errors': 0,
            'ftp_operations': 0,
            'memory_peaks': [],
            'processing_times': [],
            'circuit_breaker_trips': 0
        }
        self.lock = threading.Lock()
    
    def record_metric(self, metric: str, value: any):
        with self.lock:
            if metric in ['files_processed', 'rows_processed', 'errors', 'ftp_operations', 'circuit_breaker_trips']:
                self.metrics[metric] += value
            elif metric in ['memory_peaks', 'processing_times']:
                self.metrics[metric].append(value)
    
    def get_summary(self) -> Dict:
        with self.lock:
            summary = self.metrics.copy()
            if self.start_time:
                summary['uptime_seconds'] = (datetime.now() - self.start_time).total_seconds()
            if summary['processing_times']:
                summary['avg_processing_time'] = sum(summary['processing_times']) / len(summary['processing_times'])
            if summary['memory_peaks']:
                summary['peak_memory_mb'] = max(summary['memory_peaks'])
            return summary

# Global metrics instance
production_metrics = ProductionMetrics()


# Helper function to safely get environment variables (handles comments and whitespace)
def get_env(key: str, default: str = '') -> str:
    """Get environment variable and strip comments and whitespace"""
    value = os.getenv(key, default)
    # Remove inline comments (split on # and take first part)
    if '#' in value:
        value = value.split('#')[0]
    return value.strip()

# Setup structured logging with rotation
log_dir = Path(get_env('LOG_DIR', 'logs'))
log_dir.mkdir(parents=True, exist_ok=True)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Console handler
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)
console_formatter = logging.Formatter(
    '%(asctime)s - %(name)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s'
)
console_handler.setFormatter(console_formatter)

# File handler with rotation (10MB per file, keep 5 backups)
file_handler = RotatingFileHandler(
    log_dir / 'daily_merge_scheduler.log',
    maxBytes=10*1024*1024,
    backupCount=5
)
file_handler.setLevel(logging.INFO)
file_formatter = logging.Formatter(
    '%(asctime)s - %(name)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s'
)
file_handler.setFormatter(file_formatter)

logger.addHandler(console_handler)
logger.addHandler(file_handler)

# Configuration
MAX_WORKERS = int(get_env('MERGE_MAX_WORKERS', '5'))  # Configurable thread count
FTP_TIMEOUT = int(get_env('FTP_TIMEOUT', '30'))  # FTP operation timeout in seconds
MAX_RETRIES = int(get_env('MERGE_MAX_RETRIES', '3'))  # Max retry attempts
RETRY_DELAY = int(get_env('MERGE_RETRY_DELAY', '5'))  # Delay between retries in seconds
CHUNK_SIZE = int(get_env('CSV_CHUNK_SIZE', '10000'))  # Rows to process at once
FILE_BATCH_SIZE = int(get_env('FILE_BATCH_SIZE', '1000'))  # Files to process in one batch
MEMORY_LIMIT_MB = int(get_env('MEMORY_LIMIT_MB', '2048'))  # Memory limit for safety checks
ENABLE_DEDUP = get_env('ENABLE_DEDUP', 'true').lower() == 'true'  # Enable duplicate detection
REQUIRED_COLUMNS = ['serial', 'siteId', 'cellId', '_time']  # Required columns for validation
DEDUP_COLUMNS = ['_time', 'serial', 'siteId', 'cellId']  # Columns to identify duplicates
LOCK_TIMEOUT = int(get_env('LOCK_TIMEOUT', '300'))  # Lock timeout in seconds
MERGE_SCHEDULE_HOUR = int(get_env('MERGE_SCHEDULE_HOUR', '2'))  # Hour to run daily merge (0-23)
MERGE_SCHEDULE_MINUTE = int(get_env('MERGE_SCHEDULE_MINUTE', '0'))  # Minute to run daily merge (0-59)

# Metrics tracking
metrics = {
    'total_files_processed': 0,
    'total_rows_processed': 0,
    'total_duplicates_removed': 0,
    'total_errors': 0,
    'start_time': None,
    'end_time': None
}


class FileLock:
    """Context manager for file-based locking to prevent concurrent processing (cross-platform)"""
    def __init__(self, lock_file: str, timeout: int = LOCK_TIMEOUT):
        self.lock_file = Path(lock_file)
        self.timeout = timeout
        self.lock_fd = None
        self.is_windows = platform.system() == 'Windows'
        
    def __enter__(self):
        self.lock_file.parent.mkdir(parents=True, exist_ok=True)
        start_time = time.time()
        
        while True:
            try:
                # Try to create lock file exclusively
                if self.is_windows:
                    # Windows: use exclusive file creation
                    if not self.lock_file.exists():
                        self.lock_fd = open(self.lock_file, 'x')
                        self.lock_fd.write(f"Locked at {datetime.now()}\nPID: {os.getpid()}\n")
                        self.lock_fd.flush()
                        logger.info(f"Acquired lock: {self.lock_file}")
                        return self
                    else:
                        # Check if lock is stale (older than timeout)
                        if self.lock_file.exists():
                            age = time.time() - self.lock_file.stat().st_mtime
                            if age > self.timeout:
                                logger.warning(f"Removing stale lock (age: {age:.0f}s)")
                                self.lock_file.unlink()
                                continue
                else:
                    # Unix: use fcntl
                    import fcntl
                    self.lock_fd = open(self.lock_file, 'w')
                    fcntl.flock(self.lock_fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    self.lock_fd.write(f"Locked at {datetime.now()}\nPID: {os.getpid()}\n")
                    self.lock_fd.flush()
                    logger.info(f"Acquired lock: {self.lock_file}")
                    return self
                    
            except (IOError, OSError, FileExistsError):
                if time.time() - start_time >= self.timeout:
                    raise TimeoutError(f"Could not acquire lock {self.lock_file} within {self.timeout}s")
                logger.warning(f"Waiting for lock: {self.lock_file}")
                time.sleep(1)
                
    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.lock_fd:
            try:
                if not self.is_windows:
                    import fcntl
                    fcntl.flock(self.lock_fd.fileno(), fcntl.LOCK_UN)
                self.lock_fd.close()
                if self.lock_file.exists():
                    self.lock_file.unlink()
                logger.info(f"Released lock: {self.lock_file}")
            except Exception as e:
                logger.error(f"Error releasing lock: {e}")


def retry_on_failure(max_retries=MAX_RETRIES, delay=RETRY_DELAY, backoff_multiplier=2.0):
    """Decorator to retry functions on failure with exponential backoff and connection error detection"""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None
            current_delay = delay
            
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_exception = e
                    
                    # Check if this is a connection error
                    is_connection_error = is_ftp_connection_error(e)
                    
                    if attempt < max_retries - 1:
                        if is_connection_error:
                            logger.warning(f"FTP connection error on attempt {attempt + 1}/{max_retries} for {func.__name__}: {str(e)}. Retrying in {current_delay:.1f}s...")
                        else:
                            logger.warning(f"Attempt {attempt + 1}/{max_retries} failed for {func.__name__}: {str(e)}. Retrying in {current_delay:.1f}s...")
                        
                        time.sleep(current_delay)
                        current_delay *= backoff_multiplier  # Exponential backoff
                    else:
                        logger.error(f"All {max_retries} attempts failed for {func.__name__}: {str(e)}")
                        
            raise last_exception
        return wrapper
    return decorator


def parse_hourly_csv_filename(filename: str) -> dict:
    """
    Parse hourly CSV filename: serial_site_cell_YYYYMMDD_HHMM.csv
    Example: 00103000345_2C7AF4_123_20251227_0000.csv
    Returns: {
        'serial_number': '00103000345',
        'site_number': '2C7AF4',
        'cell_identify': '123',
        'date': '20251227',
        'time': '0000'
    }
    """
    try:
        # Remove 'M_' prefix if exists and .csv extension
        name = filename.replace('.csv', '')
        if name.startswith('M_'):
            name = name[2:]
        
        parts = name.split('_')
        
        if len(parts) < 5:
            return None
        
        return {
            'serial_number': parts[0],
            'site_number': parts[1],
            'cell_identify': parts[2],
            'date': parts[3],
            'time': parts[4]
        }
    except Exception as e:
        logger.error(f"Error parsing filename {filename}: {str(e)}")
        return None


def create_robust_ftp_connection(host: str, port: int, user: str, password: str, timeout: int = None) -> FTP:
    """Create a robust FTP connection with better error handling"""
    try:
        timeout_val = timeout if timeout is not None else FTP_TIMEOUT
        ftp = FTP()
        ftp.connect(host, port, timeout=timeout_val)
        ftp.login(user, password)
        # Set passive mode to handle firewalls better
        ftp.set_pasv(True)
        # Set a shorter timeout for data transfers
        ftp.sock.settimeout(timeout_val)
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


def is_ftp_connection_error(exception: Exception) -> bool:
    """Check if exception is related to FTP connection failure"""
    error_indicators = [
        'timed out',
        'Connection',
        'connection',
        'EOF',
        '10053',  # Windows: connection aborted
        '10054',  # Windows: connection reset
        '10060',  # Windows: connection timeout
        '421',    # FTP: Service not available
        '426',    # FTP: Connection closed
        'socket',
        'broken pipe'
    ]
    error_str = str(exception).lower()
    return any(indicator.lower() in error_str for indicator in error_indicators)


def safe_reconnect_ftp(ftp_config: dict, max_attempts: int = 2) -> Optional[FTP]:
    """Safely reconnect to FTP with attempt limit to prevent infinite loops
    
    Args:
        ftp_config: Dictionary with 'host', 'port', 'user', 'pass' keys
        max_attempts: Maximum reconnection attempts (default 2)
    
    Returns:
        FTP connection or None if failed
    """
    for attempt in range(max_attempts):
        try:
            logger.info(f"FTP reconnection attempt {attempt + 1}/{max_attempts}")
            ftp = create_ftp_connection(
                ftp_config['host'],
                ftp_config['port'],
                ftp_config['user'],
                ftp_config['pass']
            )
            if ftp:
                logger.info(f"FTP reconnection successful on attempt {attempt + 1}")
                return ftp
            else:
                logger.warning(f"FTP reconnection attempt {attempt + 1} returned None")
        except Exception as e:
            logger.error(f"FTP reconnection attempt {attempt + 1} failed: {str(e)}")
            if attempt < max_attempts - 1:
                time.sleep(2 ** attempt)  # Exponential backoff: 1s, 2s
    
    logger.error(f"All {max_attempts} FTP reconnection attempts failed")
    return None


def create_ftp_connection(ftp_host, ftp_port, ftp_user, ftp_pass):
    """Create and return a new FTP connection with timeout, robust connection, and circuit breaker integration"""
    # Check circuit breaker before attempting connection
    if not check_circuit_breaker("FTP_CONNECTION"):
        logger.error("Circuit breaker OPEN - FTP connection blocked")
        return None
    
    try:
        ftp = create_robust_ftp_connection(ftp_host, ftp_port, ftp_user, ftp_pass, FTP_TIMEOUT)
        # Record success for circuit breaker
        record_circuit_breaker_success("FTP_CONNECTION")
        # Track metric
        if 'ftp_reconnections' not in metrics:
            metrics['ftp_reconnections'] = 0
        metrics['ftp_reconnections'] += 1
        return ftp
    except Exception as e:
        logger.error(f"Failed to create FTP connection: {str(e)}")
        # Record failure for circuit breaker
        record_circuit_breaker_failure("FTP_CONNECTION", e)
        return None


@retry_on_failure(max_retries=MAX_RETRIES)
def ftp_download_file(ftp, filename):
    """Download file from FTP with retry logic"""
    from io import BytesIO
    buffer = BytesIO()
    ftp.retrbinary(f'RETR {filename}', buffer.write)
    buffer.seek(0)
    return buffer


@retry_on_failure(max_retries=MAX_RETRIES)
def ftp_upload_file(ftp, filename, data):
    """Upload file to FTP with retry logic"""
    from io import BytesIO
    ftp.storbinary(f'STOR {filename}', BytesIO(data.encode('utf-8')))


@retry_on_failure(max_retries=MAX_RETRIES)
def ftp_rename_file(ftp, old_name, new_name):
    """Rename file on FTP with retry logic"""
    ftp.rename(old_name, new_name)


@retry_on_failure(max_retries=MAX_RETRIES)
def create_ftp_directory_safe(ftp: FTP, directory: str, create_lock: threading.Lock = None):
    """Thread-safe FTP directory creation with duplicate prevention"""
    try:
        if create_lock:
            with create_lock:
                return _create_ftp_directory_atomic(ftp, directory)
        else:
            return _create_ftp_directory_atomic(ftp, directory)
    except Exception as e:
        logger.error(f"Failed to create FTP directory {directory}: {e}")
        raise


def _create_ftp_directory_atomic(ftp: FTP, directory: str):
    """Atomic FTP directory creation with existence check"""
    try:
        # Try to change to directory first (check if exists)
        current_dir = ftp.pwd()
        try:
            ftp.cwd(directory)
            # Directory exists, go back to original
            ftp.cwd(current_dir)
            logger.debug(f"FTP directory already exists: {directory}")
            return True
        except:
            # Directory doesn't exist, create it
            ftp.cwd(current_dir)  # Ensure we're back to original directory
            
        # Create directory path step by step
        parts = directory.strip('/').split('/')
        current_path = ''
        
        for part in parts:
            if not part:  # Skip empty parts
                continue
                
            current_path += '/' + part if current_path else part
            
            try:
                # Try to create directory
                ftp.mkd(current_path)
                logger.info(f"Created FTP directory: {current_path}")
            except Exception as e:
                # Directory might already exist - check if it's accessible
                try:
                    temp_dir = ftp.pwd()
                    ftp.cwd(current_path)
                    ftp.cwd(temp_dir)  # Go back
                    logger.debug(f"FTP directory already exists: {current_path}")
                except:
                    # Real error - can't create or access
                    logger.error(f"Cannot create/access FTP directory {current_path}: {e}")
                    raise
        
        return True
        
    except Exception as e:
        logger.error(f"Error in atomic FTP directory creation: {e}")
        raise


def create_local_directory_safe(directory_path: Path, create_lock: threading.Lock = None) -> bool:
    """Thread-safe local directory creation with duplicate prevention"""
    try:
        if create_lock:
            with create_lock:
                return _create_local_directory_atomic(directory_path)
        else:
            return _create_local_directory_atomic(directory_path)
    except Exception as e:
        logger.error(f"Failed to create local directory {directory_path}: {e}")
        return False


def _create_local_directory_atomic(directory_path: Path) -> bool:
    """Atomic local directory creation with existence check"""
    try:
        if directory_path.exists():
            if directory_path.is_dir():
                logger.debug(f"Local directory already exists: {directory_path}")
                return True
            else:
                logger.error(f"Path exists but is not a directory: {directory_path}")
                return False
        
        # Create directory with parents
        directory_path.mkdir(parents=True, exist_ok=True)
        logger.info(f"Created local directory: {directory_path}")
        return True
        
    except Exception as e:
        logger.error(f"Error creating local directory {directory_path}: {e}")
        return False


# Global locks for thread-safe operations
_ftp_directory_lock = threading.Lock()
_local_directory_lock = threading.Lock()
_file_processing_locks = {}  # Dict to store locks per file
_locks_lock = threading.Lock()  # Lock for the locks dict


def get_file_processing_lock(filename: str) -> threading.Lock:
    """Get or create a processing lock for a specific file to prevent duplicate processing"""
    with _locks_lock:
        if filename not in _file_processing_locks:
            _file_processing_locks[filename] = threading.Lock()
        return _file_processing_locks[filename]


def cleanup_file_processing_lock(filename: str):
    """Clean up processing lock after file is done"""
    with _locks_lock:
        if filename in _file_processing_locks:
            del _file_processing_locks[filename]


def generate_file_checksum(content: str) -> str:
    """Generate checksum for file content to detect duplicates with normalized content"""
    # Normalize content for consistent hashing (handle line endings, whitespace)
    normalized_content = content.strip().replace('\r\n', '\n').replace('\r', '\n')
    return hashlib.sha256(normalized_content.encode('utf-8')).hexdigest()[:16]


def is_duplicate_content(existing_content: str, new_content: str) -> bool:
    """Check if two file contents are identical using checksums"""
    existing_checksum = generate_file_checksum(existing_content)
    new_checksum = generate_file_checksum(new_content)
    return existing_checksum == new_checksum


def validate_dataframe(df: pd.DataFrame, filename: str) -> Tuple[bool, str]:
    """Validate DataFrame structure and data quality"""
    try:
        # Check if DataFrame is empty
        if df.empty:
            return False, f"DataFrame is empty: {filename}"
        
        # Check for required columns
        missing_cols = [col for col in REQUIRED_COLUMNS if col not in df.columns]
        if missing_cols:
            return False, f"Missing required columns {missing_cols} in {filename}"
        
        # Validate _time column
        if '_time' in df.columns:
            df['_time'] = pd.to_datetime(df['_time'], errors='coerce')
            null_times = df['_time'].isna().sum()
            if null_times > 0:
                logger.warning(f"Found {null_times} invalid timestamps in {filename}")
        
        # Check for excessive null values
        null_percentage = (df.isnull().sum() / len(df) * 100).max()
        if null_percentage > 50:
            logger.warning(f"High null percentage ({null_percentage:.1f}%) in {filename}")
        
        return True, "Validation passed"
    except Exception as e:
        return False, f"Validation error: {str(e)}"


def advanced_duplicate_detection(df: pd.DataFrame, existing_df: pd.DataFrame = None, subset: List[str] = None) -> Tuple[pd.DataFrame, int, Dict]:
    """Advanced duplicate detection with detailed reporting and pre-merge filtering"""
    if not ENABLE_DEDUP:
        return df, 0, {'skipped': 'deduplication disabled'}
    
    if subset is None:
        subset = DEDUP_COLUMNS
    
    # Only use columns that exist in the DataFrame
    subset = [col for col in subset if col in df.columns]
    
    if not subset:
        logger.warning("No dedup columns found in DataFrame")
        return df, 0, {'error': 'no_dedup_columns'}
    
    initial_count = len(df)
    duplicate_info = {
        'initial_count': initial_count,
        'internal_duplicates': 0,
        'external_duplicates': 0,
        'final_count': 0
    }
    
    # Step 1: Remove internal duplicates within the new data
    df_internal_dedup = df.drop_duplicates(subset=subset, keep='first')
    internal_duplicates = initial_count - len(df_internal_dedup)
    duplicate_info['internal_duplicates'] = internal_duplicates
    
    if internal_duplicates > 0:
        logger.info(f"Removed {internal_duplicates} internal duplicate rows from new data")
    
    # Step 2: If merging with existing data, remove external duplicates
    external_duplicates = 0
    final_df = df_internal_dedup
    
    if existing_df is not None and len(existing_df) > 0:
        # Normalize data for accurate comparison
        existing_normalized = normalize_dataframe_for_comparison(existing_df, subset)
        new_normalized = normalize_dataframe_for_comparison(df_internal_dedup, subset)
        
        # Create composite keys for fast comparison
        existing_keys = create_composite_keys(existing_normalized, subset)
        new_keys = create_composite_keys(new_normalized, subset)
        
        # Find truly new rows (not in existing data)
        new_mask = ~new_keys.isin(existing_keys)
        final_df = df_internal_dedup[new_mask].copy()
        external_duplicates = len(df_internal_dedup) - len(final_df)
        
        duplicate_info['external_duplicates'] = external_duplicates
        
        if external_duplicates > 0:
            logger.info(f"Filtered {external_duplicates} rows that already exist in merge target")
            
            # Log sample duplicate detection for debugging
            if external_duplicates < 10:
                duplicate_keys = new_keys[~new_mask].unique()[:5]
                logger.debug(f"Sample duplicate keys: {list(duplicate_keys)}")
    
    duplicate_info['final_count'] = len(final_df)
    total_duplicates = internal_duplicates + external_duplicates
    
    # Warn if duplicate rate is suspiciously high
    if total_duplicates > 0:
        duplicate_rate = (total_duplicates / initial_count) * 100
        if duplicate_rate > 50:
            logger.warning(f"High duplicate rate: {duplicate_rate:.1f}% ({total_duplicates}/{initial_count})")
            logger.warning("This might indicate a processing issue or data quality problem")
    
    return final_df, total_duplicates, duplicate_info


def normalize_dataframe_for_comparison(df: pd.DataFrame, subset: List[str]) -> pd.DataFrame:
    """Normalize DataFrame data for accurate duplicate comparison"""
    normalized = df[subset].copy()
    
    for col in subset:
        if col == '_time':
            # Normalize datetime to ISO format string
            normalized[col] = pd.to_datetime(normalized[col], errors='coerce').dt.strftime('%Y-%m-%d %H:%M:%S')
        elif col in ['serial', 'siteId', 'cellId']:
            # Normalize strings: strip whitespace, handle nulls
            normalized[col] = normalized[col].astype(str).str.strip().str.upper()
            # For serial numbers, also handle leading zeros consistently
            if col == 'serial':
                # Remove leading zeros for comparison, but keep original format in data
                normalized[col] = normalized[col].str.lstrip('0').replace('', '0')  # Handle all-zero case
        else:
            # General string normalization
            normalized[col] = normalized[col].astype(str).str.strip()
    
    return normalized


def create_composite_keys(df: pd.DataFrame, subset: List[str]) -> pd.Series:
    """Create composite keys from subset columns for fast duplicate detection"""
    if len(subset) == 1:
        return df[subset[0]]
    else:
        # Use a separator that won't appear in data
        return df[subset].fillna('NULL').agg('|~|'.join, axis=1)


def remove_duplicates(df: pd.DataFrame, subset: List[str] = None) -> Tuple[pd.DataFrame, int]:
    """Legacy wrapper for backward compatibility - now uses advanced detection"""
    result_df, duplicates_removed, _ = advanced_duplicate_detection(df, None, subset)
    return result_df, duplicates_removed


def calculate_checksum(data: str) -> str:
    """Calculate MD5 checksum for data integrity verification"""
    return hashlib.md5(data.encode('utf-8')).hexdigest()


def create_backup(file_path: Path) -> Optional[Path]:
    """Create backup of existing file before overwriting"""
    try:
        if file_path.exists():
            backup_path = file_path.with_suffix(f'.backup_{int(time.time())}')
            shutil.copy2(file_path, backup_path)
            logger.info(f"Created backup: {backup_path}")
            return backup_path
    except Exception as e:
        logger.error(f"Failed to create backup: {e}")
    return None


def process_file_group(group_data):
    """
    Process a single file group - used for multithreading
    For daily: groups by date
    For hourly: groups by date and hour
    Includes validation, deduplication, and transaction safety
    """
    group_key, files, use_ftp, ftp_config, local_config, merge_option, output_subdir = group_data
    
    ftp = None
    result = {
        'success': False,
        'group_key': group_key,
        'processed_files': [],
        'is_merged': False,
        'is_created': False,
        'row_count': 0,
        'duplicates_removed': 0,
        'validation_errors': []
    }
    
    try:
        # Setup FTP connection if needed (each thread gets its own connection)
        if use_ftp:
            ftp = create_ftp_connection(
                ftp_config['host'],
                ftp_config['port'],
                ftp_config['user'],
                ftp_config['pass']
            )
            if not ftp:
                return result
            ftp.cwd(ftp_config['input_dir'])
        else:
            input_path = Path(local_config['input_dir'])
            output_path = Path(local_config['output_dir'])
        
        # Read all hourly files for this group
        hourly_data = []
        
        for file_item in files:
            try:
                if use_ftp:
                    # Check if connection is alive, reconnect if needed
                    if not is_ftp_connection_alive(ftp):
                        logger.warning("FTP connection lost before download, attempting to reconnect...")
                        try:
                            ftp.quit()
                        except:
                            pass
                        ftp = safe_reconnect_ftp(ftp_config)
                        if not ftp:
                            logger.error("Failed to reconnect to FTP server - skipping remaining files")
                            return result
                        try:
                            ftp.cwd(ftp_config['input_dir'])
                        except Exception as cwd_error:
                            logger.error(f"Failed to navigate to input directory after reconnection: {cwd_error}")
                            return result
                    
                    # Download file from FTP
                    filename = file_item
                    # Skip files that start with M_ (already processed) or end with .tmp (temporary)
                    if filename.startswith('M_') or filename.lower().endswith('.tmp'):
                        continue
                    
                    try:
                        buffer = ftp_download_file(ftp, filename)
                    except Exception as download_error:
                        # If download fails due to connection issue, try to reconnect ONCE
                        if is_ftp_connection_error(download_error):
                            logger.warning(f"Connection error during download of {filename}, reconnecting...")
                            try:
                                ftp.quit()
                            except:
                                pass
                            ftp = safe_reconnect_ftp(ftp_config)
                            if not ftp:
                                logger.error(f"Failed to reconnect - skipping {filename}")
                                result['validation_errors'].append(f"{filename}: Reconnection failed")
                                metrics['total_errors'] += 1
                                continue  # Skip this file but continue with others
                            try:
                                ftp.cwd(ftp_config['input_dir'])
                                # Retry download with new connection (ONE retry only)
                                buffer = ftp_download_file(ftp, filename)
                            except Exception as retry_error:
                                logger.error(f"Download retry failed for {filename}: {retry_error}")
                                result['validation_errors'].append(f"{filename}: {str(retry_error)}")
                                metrics['total_errors'] += 1
                                continue  # Skip this file
                        else:
                            logger.error(f"Non-connection error during download of {filename}: {download_error}")
                            result['validation_errors'].append(f"{filename}: {str(download_error)}")
                            metrics['total_errors'] += 1
                            continue  # Skip this file but continue processing
                    
                    df = pd.read_csv(buffer)
                else:
                    # Read from local file system
                    filename = file_item.name
                    # Skip files that start with M_ (already processed) or end with .tmp (temporary)
                    if filename.startswith('M_') or filename.lower().endswith('.tmp'):
                        continue
                    df = pd.read_csv(file_item)
                
                # If _time column doesn't exist, create it from filename
                if '_time' not in df.columns:
                    file_info = parse_hourly_csv_filename(filename)
                    if file_info:
                        # Create datetime from date and time in filename
                        datetime_str = f"{file_info['date']} {file_info['time'][:2]}:{file_info['time'][2:]}"
                        file_datetime = pd.to_datetime(datetime_str, format='%Y%m%d %H:%M')
                        df['_time'] = file_datetime
                
                # Add serial, siteId, cellId columns from filename
                file_info = parse_hourly_csv_filename(filename)
                if file_info:
                    df['serial'] = str(file_info['serial_number'])
                    df['siteId'] = str(file_info['site_number'])
                    df['cellId'] = str(file_info['cell_identify'])
                
                # Validate DataFrame
                is_valid, validation_msg = validate_dataframe(df, filename)
                if not is_valid:
                    logger.error(f"Validation failed for {filename}: {validation_msg}")
                    result['validation_errors'].append(f"{filename}: {validation_msg}")
                    metrics['total_errors'] += 1
                    continue
                
                hourly_data.append(df)
            except Exception as e:
                logger.error(f"Error reading {filename}: {str(e)}")
                result['validation_errors'].append(f"{filename}: {str(e)}")
                metrics['total_errors'] += 1
                continue
        
        if not hourly_data:
            return result
        
        # Combine all hourly data
        combined_df = pd.concat(hourly_data, ignore_index=True)
        
        # Ensure _time is datetime
        if '_time' in combined_df.columns:
            combined_df['_time'] = pd.to_datetime(combined_df['_time'], errors='coerce')
        
        # Remove duplicates from new data
        combined_df, new_duplicates = remove_duplicates(combined_df)
        result['duplicates_removed'] += new_duplicates
        metrics['total_duplicates_removed'] += new_duplicates
        
        # Ensure proper data types before sorting
        if 'serial' in combined_df.columns:
            combined_df['serial'] = combined_df['serial'].astype(str)
        if 'siteId' in combined_df.columns:
            combined_df['siteId'] = combined_df['siteId'].astype(str)
        if 'cellId' in combined_df.columns:
            combined_df['cellId'] = combined_df['cellId'].astype(str)
        if '_time' in combined_df.columns:
            combined_df['_time'] = pd.to_datetime(combined_df['_time'], errors='coerce')
        
        # Sort by serial, siteId, cellId, then _time to group rows properly
        sort_columns = []
        if 'serial' in combined_df.columns:
            sort_columns.append('serial')
        if 'siteId' in combined_df.columns:
            sort_columns.append('siteId')
        if 'cellId' in combined_df.columns:
            sort_columns.append('cellId')
        if '_time' in combined_df.columns:
            sort_columns.append('_time')
        
        if sort_columns:
            combined_df = combined_df.sort_values(sort_columns).reset_index(drop=True)
        
        # Generate output filename based on merge option
        if merge_option == 'hourly':
            # Format: 2025-12-30_hour-1.csv
            date_obj = pd.to_datetime(group_key[0], format='%Y%m%d')
            date_str = date_obj.strftime('%Y-%m-%d')
            hour = group_key[1]
            output_filename = f"{date_str}_hour-{hour}.csv"
        else:
            # Format: 2025-12-30.csv
            date_obj = pd.to_datetime(group_key, format='%Y%m%d')
            date_str = date_obj.strftime('%Y-%m-%d')
            output_filename = f"{date_str}.csv"
        
        # Check if file already exists and load it with file-level locking
        existing_df = None
        output_file_lock = get_file_processing_lock(output_filename)
        
        with output_file_lock:  # Prevent concurrent processing of same output file
            if use_ftp:
                # Check if file exists on FTP (in subdirectory) with safe directory creation
                try:
                    # Navigate to output directory and create subdirectory if needed
                    ftp.cwd(ftp_config['output_dir'])
                    
                    # Thread-safe subdirectory creation
                    create_ftp_directory_safe(ftp, output_subdir, _ftp_directory_lock)
                    ftp.cwd(output_subdir)
                    
                    file_list = ftp.nlst()
                    if output_filename in file_list:
                        # Download existing file
                        from io import BytesIO
                        csv_data = BytesIO()
                        ftp.retrbinary(f'RETR {output_filename}', csv_data.write)
                        csv_data.seek(0)
                        existing_df = pd.read_csv(csv_data, parse_dates=['_time'], dtype={'serial': str, 'siteId': str, 'cellId': str})
                        logger.info(f"Found existing file on FTP: {output_subdir}/{output_filename} ({len(existing_df)} rows)")
                    
                    ftp.cwd(ftp_config['input_dir'])  # Switch back to input directory
                except Exception as e:
                    logger.warning(f"Error checking for existing file on FTP: {str(e)}")
                    try:
                        ftp.cwd(ftp_config['input_dir'])
                    except:
                        pass
            else:
                # Check if file exists locally (in subdirectory) with safe directory creation
                output_dir_with_subdir = output_path / output_subdir
                if not create_local_directory_safe(output_dir_with_subdir, _local_directory_lock):
                    logger.error(f"Failed to create output subdirectory: {output_dir_with_subdir}")
                    return result
                    
                output_filepath = output_dir_with_subdir / output_filename
                if output_filepath.exists():
                    existing_df = pd.read_csv(output_filepath, parse_dates=['_time'], dtype={'serial': str, 'siteId': str, 'cellId': str})
                    logger.info(f"Found existing local file: {output_filepath} ({len(existing_df)} rows)")
        
            # Merge with existing file if it exists - with advanced duplicate detection
            if existing_df is not None:
                # Ensure _time is datetime in existing file
                if '_time' in existing_df.columns:
                    existing_df['_time'] = pd.to_datetime(existing_df['_time'], errors='coerce')
                
                # Use advanced duplicate detection with detailed reporting
                combined_df_filtered, total_duplicates, duplicate_info = advanced_duplicate_detection(
                    combined_df, existing_df, DEDUP_COLUMNS
                )
                
                result['duplicates_removed'] += total_duplicates
                metrics['total_duplicates_removed'] += total_duplicates
                
                # Log detailed duplicate information
                logger.info(f"Duplicate detection for {output_filename}:")
                logger.info(f"  - Initial rows: {duplicate_info['initial_count']}")
                logger.info(f"  - Internal duplicates: {duplicate_info['internal_duplicates']}")
                logger.info(f"  - External duplicates: {duplicate_info['external_duplicates']}")
                logger.info(f"  - Final new rows: {duplicate_info['final_count']}")
                
                # Only merge if we have truly new data
                if len(combined_df_filtered) > 0:
                    # Merge with existing data
                    merged_df = pd.concat([existing_df, combined_df_filtered], ignore_index=True)
                    
                    # Final safety check for any remaining duplicates
                    merged_df_final, final_dups, _ = advanced_duplicate_detection(merged_df)
                    if final_dups > 0:
                        logger.warning(f"Removed {final_dups} unexpected duplicates in final merge")
                        result['duplicates_removed'] += final_dups
                        metrics['total_duplicates_removed'] += final_dups
                    
                    final_df = merged_df_final
                    result['is_merged'] = True
                    logger.info(f"Merged into existing file: {output_filename} (+{len(combined_df_filtered)} new rows, {len(final_df)} total)")
                else:
                    # No new data after duplicate filtering
                    logger.info(f"No new data to merge for {output_filename} - all rows were duplicates")
                    final_df = existing_df  # Keep existing data unchanged
                    result['is_merged'] = True
                    result['row_count'] = len(final_df)
                    cleanup_file_processing_lock(output_filename)
                    # Store files for later renaming (no new data but processing complete)
                    result['files_to_rename'] = files
                    metrics['total_rows_processed'] += result['row_count']
                    result['success'] = True
                    return result  # Return early as no new data to process
            else:
                # No existing file - use deduplicated new data
                final_df, internal_dups, _ = advanced_duplicate_detection(combined_df)
                result['duplicates_removed'] += internal_dups
                metrics['total_duplicates_removed'] += internal_dups
                result['is_created'] = True
                logger.info(f"Created new file: {output_filename} ({len(final_df)} rows, {internal_dups} internal duplicates removed)")
        
        result['row_count'] = len(final_df)
        
        # Ensure proper data types before sorting
        if 'serial' in final_df.columns:
            final_df['serial'] = final_df['serial'].astype(str)
        if 'siteId' in final_df.columns:
            final_df['siteId'] = final_df['siteId'].astype(str)
        if 'cellId' in final_df.columns:
            final_df['cellId'] = final_df['cellId'].astype(str)
        if '_time' in final_df.columns:
            final_df['_time'] = pd.to_datetime(final_df['_time'], errors='coerce')
        
        # Sort by serial, siteId, cellId, then _time to maintain proper ordering
        sort_columns = []
        if 'serial' in final_df.columns:
            sort_columns.append('serial')
        if 'siteId' in final_df.columns:
            sort_columns.append('siteId')
        if 'cellId' in final_df.columns:
            sort_columns.append('cellId')
        if '_time' in final_df.columns:
            sort_columns.append('_time')
        
        if sort_columns:
            final_df = final_df.sort_values(sort_columns).reset_index(drop=True)
            logger.debug(f"Sorted data by: {', '.join(sort_columns)}")
        
        # Reorder columns: serial, siteId, cellId, _time, then rest
        column_order = []
        if 'serial' in final_df.columns:
            column_order.append('serial')
        if 'siteId' in final_df.columns:
            column_order.append('siteId')
        if 'cellId' in final_df.columns:
            column_order.append('cellId')
        if '_time' in final_df.columns:
            column_order.append('_time')
        
        # Add remaining columns
        remaining_cols = [col for col in final_df.columns if col not in column_order]
        column_order.extend(remaining_cols)
        final_df = final_df[column_order]
        
        # Save file based on mode with atomic operations and content verification
        csv_content = final_df.to_csv(index=False, date_format='%Y-%m-%d %H:%M:%S', quoting=2, lineterminator='\n')
        content_checksum = generate_file_checksum(csv_content)
        
        # Verify content is not corrupted (basic sanity check)
        if len(csv_content.strip()) == 0:
            logger.error(f"Generated CSV content is empty for {output_filename} - aborting save")
            cleanup_file_processing_lock(output_filename)
            return result
        
        # Check for suspiciously small content (might indicate data loss)
        expected_min_size = len(final_df) * 50  # Rough estimate: 50 chars per row minimum
        if len(csv_content) < expected_min_size:
            logger.warning(f"CSV content seems unusually small for {output_filename}: {len(csv_content)} chars for {len(final_df)} rows")
        
        if use_ftp:
            # Upload to FTP with atomic-like operation (upload to temp name, then rename)
            try:
                # Check if connection is alive, reconnect if needed
                if not is_ftp_connection_alive(ftp):
                    logger.warning("FTP connection lost before upload, attempting to reconnect...")
                    try:
                        ftp.quit()
                    except:
                        pass
                    ftp = safe_reconnect_ftp(ftp_config)
                    if not ftp:
                        logger.error("Failed to reconnect to FTP server - cannot upload")
                        metrics['total_errors'] += 1
                        cleanup_file_processing_lock(output_filename)
                        return result
                
                # Navigate to output directory and subdirectory
                try:
                    ftp.cwd(ftp_config['output_dir'])
                    ftp.cwd(output_subdir)
                except Exception as nav_error:
                    logger.error(f"Failed to navigate to output directory: {nav_error}")
                    metrics['total_errors'] += 1
                    cleanup_file_processing_lock(output_filename)
                    return result
                
                # Upload to temporary filename first
                temp_filename = f"temp_{int(time.time())}_{output_filename}"
                
                try:
                    ftp_upload_file(ftp, temp_filename, csv_content)
                except Exception as upload_error:
                    # If upload fails due to connection issue, try to reconnect and retry ONCE
                    if is_ftp_connection_error(upload_error):
                        logger.warning(f"Connection error during upload of {output_filename}, reconnecting...")
                        try:
                            ftp.quit()
                        except:
                            pass
                        ftp = safe_reconnect_ftp(ftp_config)
                        if not ftp:
                            logger.error("Reconnection failed during upload - aborting")
                            metrics['total_errors'] += 1
                            cleanup_file_processing_lock(output_filename)
                            raise
                        try:
                            ftp.cwd(ftp_config['output_dir'])
                            ftp.cwd(output_subdir)
                            # Retry upload with new connection (ONE retry only)
                            ftp_upload_file(ftp, temp_filename, csv_content)
                        except Exception as retry_error:
                            logger.error(f"Upload retry failed: {retry_error}")
                            metrics['total_errors'] += 1
                            cleanup_file_processing_lock(output_filename)
                            raise
                    else:
                        metrics['total_errors'] += 1
                        raise
                
                # Verify upload by downloading and checking size/checksum
                verify_buffer = io.BytesIO()
                try:
                    ftp.retrbinary(f'RETR {temp_filename}', verify_buffer.write)
                except Exception as verify_error:
                    # Handle connection error during verification (ONE retry only)
                    if is_ftp_connection_error(verify_error):
                        logger.warning(f"Connection error during verification of {temp_filename}, reconnecting...")
                        try:
                            ftp.quit()
                        except:
                            pass
                        ftp = safe_reconnect_ftp(ftp_config)
                        if not ftp:
                            logger.error("Reconnection failed during verification")
                            # Try to clean up temp file before failing
                            metrics['total_errors'] += 1
                            cleanup_file_processing_lock(output_filename)
                            raise
                        try:
                            ftp.cwd(ftp_config['output_dir'])
                            ftp.cwd(output_subdir)
                            # Retry verification
                            ftp.retrbinary(f'RETR {temp_filename}', verify_buffer.write)
                        except Exception as retry_error:
                            logger.error(f"Verification retry failed: {retry_error}")
                            metrics['total_errors'] += 1
                            cleanup_file_processing_lock(output_filename)
                            raise
                    else:
                        metrics['total_errors'] += 1
                        raise
                
                verify_buffer.seek(0)
                uploaded_content = verify_buffer.read().decode('utf-8')
                
                if generate_file_checksum(uploaded_content) != content_checksum:
                    logger.error(f"Upload verification failed for {output_filename} - content mismatch")
                    try:
                        ftp.delete(temp_filename)  # Clean up temp file
                    except:
                        pass
                    metrics['total_errors'] += 1
                    cleanup_file_processing_lock(output_filename)
                    return result
                
                # Rename temp file to final name (atomic on most FTP servers)
                try:
                    ftp_rename_file(ftp, temp_filename, output_filename)
                    logger.info(f"Uploaded to FTP: {output_subdir}/{output_filename} ({len(final_df)} rows, checksum: {content_checksum})")
                except Exception as rename_error:
                    logger.error(f"Failed to rename temp file {temp_filename} to {output_filename}: {rename_error}")
                    try:
                        ftp.delete(temp_filename)  # Clean up
                    except:
                        pass
                    raise
                
                ftp.cwd(ftp_config['input_dir'])  # Switch back to input directory
                
            except Exception as e:
                logger.error(f"Error uploading {output_filename} to FTP subdirectory: {str(e)}")
                try:
                    ftp.cwd(ftp_config['input_dir'])
                except:
                    pass
                metrics['total_errors'] += 1
                cleanup_file_processing_lock(output_filename)
                return result
        else:
            # Save locally with atomic operation (write to temp file, then rename)
            try:
                output_dir_with_subdir = output_path / output_subdir
                output_filepath = output_dir_with_subdir / output_filename
                temp_filepath = output_dir_with_subdir / f"temp_{int(time.time())}_{output_filename}"
                
                # Write to temporary file first
                with open(temp_filepath, 'w', encoding='utf-8', newline='') as f:
                    f.write(csv_content)
                    f.flush()  # Force write to disk
                    os.fsync(f.fileno())  # Ensure data is written to storage
                
                # Verify written content
                with open(temp_filepath, 'r', encoding='utf-8', newline='') as f:
                    written_content = f.read()
                
                # Compare normalized content hashes
                written_checksum = generate_file_checksum(written_content)
                expected_checksum = generate_file_checksum(csv_content)
                
                if written_checksum != expected_checksum:
                    logger.error(f"File write verification failed for {output_filename} - content mismatch")
                    logger.error(f"Expected checksum: {expected_checksum}, Got checksum: {written_checksum}")
                    logger.error(f"Original length: {len(csv_content)}, Written length: {len(written_content)}")
                    logger.debug(f"Original content sample: {repr(csv_content[:200])}")
                    logger.debug(f"Written content sample: {repr(written_content[:200])}")
                    temp_filepath.unlink()  # Clean up temp file
                    metrics['total_errors'] += 1
                    cleanup_file_processing_lock(output_filename)
                    return result
                
                # Atomic rename (move temp file to final location)
                # Remove existing file first if it exists to prevent rename error
                if output_filepath.exists():
                    output_filepath.unlink()
                temp_filepath.rename(output_filepath)
                
                logger.info(f"Saved locally: {output_subdir}/{output_filename} ({len(final_df)} rows, checksum: {content_checksum})")
                    
            except Exception as e:
                logger.error(f"Error saving {output_filename}: {str(e)}")
                
                # Clean up temp file if it exists
                if 'temp_filepath' in locals() and temp_filepath.exists():
                    temp_filepath.unlink()
                
                metrics['total_errors'] += 1
                cleanup_file_processing_lock(output_filename)
                return result
        
        # Clean up the processing lock for this file
        cleanup_file_processing_lock(output_filename)
        
        # Store files for later renaming (after both daily and hourly complete)
        result['files_to_rename'] = files
        metrics['total_rows_processed'] += result['row_count']
        result['success'] = True
        
    except Exception as e:
        logger.error(f"Error processing group {group_key}: {str(e)}")
    finally:
        # Close FTP connection for this thread
        if ftp:
            try:
                ftp.quit()
            except:
                pass
    
    return result


def get_metrics() -> Dict:
    """Get current metrics for monitoring"""
    metrics_copy = metrics.copy()
    if metrics_copy['start_time'] and metrics_copy['end_time']:
        metrics_copy['duration_seconds'] = (
            metrics_copy['end_time'] - metrics_copy['start_time']
        ).total_seconds()
    return metrics_copy


def save_metrics(output_dir: Path):
    """Save metrics to JSON file for monitoring"""
    try:
        metrics_file = output_dir / 'merge_metrics.json'
        metrics_data = get_metrics()
        
        # Convert datetime to string for JSON serialization
        for key in ['start_time', 'end_time']:
            if metrics_data.get(key):
                metrics_data[key] = metrics_data[key].isoformat()
        
        with open(metrics_file, 'w') as f:
            json.dump(metrics_data, f, indent=2)
        
        logger.info(f"Metrics saved to {metrics_file}")
    except Exception as e:
        logger.error(f"Failed to save metrics: {e}")


def get_memory_usage() -> Dict:
    """Get current memory usage for monitoring large-scale operations"""
    try:
        import psutil
        process = psutil.Process()
        memory_info = process.memory_info()
        return {
            'memory_mb': round(memory_info.rss / 1024 / 1024, 1),
            'memory_percent': round(process.memory_percent(), 1)
        }
    except ImportError:
        return {'memory_mb': 0, 'memory_percent': 0, 'error': 'psutil not available'}
    except Exception as e:
        return {'memory_mb': 0, 'memory_percent': 0, 'error': str(e)}


def check_memory_safety() -> bool:
    """Check if current memory usage is within safe limits"""
    memory_info = get_memory_usage()
    current_mb = memory_info.get('memory_mb', 0)
    
    if current_mb > MEMORY_LIMIT_MB:
        logger.warning(f"Memory usage ({current_mb} MB) exceeds limit ({MEMORY_LIMIT_MB} MB)")
        return False
    
    return True


def health_check() -> Dict:
    """Perform health check on the merge system"""
    health = {
        'status': 'healthy',
        'checks': {},
        'timestamp': datetime.now().isoformat()
    }
    
    try:
        # Check if required env variables are set
        required_env_vars = ['FOLDER_OUTPUT_PATH']
        for var in required_env_vars:
            value = os.getenv(var)
            health['checks'][f'env_{var}'] = {
                'status': 'pass' if value else 'fail',
                'value': bool(value)
            }
            if not value:
                health['status'] = 'unhealthy'
        
        # Check disk space (if local mode)
        output_dir = os.getenv('MERGE_OUTPUT_PATH')
        if output_dir:
            try:
                stat = shutil.disk_usage(output_dir)
                free_gb = stat.free / (1024**3)
                health['checks']['disk_space'] = {
                    'status': 'pass' if free_gb > 1 else 'warn',
                    'free_gb': round(free_gb, 2)
                }
                if free_gb < 0.5:
                    health['status'] = 'unhealthy'
            except Exception as e:
                health['checks']['disk_space'] = {'status': 'error', 'error': str(e)}
        
        # Check FTP connection (if FTP mode)
        if not output_dir:
            ftp_host = os.getenv('FTP_HOST')
            if ftp_host:
                try:
                    test_ftp = create_ftp_connection(
                        ftp_host,
                        int(os.getenv('FTP_PORT', '21')),
                        os.getenv('FTP_USERNAME'),
                        os.getenv('FTP_PASSWORD')
                    )
                    health['checks']['ftp_connection'] = {
                        'status': 'pass' if test_ftp else 'fail'
                    }
                    if test_ftp:
                        test_ftp.quit()
                    else:
                        health['status'] = 'unhealthy'
                except Exception as e:
                    health['checks']['ftp_connection'] = {'status': 'fail', 'error': str(e)}
                    health['status'] = 'unhealthy'
        
        return health
    except Exception as e:
        return {
            'status': 'error',
            'error': str(e),
            'timestamp': datetime.now().isoformat()
        }


def merge_hourly_to_daily():
    """
    Production-grade merge function with comprehensive error handling,
    graceful shutdown support, and circuit breaker protection.
    """
    global system_state, production_metrics
    
    # Check if system is shutting down
    if shutdown_event.is_set():
        logger.info("Shutdown requested - skipping merge operation")
        return
    
    # Validate configuration before starting
    try:
        config = validate_configuration()
        logger.info("Configuration validation passed")
    except ConfigValidationError as e:
        logger.error(f"Configuration validation failed: {e}")
        system_state = SystemState.ERROR
        return
    
    # Check circuit breaker for FTP operations
    if config['use_ftp_mode'] and not check_circuit_breaker("FTP_OPERATIONS"):
        logger.error("FTP circuit breaker is OPEN - skipping merge operation")
        production_metrics.record_metric('circuit_breaker_trips', 1)
        return
    
    # Initialize metrics
    production_metrics.start_time = datetime.now()
    metrics['start_time'] = datetime.now()
    metrics['total_files_processed'] = 0
    metrics['total_rows_processed'] = 0
    metrics['total_duplicates_removed'] = 0
    metrics['total_errors'] = 0
    
    system_state = SystemState.RUNNING
    
    # Acquire file lock to prevent concurrent execution
    lock_file = Path(get_env('LOCK_DIR', 'locks')) / 'merge_process.lock'
    
    logger.info(f"Attempting to acquire lock: {lock_file}")
    
    try:
        with FileLock(str(lock_file)):
            _execute_merge_with_monitoring(config)
    except TimeoutError as e:
        logger.error(f"Could not acquire lock: {e}")
        logger.error("Another merge process may be running. Exiting.")
        metrics['total_errors'] += 1
        production_metrics.record_metric('errors', 1)
    except Exception as e:
        logger.error(f"Unexpected error in merge process: {e}")
        metrics['total_errors'] += 1
        production_metrics.record_metric('errors', 1)
        system_state = SystemState.ERROR
        
        # Record circuit breaker failure if FTP-related
        if config.get('use_ftp_mode') and ('ftp' in str(e).lower() or 'connection' in str(e).lower()):
            record_circuit_breaker_failure("FTP_OPERATIONS", e)
    finally:
        metrics['end_time'] = datetime.now()
        system_state = SystemState.RUNNING if system_state != SystemState.ERROR else SystemState.ERROR
        
        # Log final metrics
        logger.info("=" * 80)
        logger.info("MERGE PROCESS METRICS:")
        logger.info(f"  Files processed: {metrics['total_files_processed']}")
        logger.info(f"  Rows processed: {metrics['total_rows_processed']}")
        logger.info(f"  Duplicates removed: {metrics['total_duplicates_removed']}")
        logger.info(f"  Errors: {metrics['total_errors']}")
        if metrics['start_time'] and metrics['end_time']:
            duration = (metrics['end_time'] - metrics['start_time']).total_seconds()
            logger.info(f"  Duration: {duration:.2f}s")
            production_metrics.record_metric('processing_times', duration)
        logger.info(f"  System state: {system_state.value}")
        logger.info("=" * 80)
        
        # Record production metrics
        production_metrics.record_metric('files_processed', metrics['total_files_processed'])
        production_metrics.record_metric('rows_processed', metrics['total_rows_processed'])
        production_metrics.record_metric('errors', metrics['total_errors'])


def _execute_merge_with_monitoring(config: Dict):
    """Execute merge with production monitoring and graceful shutdown support"""
    ftp = None
    try:
        logger.info("Starting merge execution...")
        
        # Use validated config instead of re-reading environment
        use_ftp = config['use_ftp_mode']
        
        logger.info(f"Using {'FTP' if use_ftp else 'local'} mode (from validated config)")
        logger.info(f"Will generate both Daily and Hourly files")
        
        if use_ftp:
            # FTP mode - use validated FTP credentials from config
            ftp_host = config['ftp_host']
            ftp_user = config['ftp_username']
            ftp_pass = config['ftp_password']
            ftp_port = config['ftp_port']
            ftp_input_dir = config['ftp_output_dir']  # Source is CSV output from file watcher
            ftp_output_dir = config['ftp_merge_output_dir']
            
            logger.info(f"Using FTP mode: {ftp_host}:{ftp_port}")
            logger.info(f"  Input: {ftp_input_dir}")
            logger.info(f"  Output: {ftp_output_dir}")
        else:
            # Local mode - use validated local parameters from config
            input_dir = config['folder_output_path']
            output_dir = config['merge_output_path']
            
            logger.info(f"Using local mode")
            logger.info(f"  Input: {input_dir}")
            logger.info(f"  Output: {output_dir}")
        
        # Setup input and output based on mode
        if use_ftp:
            # Connect to FTP
            try:
                ftp = create_robust_ftp_connection(ftp_host, ftp_port, ftp_user, ftp_pass)
                logger.info(f"Connected to FTP server: {ftp_host}")
                
                # Navigate to input directory
                try:
                    ftp.cwd(ftp_input_dir)
                except:
                    logger.error(f"FTP input directory does not exist: {ftp_input_dir}")
                    return
                
                # Create output directory and subdirectories if they don't exist
                try:
                    ftp.cwd('/')
                    dirs = ftp_output_dir.strip('/').split('/')
                    for dir_name in dirs:
                        if dir_name:
                            try:
                                ftp.cwd(dir_name)
                            except:
                                ftp.mkd(dir_name)
                                ftp.cwd(dir_name)
                    
                    # Create Daily and Hourly subdirectories
                    for subdir in ['Daily', 'Hourly']:
                        try:
                            ftp.cwd(subdir)
                            ftp.cwd('..')  # Go back to parent
                        except:
                            ftp.mkd(subdir)
                            logger.info(f"Created FTP subdirectory: {subdir}")
                            
                except Exception as e:
                    logger.error(f"Failed to create FTP output directory structure: {str(e)}")
                    return
                
            except Exception as e:
                logger.error(f"Failed to connect to FTP server: {str(e)}")
                return
        else:
            # Create local output directory if it doesn't exist
            try:
                input_path = Path(input_dir)
                output_path = Path(output_dir)
                
                logger.info(f"Local mode paths:")
                logger.info(f"  Input: {input_path} (absolute: {input_path.absolute()})")
                logger.info(f"  Output: {output_path} (absolute: {output_path.absolute()})")
                
                if not input_path.exists():
                    logger.error(f"Input directory does not exist: {input_dir}")
                    return
                
                # Create output directory with better error handling
                if not output_path.exists():
                    output_path.mkdir(parents=True, exist_ok=True)
                    logger.info(f"Created output directory: {output_path}")
                elif not output_path.is_dir():
                    logger.error(f"Output path exists but is not a directory: {output_path}")
                    return
                else:
                    logger.debug(f"Output directory already exists: {output_path}")
                    
            except Exception as e:
                logger.error(f"Error setting up local directories: {e}")
                logger.error(f"Input dir config value: {repr(input_dir)}")
                logger.error(f"Output dir config value: {repr(output_dir)}")
                import traceback
                logger.error(f"Traceback: {traceback.format_exc()}")
                return
        
        logger.info(f"Starting daily merge process...")
        
        # Get list of CSV files based on mode with chunked processing for large datasets
        if use_ftp:
            # Get CSV files from FTP that don't start with 'M_' - chunked for large directories
            ftp.cwd(ftp_input_dir)
            
            logger.info("Listing files from FTP server...")
            memory_before = get_memory_usage()
            
            try:
                all_files = ftp.nlst()
                csv_files = [f for f in all_files if f.lower().endswith('.csv') and not f.startswith('M_') and not f.lower().endswith('.tmp') and not f.startswith('temp_')]
                
                memory_after = get_memory_usage()
                memory_used = memory_after.get('memory_mb', 0) - memory_before.get('memory_mb', 0)
                
                logger.info(f"Found {len(csv_files)} CSV files to process (Memory used: {memory_used:.1f} MB)")
                
                # Warn about large dataset implications
                if len(csv_files) > 100000:
                    logger.warning(f"Large dataset detected: {len(csv_files)} files")
                    logger.warning("Processing will use chunked batching for memory safety")
                    
                # Check memory safety after file listing
                if not check_memory_safety():
                    logger.error("Memory usage too high after file listing - aborting for safety")
                    return
                    
            except Exception as e:
                logger.error(f"Error listing FTP files: {e}")
                logger.warning("This could be due to FTP server limits with large directories")
                return
        else:
            # Get CSV files from local folder
            logger.info("Scanning local directory...")
            csv_files = [f for f in input_path.glob("*.csv") if not f.name.startswith('M_') and not f.name.lower().endswith('.tmp') and not f.name.startswith('temp_')]
            logger.info(f"Found {len(csv_files)} local CSV files to process")
        
        if not csv_files:
            logger.info("No files to process - all files may already be processed (have 'M_' prefix)")
            return
        
        if not csv_files:
            logger.info("No files to process - all files may already be processed (have 'M_' prefix)")
            return
        
        logger.info(f"Found {len(csv_files)} files to process")
        
        # Group files for both daily and hourly processing with chunked approach for large datasets
        daily_groups = {}
        hourly_groups = {}
        
        # Process files in chunks if dataset is large
        total_files = len(csv_files)
        processed_files = 0
        invalid_files = 0
        
        logger.info("Grouping files by date and hour...")
        
        # Process in batches to manage memory with large file sets
        for i in range(0, total_files, FILE_BATCH_SIZE):
            batch = csv_files[i:i + FILE_BATCH_SIZE]
            batch_num = (i // FILE_BATCH_SIZE) + 1
            total_batches = (total_files + FILE_BATCH_SIZE - 1) // FILE_BATCH_SIZE
            
            if total_batches > 1:
                logger.info(f"Processing grouping batch {batch_num}/{total_batches} ({len(batch)} files)")
            
            for csv_file in batch:
                filename = csv_file if use_ftp else csv_file.name
                file_info = parse_hourly_csv_filename(filename)
                
                if not file_info:
                    logger.warning(f"Skipping file with invalid format: {filename}")
                    invalid_files += 1
                    continue
                
                # Group for daily: by date only
                daily_key = file_info['date']
                if daily_key not in daily_groups:
                    daily_groups[daily_key] = []
                daily_groups[daily_key].append(csv_file)
                
                # Group for hourly: by date and hour (1-indexed: hour 1 = 00:00-00:59)
                hour = int(file_info['time'][:2]) + 1  # Convert to 1-indexed (0->1, 1->2, etc.)
                hourly_key = (file_info['date'], hour)
                if hourly_key not in hourly_groups:
                    hourly_groups[hourly_key] = []
                hourly_groups[hourly_key].append(csv_file)
                
                processed_files += 1
            
            # Check memory after each batch
            if not check_memory_safety():
                logger.error("Memory usage too high during grouping - aborting for safety")
                return
        
        logger.info(f"Grouping complete: {processed_files} valid files, {invalid_files} invalid")
        logger.info(f"Created {len(daily_groups)} daily groups and {len(hourly_groups)} hourly groups")
        
        # Log memory usage after grouping
        memory_info = get_memory_usage()
        logger.info(f"Memory usage after grouping: {memory_info.get('memory_mb', 0)} MB")
        
        # Prepare data for multithreaded processing
        if use_ftp:
            ftp_config = {
                'host': ftp_host,
                'port': ftp_port,
                'user': ftp_user,
                'pass': ftp_pass,
                'input_dir': ftp_input_dir,
                'output_dir': ftp_output_dir
            }
            local_config = None
        else:
            ftp_config = None
            local_config = {
                'input_dir': input_dir,
                'output_dir': output_dir
            }
        
        # Process both daily and hourly files
        all_files_to_rename = set()
        daily_success = True
        hourly_success = True
        
        # Process Daily files
        logger.info("\n" + "="*80)
        logger.info("Processing DAILY files...")
        logger.info("="*80)
        daily_tasks = []
        for group_key, files in daily_groups.items():
            daily_tasks.append((group_key, files, use_ftp, ftp_config, local_config, 'daily', 'Daily'))
        
        daily_merged = 0
        daily_created = 0
        daily_failed = 0
        max_workers = min(MAX_WORKERS, len(daily_tasks)) if len(daily_tasks) > 0 else 1
        
        logger.info(f"Processing {len(daily_tasks)} daily groups using {max_workers} threads...")
        start_time = time.time()
        
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_group = {executor.submit(process_file_group, task): task for task in daily_tasks}
            
            for future in as_completed(future_to_group):
                try:
                    result = future.result()
                    if result['success']:
                        if 'files_to_rename' in result:
                            for f in result['files_to_rename']:
                                all_files_to_rename.add(f if use_ftp else f.resolve())
                        if result['is_merged']:
                            daily_merged += 1
                        if result['is_created']:
                            daily_created += 1
                    else:
                        daily_failed += 1
                        daily_success = False
                except Exception as e:
                    task = future_to_group[future]
                    logger.error(f"Error in daily thread processing {task[0]}: {str(e)}")
                    daily_failed += 1
                    daily_success = False
        
        elapsed = time.time() - start_time
        logger.info(f"Daily merge completed in {elapsed:.2f} seconds!")
        logger.info(f"  - New daily files created: {daily_created}")
        logger.info(f"  - Existing files merged: {daily_merged}")
        logger.info(f"  - Failed groups: {daily_failed}")
        
        # Process Hourly files
        logger.info("\n" + "="*80)
        logger.info("Processing HOURLY files...")
        logger.info("="*80)
        hourly_tasks = []
        for group_key, files in hourly_groups.items():
            hourly_tasks.append((group_key, files, use_ftp, ftp_config, local_config, 'hourly', 'Hourly'))
        
        hourly_merged = 0
        hourly_created = 0
        hourly_failed = 0
        max_workers = min(MAX_WORKERS, len(hourly_tasks)) if len(hourly_tasks) > 0 else 1
        
        logger.info(f"Processing {len(hourly_tasks)} hourly groups using {max_workers} threads...")
        start_time = time.time()
        
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_group = {executor.submit(process_file_group, task): task for task in hourly_tasks}
            
            for future in as_completed(future_to_group):
                try:
                    result = future.result()
                    if result['success']:
                        if 'files_to_rename' in result:
                            for f in result['files_to_rename']:
                                all_files_to_rename.add(f if use_ftp else f.resolve())
                        if result['is_merged']:
                            hourly_merged += 1
                        if result['is_created']:
                            hourly_created += 1
                    else:
                        hourly_failed += 1
                        hourly_success = False
                except Exception as e:
                    task = future_to_group[future]
                    logger.error(f"Error in hourly thread processing {task[0]}: {str(e)}")
                    hourly_failed += 1
                    hourly_success = False
        
        elapsed = time.time() - start_time
        logger.info(f"Hourly merge completed in {elapsed:.2f} seconds!")
        logger.info(f"  - New hourly files created: {hourly_created}")
        logger.info(f"  - Existing files merged: {hourly_merged}")
        logger.info(f"  - Failed groups: {hourly_failed}")
        
        # Only rename files if BOTH daily and hourly were successful
        if daily_success and hourly_success:
            logger.info("\n" + "="*80)
            logger.info("Both Daily and Hourly processing completed successfully!")
            logger.info(f"Renaming {len(all_files_to_rename)} source files with M_ prefix...")
            logger.info("="*80)
            
            renamed_count = 0
            
            if use_ftp:
                # FTP Mode: Batch processing with connection management
                if ftp:
                    # Process files in smaller batches to avoid FTP timeout
                    batch_size = 100  # Process 100 files per batch to avoid timeout
                    files_list = list(all_files_to_rename)
                    total_batches = (len(files_list) + batch_size - 1) // batch_size
                    
                    logger.info(f"Processing {len(files_list)} files in {total_batches} batches of {batch_size} files each")
                    
                    for batch_num in range(total_batches):
                        start_idx = batch_num * batch_size
                        end_idx = min(start_idx + batch_size, len(files_list))
                        batch_files = files_list[start_idx:end_idx]
                        
                        logger.info(f"Processing batch {batch_num + 1}/{total_batches} ({len(batch_files)} files)")
                        
                        # Ensure FTP connection is alive before each batch
                        try:
                            if not is_ftp_connection_alive(ftp):
                                logger.warning("FTP connection lost, reconnecting...")
                                try:
                                    ftp.quit()
                                except:
                                    pass
                                ftp = safe_reconnect_ftp(ftp_config)
                                if not ftp:
                                    logger.error("Failed to reconnect to FTP - stopping rename process")
                                    break
                            
                            ftp.cwd(ftp_input_dir)
                            
                            # Get existing files for this batch only (refresh for each batch)
                            try:
                                existing_files = set(ftp.nlst())
                                logger.debug(f"Retrieved {len(existing_files)} existing files for batch {batch_num + 1}")
                            except Exception as e:
                                logger.warning(f"Could not retrieve existing files list for batch {batch_num + 1}: {e}")
                                existing_files = set()
                            
                            # Process files in current batch
                            batch_renamed = 0
                            for filename in batch_files:
                                try:
                                    if not filename.startswith('M_'):
                                        new_filename = f"M_{filename}"
                                        
                                        if existing_files and new_filename in existing_files:
                                            logger.debug(f"Destination file already exists, removing source: {filename}")
                                            ftp.delete(filename)
                                        else:
                                            ftp_rename_file(ftp, filename, new_filename)
                                        
                                        batch_renamed += 1
                                        renamed_count += 1
                                        metrics['total_files_processed'] += 1
                                except Exception as e:
                                    logger.error(f"Error renaming {filename}: {str(e)}")
                                    metrics['total_errors'] += 1
                            
                            logger.info(f"Batch {batch_num + 1} completed: {batch_renamed} files renamed")
                            
                        except Exception as batch_error:
                            logger.error(f"Error processing batch {batch_num + 1}: {batch_error}")
                            # Try to reconnect for next batch
                            try:
                                ftp.quit()
                            except:
                                pass
                            ftp = safe_reconnect_ftp(ftp_config)
                            if not ftp:
                                logger.error("Failed to reconnect - stopping rename process")
                                break
            else:
                # Local Mode: Parallel processing with ThreadPoolExecutor
                def rename_local_file(file_item):
                    try:
                        file_path = Path(file_item)
                        if file_path.exists() and not file_path.name.startswith('M_'):
                            new_name = f"M_{file_path.name}"
                            new_path = file_path.parent / new_name
                            
                            # Handle existing destination file
                            if new_path.exists():
                                logger.debug(f"Destination file already exists, removing source: {file_path}")
                                file_path.unlink()
                            else:
                                file_path.rename(new_path)
                            return True
                    except Exception as e:
                        logger.error(f"Error renaming {file_item}: {str(e)}")
                        return False
                    return False
                
                # Use thread pool for parallel local file renaming
                max_rename_threads = min(10, len(all_files_to_rename), (os.cpu_count() or 1) * 2)
                logger.info(f"Using {max_rename_threads} threads for parallel file renaming")
                
                with ThreadPoolExecutor(max_workers=max_rename_threads) as executor:
                    # Submit all rename tasks
                    futures = {executor.submit(rename_local_file, file_item): file_item 
                              for file_item in all_files_to_rename}
                    
                    # Process results
                    for future in as_completed(futures):
                        if future.result():
                            renamed_count += 1
                            metrics['total_files_processed'] += 1
                        else:
                            metrics['total_errors'] += 1
            
            logger.info(f"Successfully renamed {renamed_count} files with M_ prefix")
        else:
            logger.warning("\n" + "="*80)
            logger.warning("Some processing failed - NOT renaming source files!")
            logger.warning("This allows files to be reprocessed on next run.")
            logger.warning("="*80)
        
        # Metrics are logged above, no separate file needed
        
    except Exception as e:
        logger.error(f"Error in _execute_merge_with_monitoring: {str(e)}")
        metrics['total_errors'] += 1
        raise
    finally:
        # Close main FTP connection if it was opened
        if ftp:
            try:
                ftp.quit()
            except:
                pass


def start_daily_merge_scheduler():
    """
    Start the scheduler to run daily merge at 2 AM every night
    """
    scheduler = BackgroundScheduler()
    
    # Schedule the job to run at configured time every day
    scheduler.add_job(
        merge_hourly_to_daily,
        trigger=CronTrigger(hour=MERGE_SCHEDULE_HOUR, minute=MERGE_SCHEDULE_MINUTE),
        id='daily_merge_job',
        name='Merge hourly CSV files to daily',
        replace_existing=True
    )
    
    scheduler.start()
    logger.info(f"Daily merge scheduler started. Will run at {MERGE_SCHEDULE_HOUR:02d}:{MERGE_SCHEDULE_MINUTE:02d} every day.")
    
    return scheduler


# For manual testing
if __name__ == "__main__":
    import sys
    
    # Setup signal handlers for graceful shutdown
    setup_signal_handlers()
    
    try:
        # Validate configuration at startup
        config = validate_configuration()
        logger.info("=" * 80)
        logger.info("PRODUCTION DAILY MERGE SCHEDULER STARTING")
        logger.info(f"Mode: {'FTP' if config['use_ftp_mode'] else 'LOCAL'}")
        logger.info(f"Max Workers: {config['merge_max_workers']}")
        logger.info(f"Memory Limit: {config['memory_limit_mb']} MB")
        logger.info(f"Batch Size: {config['file_batch_size']} files")
        logger.info("=" * 80)
        
        system_state = SystemState.RUNNING
        
    except ConfigValidationError as e:
        logger.error(f"Configuration validation failed: {e}")
        logger.error("Please check your .env file and fix the configuration errors.")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Startup failed: {e}")
        sys.exit(1)
    
    if len(sys.argv) > 1 and sys.argv[1] == "--once":
        # Run once immediately for testing
        logger.info("Running merge_hourly_to_daily manually (single run)...")
        try:
            merge_hourly_to_daily()
            logger.info("Manual run completed successfully")
        except KeyboardInterrupt:
            logger.info("Manual run interrupted by user")
        except Exception as e:
            logger.error(f"Manual run failed: {e}")
            sys.exit(1)
    
    elif len(sys.argv) > 1 and sys.argv[1] == "--health":
        # Health check mode
        health = health_check()
        print(json.dumps(health, indent=2))
        sys.exit(0 if health['status'] == 'healthy' else 1)
    
    elif len(sys.argv) > 1 and sys.argv[1] == "--metrics":
        # Show current metrics
        metrics_data = production_metrics.get_summary()
        print(json.dumps(metrics_data, indent=2))
        sys.exit(0)
    
    else:
        # Start scheduler and keep running
        logger.info("Starting daily merge scheduler (will run at 2:00 AM daily)...")
        try:
            scheduler = start_daily_merge_scheduler()
            
            logger.info("Scheduler is running. Press Ctrl+C to stop.")
            logger.info("Available commands:")
            logger.info("  --once     : Run merge immediately")
            logger.info("  --health   : Check system health")
            logger.info("  --metrics  : Show performance metrics")
            
            # Keep the script running until shutdown signal
            while not shutdown_event.is_set():
                shutdown_event.wait(1)
                
                # Periodic health check
                if int(time.time()) % 300 == 0:  # Every 5 minutes
                    memory_info = get_memory_usage()
                    production_metrics.record_metric('memory_peaks', memory_info.get('memory_mb', 0))
                    
                    if memory_info.get('memory_mb', 0) > MEMORY_LIMIT_MB * 0.8:
                        logger.warning(f"High memory usage: {memory_info.get('memory_mb', 0)} MB")
            
        except KeyboardInterrupt:
            logger.info("Received keyboard interrupt")
        except Exception as e:
            logger.error(f"Scheduler error: {e}")
        finally:
            logger.info("Shutting down scheduler...")
            system_state = SystemState.STOPPING
            try:
                if 'scheduler' in locals():
                    scheduler.shutdown(wait=True)
            except Exception as e:
                logger.error(f"Error during shutdown: {e}")
            
            system_state = SystemState.STOPPED
            logger.info("Scheduler stopped gracefully")
            
            # Final metrics summary
            final_metrics = production_metrics.get_summary()
            logger.info("Final metrics summary:")
            logger.info(json.dumps(final_metrics, indent=2))
