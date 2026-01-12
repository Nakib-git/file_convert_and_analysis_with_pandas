"""
API Router for HTTP File Browser XML File Watcher

This module provides REST API endpoints to control and monitor the HTTP File Browser
XML file watcher service.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional, Dict
import logging
import os
from dotenv import load_dotenv

# Import the HTTP Browser File Watcher
from services.http_browser_file_watcher import HTTPBrowserFileWatcher

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Create router
router = APIRouter(prefix="/http-browser", tags=["HTTP Browser File Watcher"])

# Global watcher instance
_watcher_instance: Optional[HTTPBrowserFileWatcher] = None


class WatcherConfig(BaseModel):
    """Configuration for HTTP Browser File Watcher"""
    browser_url: Optional[str] = None
    browser_username: Optional[str] = None
    browser_password: Optional[str] = None
    browser_upload_dir: Optional[str] = None
    browser_output_dir: Optional[str] = None
    http_timeout: Optional[int] = 30
    polling_interval: Optional[int] = 60
    max_workers: Optional[int] = 3
    batch_size: Optional[int] = 25
    start_time: Optional[str] = None


class StatusResponse(BaseModel):
    """Response model for status endpoint"""
    running: bool
    processed_files_count: int
    pending_files_count: int
    message: str


def get_watcher() -> HTTPBrowserFileWatcher:
    """Get or create the global watcher instance"""
    global _watcher_instance
    
    if _watcher_instance is None:
        # Load configuration from environment
        browser_url = os.getenv('FILE_BROWSER_URL')
        browser_username = os.getenv('FILE_BROWSER_USERNAME')
        browser_password = os.getenv('FILE_BROWSER_PASSWORD')
        browser_upload_dir = os.getenv('BROWSER_UPLOAD_DIR')
        browser_output_dir = os.getenv('BROWSER_OUTPUT_DIR')
        http_timeout = int(os.getenv('HTTP_TIMEOUT', '30'))
        
        if not all([browser_url, browser_username, browser_password, browser_upload_dir, browser_output_dir]):
            raise HTTPException(
                status_code=500,
                detail="HTTP Browser configuration not found in environment variables"
            )
        
        _watcher_instance = HTTPBrowserFileWatcher(
            browser_url=browser_url,
            browser_username=browser_username,
            browser_password=browser_password,
            browser_upload_dir=browser_upload_dir,
            browser_output_dir=browser_output_dir,
            http_timeout=http_timeout,
            max_workers=3,
            batch_size=25
        )
        
        logger.info("Created new HTTP Browser file watcher instance")
    
    return _watcher_instance


@router.post("/start")
async def start_watcher(config: Optional[WatcherConfig] = None):
    """
    Start the HTTP Browser file watcher
    
    If config is provided, it will override environment variables.
    Otherwise, configuration is loaded from .env file.
    """
    try:
        global _watcher_instance
        
        # If config provided, create new instance with custom config
        if config and (config.browser_url or config.browser_username):
            browser_url = config.browser_url or os.getenv('FILE_BROWSER_URL')
            browser_username = config.browser_username or os.getenv('FILE_BROWSER_USERNAME')
            browser_password = config.browser_password or os.getenv('FILE_BROWSER_PASSWORD')
            browser_upload_dir = config.browser_upload_dir or os.getenv('BROWSER_UPLOAD_DIR')
            browser_output_dir = config.browser_output_dir or os.getenv('BROWSER_OUTPUT_DIR')
            
            _watcher_instance = HTTPBrowserFileWatcher(
                browser_url=browser_url,
                browser_username=browser_username,
                browser_password=browser_password,
                browser_upload_dir=browser_upload_dir,
                browser_output_dir=browser_output_dir,
                http_timeout=config.http_timeout or 30,
                polling_interval=config.polling_interval or 60,
                max_workers=config.max_workers or 3,
                batch_size=config.batch_size or 25,
                start_time=config.start_time
            )
        else:
            # Use existing or create new with env config
            watcher = get_watcher()
        
        watcher = _watcher_instance
        
        if watcher.is_running():
            return {
                "status": "already_running",
                "message": "HTTP Browser file watcher is already running"
            }
        
        # Start the watcher in background thread
        watcher.start()
        
        return {
            "status": "started",
            "message": "HTTP Browser file watcher started successfully",
            "config": {
                "browser_url": watcher.browser_url,
                "upload_dir": watcher.browser_upload_dir,
                "output_dir": watcher.browser_output_dir,
                "polling_interval": watcher.polling_interval,
                "max_workers": watcher.max_workers,
                "batch_size": watcher.batch_size
            }
        }
        
    except Exception as e:
        logger.error(f"Error starting watcher: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/stop")
async def stop_watcher():
    """Stop the HTTP Browser file watcher"""
    try:
        watcher = get_watcher()
        
        if not watcher.is_running():
            return {
                "status": "not_running",
                "message": "HTTP Browser file watcher is not running"
            }
        
        watcher.stop()
        
        return {
            "status": "stopped",
            "message": "HTTP Browser file watcher stopped successfully"
        }
        
    except Exception as e:
        logger.error(f"Error stopping watcher: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/status", response_model=StatusResponse)
async def get_status():
    """Get the current status of the HTTP Browser file watcher"""
    try:
        watcher = get_watcher()
        
        return StatusResponse(
            running=watcher.is_running(),
            processed_files_count=len(watcher.processed_files),
            pending_files_count=len(watcher._pending_processed),
            message="HTTP Browser file watcher status retrieved successfully"
        )
        
    except Exception as e:
        logger.error(f"Error getting status: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/config")
async def get_config():
    """Get the current configuration of the HTTP Browser file watcher"""
    try:
        watcher = get_watcher()
        
        return {
            "browser_url": watcher.browser_url,
            "browser_upload_dir": watcher.browser_upload_dir,
            "browser_output_dir": watcher.browser_output_dir,
            "http_timeout": watcher.http_timeout,
            "polling_interval": watcher.polling_interval,
            "max_workers": watcher.max_workers,
            "batch_size": watcher.batch_size,
            "tracking_file": watcher.local_tracking_file,
            "mapping_file": watcher.serial_site_mapping_file
        }
        
    except Exception as e:
        logger.error(f"Error getting config: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/processed-files")
async def get_processed_files(limit: int = 100):
    """Get list of processed files"""
    try:
        watcher = get_watcher()
        
        processed_list = sorted(list(watcher.processed_files))
        
        return {
            "total": len(processed_list),
            "files": processed_list[-limit:] if limit > 0 else processed_list,
            "showing": min(limit, len(processed_list)) if limit > 0 else len(processed_list)
        }
        
    except Exception as e:
        logger.error(f"Error getting processed files: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/processed-files")
async def clear_processed_files():
    """Clear the list of processed files (use with caution!)"""
    try:
        watcher = get_watcher()
        
        if watcher.is_running():
            raise HTTPException(
                status_code=400,
                detail="Cannot clear processed files while watcher is running. Stop it first."
            )
        
        count = len(watcher.processed_files)
        watcher.processed_files.clear()
        watcher._save_processed_files(force=True)
        
        return {
            "status": "cleared",
            "message": f"Cleared {count} processed files from tracking",
            "files_cleared": count
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error clearing processed files: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/test-connection")
async def test_connection():
    """Test connection to HTTP File Browser server"""
    try:
        watcher = get_watcher()
        
        # Try to authenticate
        watcher._authenticate()
        
        # Try to list directory
        items = watcher._list_directory(watcher.browser_upload_dir)
        
        return {
            "status": "success",
            "message": "Successfully connected to HTTP File Browser",
            "upload_dir": watcher.browser_upload_dir,
            "files_found": len([item for item in items if not item.get('isDir', False)])
        }
        
    except Exception as e:
        logger.error(f"Connection test failed: {e}")
        raise HTTPException(status_code=500, detail=f"Connection test failed: {str(e)}")
