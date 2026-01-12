"""
Run HTTP Browser XML File Watcher

This script starts the HTTP Browser file watcher service to monitor
an HTTP File Browser server for new XML files and process them into CSV files.

All configuration (including performance settings) is loaded from .env file.
Adjust HTTP_BROWSER_MAX_WORKERS, HTTP_BROWSER_BATCH_SIZE, and other settings 
in .env to control performance. See HTTP_BROWSER_ENV_CONFIG.md for tuning guide.
"""

import os
import sys
import logging
from dotenv import load_dotenv

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from services.http_browser_file_watcher import HTTPBrowserFileWatcher

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/http_browser_watcher.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


def main():
    """Main function to run the HTTP Browser file watcher"""
    # Load environment variables
    load_dotenv()
    
    # Get configuration from environment
    browser_url = os.getenv('FILE_BROWSER_URL')
    browser_username = os.getenv('FILE_BROWSER_USERNAME')
    browser_password = os.getenv('FILE_BROWSER_PASSWORD')
    browser_upload_dir = os.getenv('BROWSER_UPLOAD_DIR')
    browser_output_dir = os.getenv('BROWSER_OUTPUT_DIR')
    http_timeout = int(os.getenv('HTTP_TIMEOUT', '30'))
    
    # Get performance settings from environment (with sensible defaults)
    max_workers = int(os.getenv('HTTP_BROWSER_MAX_WORKERS', '3'))
    batch_size = int(os.getenv('HTTP_BROWSER_BATCH_SIZE', '25'))
    polling_interval = int(os.getenv('HTTP_BROWSER_POLLING_INTERVAL', '60'))
    skip_duplicate_check = os.getenv('HTTP_BROWSER_SKIP_DUPLICATE_CHECK', 'false').lower() == 'true'
    skip_content_hash = os.getenv('HTTP_BROWSER_SKIP_CONTENT_HASH', 'false').lower() == 'true'
    start_time = os.getenv('START_TIME', '').strip()  # Optional scheduled start time
    
    # Validate required configuration
    if not all([browser_url, browser_username, browser_password, browser_upload_dir, browser_output_dir]):
        logger.error("Missing required HTTP Browser configuration in .env file")
        logger.error("Required: FILE_BROWSER_URL, FILE_BROWSER_USERNAME, FILE_BROWSER_PASSWORD")
        logger.error("          BROWSER_UPLOAD_DIR, BROWSER_OUTPUT_DIR")
        sys.exit(1)
    
    # Create logs directory if it doesn't exist
    os.makedirs('logs', exist_ok=True)
    
    # Log configuration
    logger.info("=" * 80)
    logger.info("HTTP Browser XML File Watcher")
    logger.info("=" * 80)
    logger.info(f"Browser URL: {browser_url}")
    logger.info(f"Upload Directory: {browser_upload_dir}")
    logger.info(f"Output Directory: {browser_output_dir}")
    logger.info(f"HTTP Timeout: {http_timeout}s")
    logger.info("=" * 80)
    logger.info("PERFORMANCE SETTINGS:")
    logger.info(f"  Max Workers: {max_workers}")
    logger.info(f"  Batch Size: {batch_size}")
    logger.info(f"  Polling Interval: {polling_interval}s")
    logger.info(f"  Skip Duplicate Check: {'YES' if skip_duplicate_check else 'NO'}")
    logger.info(f"  Skip Content Hash: {'YES' if skip_content_hash else 'NO'}")
    if start_time:
        logger.info(f"  Scheduled Start Time: {start_time}")
    logger.info("=" * 80)
    if max_workers >= 30 or batch_size >= 1000:
        logger.warning("⚠️  HIGH PERFORMANCE MODE ACTIVE")
        logger.warning("  - Monitor server resources (CPU, RAM, connections)")
        logger.warning("  - Ensure network can handle high throughput")
        logger.info("=" * 80)
    
    # Create and start watcher
    watcher = HTTPBrowserFileWatcher(
        browser_url=browser_url,
        browser_username=browser_username,
        browser_password=browser_password,
        browser_upload_dir=browser_upload_dir,
        browser_output_dir=browser_output_dir,
        http_timeout=http_timeout,
        max_workers=max_workers,
        batch_size=batch_size,
        polling_interval=polling_interval,
        skip_duplicate_check=skip_duplicate_check,
        skip_content_hash=skip_content_hash,
        start_time=start_time if start_time else None
    )
    
    try:
        logger.info("Starting HTTP Browser file watcher...")
        logger.info("Press Ctrl+C to stop gracefully")
        logger.info(f"Adjust performance in .env: HTTP_BROWSER_MAX_WORKERS, HTTP_BROWSER_BATCH_SIZE")
        watcher.watch()
    except KeyboardInterrupt:
        logger.info("\nReceived interrupt signal, shutting down...")
        watcher.stop()
        logger.info("HTTP Browser file watcher stopped")
        
        # Print final statistics if available
        if hasattr(watcher, '_start_time') and watcher._start_time:
            elapsed = time.time() - watcher._start_time
            total_processed = getattr(watcher, '_total_processed', 0)
            if total_processed > 0:
                logger.info(f"Final Statistics:")
                logger.info(f"  Total Processed: {total_processed:,} files")
                logger.info(f"  Total Time: {elapsed/3600:.2f} hours")
                logger.info(f"  Average Rate: {total_processed/elapsed:.1f} files/sec")
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        import traceback
        logger.error(traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    import time
    main()
