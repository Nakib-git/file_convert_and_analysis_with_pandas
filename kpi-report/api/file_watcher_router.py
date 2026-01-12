"""
File Watcher API Router

Provides REST API endpoints to control and monitor the XML file watcher service
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional, Dict
from services.xml_file_watcher import XMLFileWatcher
import logging
import os

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/fileWatcher", tags=["fileWatcher"])

# Global watcher instance
_watcher_instance: Optional[XMLFileWatcher] = None


def load_config_from_env() -> Dict:
    """Load file watcher configuration from environment variables"""
    return {
        'ftp_host': os.getenv('FTP_HOST'),
        'ftp_username': os.getenv('FTP_USERNAME'),
        'ftp_password': os.getenv('FTP_PASSWORD'),
        'ftp_port': int(os.getenv('FTP_PORT', '21')),
        'ftp_source_directory': os.getenv('FTP_SOURCE_DIR', '/xml_files'),
        'ftp_output_directory': os.getenv('FTP_OUTPUT_DIR', '/csv_files'),
        'folder_source_path': os.getenv('FOLDER_SOURCE_PATH'),
        'folder_output_path': os.getenv('FOLDER_OUTPUT_PATH'),
        'local_tracking_file': os.getenv('TRACKING_FILE', 'processed_files.json'),
        'polling_interval': int(os.getenv('POLLING_INTERVAL', '60')),
        'max_workers': int(os.getenv('MAX_WORKERS', '5')),
        'batch_size': int(os.getenv('BATCH_SIZE', '100')),
        'serial_site_mapping_file': os.getenv('SERIAL_SITE_MAPPING_FILE', 'serial_site_mapping.json')
    }


class FileWatcherStatus(BaseModel):
    """Status response"""
    status: str
    message: str
    is_running: bool
    config: Optional[Dict] = None
    processed_files_count: Optional[int] = None


@router.post("/start", response_model=FileWatcherStatus)
async def start_file_watcher():
    """
    Start the file watcher service
    
    Configuration is loaded from environment variables (.env file).
    This will monitor the FTP server or local folder for new XML files and automatically process them.
    """
    global _watcher_instance
    
    try:
        # Check if already running
        if _watcher_instance and hasattr(_watcher_instance, '_thread') and _watcher_instance._thread and _watcher_instance._thread.is_alive():
            return FileWatcherStatus(
                status="warning",
                message="File watcher is already running",
                is_running=True,
                processed_files_count=len(_watcher_instance.processed_files)
            )
        
        # Load configuration from environment variables
        config = load_config_from_env()
        
        # Create new watcher instance
        _watcher_instance = XMLFileWatcher(
            ftp_host=config['ftp_host'],
            ftp_username=config['ftp_username'],
            ftp_password=config['ftp_password'],
            ftp_port=config['ftp_port'],
            ftp_source_directory=config['ftp_source_directory'],
            ftp_output_directory=config['ftp_output_directory'],
            folder_source_path=config['folder_source_path'],
            folder_output_path=config['folder_output_path'],
            local_tracking_file=config['local_tracking_file'],
            polling_interval=config['polling_interval'],
            max_workers=config['max_workers'],
            batch_size=config['batch_size'],
            serial_site_mapping_file=config['serial_site_mapping_file']
        )
        
        # Start the watcher
        _watcher_instance.start()
        
        return FileWatcherStatus(
            status="success",
            message="File watcher started successfully",
            is_running=True,
            processed_files_count=len(_watcher_instance.processed_files)
        )
        
    except Exception as e:
        logger.error(f"Error starting file watcher: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to start file watcher: {str(e)}")


@router.post("/stop", response_model=FileWatcherStatus)
async def stop_file_watcher():
    """
    Stop the file watcher service
    """
    global _watcher_instance
    
    try:
        if not _watcher_instance:
            return FileWatcherStatus(
                status="warning",
                message="File watcher is not running",
                is_running=False
            )
        
        # Stop the watcher
        _watcher_instance.stop()
        
        processed_count = len(_watcher_instance.processed_files)
        
        return FileWatcherStatus(
            status="success",
            message="File watcher stopped successfully",
            is_running=False,
            processed_files_count=processed_count
        )
        
    except Exception as e:
        logger.error(f"Error stopping file watcher: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to stop file watcher: {str(e)}")


@router.get("/status", response_model=FileWatcherStatus)
async def get_file_watcher_status():
    """
    Get the current status of the file watcher service
    """
    global _watcher_instance
    
    try:
        if not _watcher_instance:
            return FileWatcherStatus(
                status="info",
                message="File watcher has not been started yet",
                is_running=False
            )
        
        is_running = bool(
            hasattr(_watcher_instance, '_thread') and 
            _watcher_instance._thread and 
            _watcher_instance._thread.is_alive()
        )
        
        return FileWatcherStatus(
            status="success" if is_running else "info",
            message=f"File watcher is {'running' if is_running else 'stopped'}",
            is_running=is_running,
            processed_files_count=len(_watcher_instance.processed_files),
            config={
                "ftp_host": _watcher_instance.ftp_host,
                "ftp_source_directory": _watcher_instance.ftp_source_directory,
                "ftp_output_directory": _watcher_instance.ftp_output_directory,
                "polling_interval": _watcher_instance.polling_interval
            }
        )
        
    except Exception as e:
        logger.error(f"Error getting file watcher status: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to get status: {str(e)}")


@router.post("/run-once", response_model=FileWatcherStatus)
async def run_file_watcher_once():
    """
    Run a single scan and process cycle (useful for testing)
    
    Configuration is loaded from environment variables (.env file).
    This will process any new files once and return immediately.
    """
    try:
        # Load configuration from environment variables
        config = load_config_from_env()
        
        # Create temporary watcher instance
        watcher = XMLFileWatcher(
            ftp_host=config['ftp_host'],
            ftp_username=config['ftp_username'],
            ftp_password=config['ftp_password'],
            ftp_port=config['ftp_port'],
            ftp_source_directory=config['ftp_source_directory'],
            ftp_output_directory=config['ftp_output_directory'],
            folder_source_path=config['folder_source_path'],
            folder_output_path=config['folder_output_path'],
            local_tracking_file=config['local_tracking_file'],
            polling_interval=config['polling_interval'],
            max_workers=config['max_workers'],
            batch_size=config['batch_size'],
            serial_site_mapping_file=config['serial_site_mapping_file']
        )
        
        # Run once
        watcher.run_once()
        
        return FileWatcherStatus(
            status="success",
            message="Single scan completed successfully",
            is_running=False,
            processed_files_count=len(watcher.processed_files)
        )
        
    except Exception as e:
        logger.error(f"Error running file watcher once: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to run: {str(e)}")


@router.get("/processed-files")
async def get_processed_files():
    """
    Get list of all processed files
    """
    global _watcher_instance
    
    try:
        if not _watcher_instance:
            return {
                "status": "info",
                "message": "File watcher has not been started yet",
                "processed_files": []
            }
        
        return {
            "status": "success",
            "processed_files": list(_watcher_instance.processed_files),
            "count": len(_watcher_instance.processed_files)
        }
        
    except Exception as e:
        logger.error(f"Error getting processed files: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to get processed files: {str(e)}")


@router.delete("/reset-tracking")
async def reset_tracking():
    """
    Reset the processed files tracking
    
    WARNING: This will cause all files to be processed again!
    """
    global _watcher_instance
    
    try:
        if _watcher_instance:
            _watcher_instance.processed_files.clear()
            _watcher_instance._save_processed_files()
            
            return {
                "status": "success",
                "message": "Processed files tracking has been reset"
            }
        else:
            return {
                "status": "warning",
                "message": "File watcher has not been started yet"
            }
        
    except Exception as e:
        logger.error(f"Error resetting tracking: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to reset tracking: {str(e)}")
