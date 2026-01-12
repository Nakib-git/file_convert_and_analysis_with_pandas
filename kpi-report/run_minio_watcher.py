"""
Run MinIO XML File Watcher

This script starts the MinIO file watcher service to monitor
a MinIO/S3 bucket for new XML files and process them into CSV files.

All configuration (including performance settings) is loaded from .env file.
Adjust MINIO_MAX_WORKERS, MINIO_BATCH_SIZE, and other settings 
in .env to control performance.
"""

import os
import sys
import logging
from dotenv import load_dotenv

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from services.minio_file_watcher import MinIOFileWatcher

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/minio_watcher.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


def main():
    """Main function to run the MinIO file watcher"""
    # Load environment variables
    load_dotenv()
    
    # Get configuration from environment
    minio_endpoint = os.getenv('MINIO_ENDPOINT')
    minio_access_key = os.getenv('MINIO_ACCESS_KEY')
    minio_secret_key = os.getenv('MINIO_SECRET_KEY')
    minio_bucket = os.getenv('MINIO_BUCKET')
    minio_upload_prefix = os.getenv('MINIO_UPLOAD_PREFIX', '')
    minio_output_prefix = os.getenv('MINIO_OUTPUT_PREFIX', '')
    minio_secure = os.getenv('MINIO_SECURE', 'false').lower() == 'true'
    
    # Get performance settings from environment (with sensible defaults)
    max_workers = int(os.getenv('MINIO_MAX_WORKERS', '50'))
    batch_size = int(os.getenv('MINIO_BATCH_SIZE', '2000'))
    polling_interval = int(os.getenv('MINIO_POLLING_INTERVAL', '60'))
    skip_duplicate_check = os.getenv('MINIO_SKIP_DUPLICATE_CHECK', 'false').lower() == 'true'
    skip_content_hash = os.getenv('MINIO_SKIP_CONTENT_HASH', 'true').lower() == 'true'
    start_time = os.getenv('START_TIME', '').strip()  # Optional scheduled start time
    
    # Validate required configuration
    if not all([minio_endpoint, minio_access_key, minio_secret_key, minio_bucket]):
        logger.error("Missing required MinIO configuration in .env file")
        logger.error("Required: MINIO_ENDPOINT, MINIO_ACCESS_KEY, MINIO_SECRET_KEY, MINIO_BUCKET")
        logger.error("Optional: MINIO_UPLOAD_PREFIX, MINIO_OUTPUT_PREFIX")
        sys.exit(1)
    
    # Create logs directory if it doesn't exist
    os.makedirs('logs', exist_ok=True)
    
    # Log configuration
    logger.info("=" * 80)
    logger.info("MinIO XML File Watcher")
    logger.info("=" * 80)
    logger.info(f"MinIO Endpoint: {minio_endpoint}")
    logger.info(f"Bucket: {minio_bucket}")
    logger.info(f"Upload Prefix: {minio_upload_prefix or '(root)'}")
    logger.info(f"Output Prefix: {minio_output_prefix or '(root)'}")
    logger.info(f"Secure (HTTPS): {minio_secure}")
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
        logger.warning("  - Ensure MinIO can handle high throughput")
        logger.info("=" * 80)
    
    # Create and start watcher
    watcher = MinIOFileWatcher(
        minio_endpoint=minio_endpoint,
        minio_access_key=minio_access_key,
        minio_secret_key=minio_secret_key,
        minio_bucket=minio_bucket,
        minio_upload_prefix=minio_upload_prefix,
        minio_output_prefix=minio_output_prefix,
        minio_secure=minio_secure,
        max_workers=max_workers,
        batch_size=batch_size,
        polling_interval=polling_interval,
        skip_duplicate_check=skip_duplicate_check,
        skip_content_hash=skip_content_hash,
        start_time=start_time if start_time else None
    )
    
    try:
        logger.info("Starting MinIO file watcher...")
        logger.info("Press Ctrl+C to stop gracefully")
        logger.info(f"Adjust performance in .env: MINIO_MAX_WORKERS, MINIO_BATCH_SIZE")
        watcher.watch()
    except KeyboardInterrupt:
        logger.info("\nReceived interrupt signal, shutting down...")
        watcher.stop()
        logger.info("MinIO file watcher stopped")
        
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
