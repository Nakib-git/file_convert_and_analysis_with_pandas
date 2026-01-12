"""
Standalone File Watcher Runner

This script runs the XML file watcher service independently without the FastAPI server.
Useful for running as a background service or scheduled task.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path
from dotenv import load_dotenv

from services.xml_file_watcher import XMLFileWatcher
import logging

# Load environment variables from .env file
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('file_watcher.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


def load_config(config_file: str) -> dict:
    """Load configuration from JSON file (optional if env vars are set)"""
    config = {}
    
    # Try to load from file if it exists
    if config_file and Path(config_file).exists():
        try:
            with open(config_file, 'r') as f:
                config = json.load(f)
                # Remove comments if present
                config.pop('_comments', None)
                logger.info(f"Loaded configuration from {config_file}")
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in configuration file: {e}")
            sys.exit(1)
    
    return config


def load_env_config() -> dict:
    """Load configuration from environment variables"""
    config = {}
    
    # Map environment variables to config keys
    env_mapping = {
        'USE_FTP_MODE': 'use_ftp_mode',
        'FTP_HOST': 'ftp_host',
        'FTP_USERNAME': 'ftp_username',
        'FTP_PASSWORD': 'ftp_password',
        'FTP_PORT': 'ftp_port',
        'FTP_SOURCE_DIR': 'ftp_source_directory',
        'FTP_OUTPUT_DIR': 'ftp_output_directory',
        'FOLDER_SOURCE_PATH': 'folder_source_path',
        'FOLDER_OUTPUT_PATH': 'folder_output_path',
        'TRACKING_FILE': 'local_tracking_file',
        'POLLING_INTERVAL': 'polling_interval',
        'MAX_WORKERS': 'max_workers',
        'BATCH_SIZE': 'batch_size',
        'START_TIME': 'start_time'
    }
    
    for env_var, config_key in env_mapping.items():
        value = os.getenv(env_var)
        if value:
            # Convert boolean values
            if config_key == 'use_ftp_mode':
                config[config_key] = value.lower().strip() in ('true', '1', 'yes', 'on')
            # Convert numeric values
            elif config_key in ['ftp_port', 'polling_interval', 'max_workers', 'batch_size']:
                try:
                    config[config_key] = int(value)
                except ValueError:
                    logger.warning(f"Invalid integer value for {env_var}: {value}")
            else:
                config[config_key] = value
    
    if config:
        logger.info(f"Loaded {len(config)} configuration values from environment variables")
    
    return config


def main():
    """Main function"""
    parser = argparse.ArgumentParser(
        description='XML File Watcher - Monitor FTP server for new XML files and process them'
    )
    
    parser.add_argument(
        '--config',
        '-c',
        type=str,
        default='file_watcher_config.json',
        help='Path to configuration JSON file (default: file_watcher_config.json)'
    )
    
    parser.add_argument(
        '--once',
        action='store_true',
        help='Run once and exit (useful for scheduled tasks)'
    )
    
    parser.add_argument(
        '--ftp-host',
        type=str,
        help='FTP server hostname (overrides config file)'
    )
    
    parser.add_argument(
        '--ftp-username',
        type=str,
        help='FTP username (overrides config file)'
    )
    
    parser.add_argument(
        '--ftp-password',
        type=str,
        help='FTP password (overrides config file)'
    )
    
    parser.add_argument(
        '--source-dir',
        type=str,
        help='FTP source directory (overrides config file)'
    )
    
    parser.add_argument(
        '--output-dir',
        type=str,
        help='FTP output directory (overrides config file)'
    )
    
    parser.add_argument(
        '--interval',
        type=int,
        help='Polling interval in seconds (overrides config file)'
    )
    
    parser.add_argument(
        '--start-time',
        type=str,
        help='Start time in HH:MM format (24-hour) - Example: 16:45 (overrides config file)'
    )
    
    args = parser.parse_args()
    
    # Load configuration from file (if exists)
    config = load_config(args.config)
    
    # Merge with environment variables (env vars take precedence over file)
    env_config = load_env_config()
    config.update(env_config)
    
    # Override with command line arguments (highest precedence)
    if args.ftp_host:
        config['ftp_host'] = args.ftp_host
    if args.ftp_username:
        config['ftp_username'] = args.ftp_username
    if args.ftp_password:
        config['ftp_password'] = args.ftp_password
    if args.source_dir:
        config['ftp_source_directory'] = args.source_dir
    if args.output_dir:
        config['ftp_output_directory'] = args.output_dir
    if args.interval:
        config['polling_interval'] = args.interval
    if args.start_time:
        config['start_time'] = args.start_time
    
    # Validate required fields based on mode
    use_ftp_mode = config.get('use_ftp_mode', False)
    
    if use_ftp_mode:
        # FTP mode - validate FTP credentials and directories
        required_fields = ['ftp_host', 'ftp_username', 'ftp_password', 'ftp_source_directory']
        missing_fields = [field for field in required_fields if field not in config or not config[field]]
        
        if missing_fields:
            logger.error(f"FTP mode (USE_FTP_MODE=true) requires these fields: {', '.join(missing_fields)}")
            sys.exit(1)
    else:
        # Local mode - validate local folder paths
        required_fields = ['folder_source_path']
        missing_fields = [field for field in required_fields if field not in config or not config[field]]
        
        if missing_fields:
            logger.error(f"Local mode (USE_FTP_MODE=false) requires these fields: {', '.join(missing_fields)}")
            sys.exit(1)
    
    # Create watcher instance
    logger.info("Initializing file watcher...")
    watcher = XMLFileWatcher(
        ftp_host=config.get('ftp_host'),
        ftp_username=config.get('ftp_username'),
        ftp_password=config.get('ftp_password'),
        ftp_port=config.get('ftp_port', 21),
        ftp_source_directory=config.get('ftp_source_directory', '/xml_files'),
        ftp_output_directory=config.get('ftp_output_directory', '/csv_files'),
        folder_source_path=config.get('folder_source_path'),
        folder_output_path=config.get('folder_output_path'),
        local_tracking_file=config.get('local_tracking_file', 'processed_files.json'),
        polling_interval=config.get('polling_interval', 60),
        max_workers=config.get('max_workers', 10),
        batch_size=config.get('batch_size', 100),
        start_time=config.get('start_time')
    )
    
    try:
        if args.once:
            # Run once and exit
            logger.info("Running single scan cycle...")
            watcher.run_once()
            logger.info("Scan complete. Exiting.")
        else:
            # Run continuously
            logger.info("Starting continuous monitoring...")
            logger.info(f"Configuration:")
            
            use_ftp_mode = config.get('use_ftp_mode', False)
            if use_ftp_mode:
                logger.info(f"  Mode: FTP (USE_FTP_MODE=true)")
                logger.info(f"  FTP Host: {config.get('ftp_host')}")
                logger.info(f"  Source Directory: {config.get('ftp_source_directory', '/xml_files')}")
                logger.info(f"  Output Directory: {config.get('ftp_output_directory', '/csv_files')}")
            else:
                logger.info(f"  Mode: LOCAL FOLDER (USE_FTP_MODE=false)")
                logger.info(f"  Source Folder: {config.get('folder_source_path')}")
                logger.info(f"  Output Folder: {config.get('folder_output_path', config.get('folder_source_path'))}")
            
            logger.info(f"  Polling Interval: {config.get('polling_interval', 60)} seconds")
            logger.info(f"  Max Workers: {config.get('max_workers', 10)}")
            logger.info(f"  Batch Size: {config.get('batch_size', 100)}")
            logger.info(f"  Tracking File: {config.get('local_tracking_file', 'processed_files.json')}")
            logger.info("")
            logger.info("Press Ctrl+C to stop...")
            
            watcher.start()
            
            # Keep main thread alive
            while True:
                time.sleep(1)
                
    except KeyboardInterrupt:
        logger.info("\nReceived keyboard interrupt. Shutting down...")
        watcher.stop()
        logger.info("File watcher stopped. Goodbye!")
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        import traceback
        logger.error(traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    main()
