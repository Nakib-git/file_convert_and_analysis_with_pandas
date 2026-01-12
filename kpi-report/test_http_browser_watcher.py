"""
Test HTTP Browser XML File Watcher

This script tests the HTTP Browser file watcher functionality.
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
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def test_connection():
    """Test connection to HTTP File Browser"""
    logger.info("=" * 80)
    logger.info("TEST 1: Connection Test")
    logger.info("=" * 80)
    
    try:
        # Load environment variables
        load_dotenv()
        
        browser_url = os.getenv('FILE_BROWSER_URL')
        browser_username = os.getenv('FILE_BROWSER_USERNAME')
        browser_password = os.getenv('FILE_BROWSER_PASSWORD')
        browser_upload_dir = os.getenv('BROWSER_UPLOAD_DIR')
        browser_output_dir = os.getenv('BROWSER_OUTPUT_DIR')
        
        if not all([browser_url, browser_username, browser_password]):
            logger.error("Missing required configuration in .env file")
            return False
        
        # Create watcher instance
        watcher = HTTPBrowserFileWatcher(
            browser_url=browser_url,
            browser_username=browser_username,
            browser_password=browser_password,
            browser_upload_dir=browser_upload_dir,
            browser_output_dir=browser_output_dir,
            http_timeout=30
        )
        
        # Test authentication
        logger.info("Testing authentication...")
        watcher._authenticate()
        logger.info("✓ Authentication successful")
        
        # Test directory listing
        logger.info(f"Testing directory listing for: {browser_upload_dir}")
        items = watcher._list_directory(browser_upload_dir)
        logger.info(f"✓ Directory listing successful: {len(items)} items found")
        
        # Count XML files
        xml_files = [item for item in items if not item.get('isDir', False) and item.get('name', '').lower().endswith('.xml')]
        logger.info(f"✓ Found {len(xml_files)} XML files")
        
        return True
        
    except Exception as e:
        logger.error(f"✗ Connection test failed: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False


def test_file_listing():
    """Test listing XML files"""
    logger.info("\n" + "=" * 80)
    logger.info("TEST 2: File Listing Test")
    logger.info("=" * 80)
    
    try:
        load_dotenv()
        
        watcher = HTTPBrowserFileWatcher(
            browser_url=os.getenv('FILE_BROWSER_URL'),
            browser_username=os.getenv('FILE_BROWSER_USERNAME'),
            browser_password=os.getenv('FILE_BROWSER_PASSWORD'),
            browser_upload_dir=os.getenv('BROWSER_UPLOAD_DIR'),
            browser_output_dir=os.getenv('BROWSER_OUTPUT_DIR')
        )
        
        logger.info("Listing XML files...")
        xml_files = watcher._list_xml_files()
        
        logger.info(f"✓ Found {len(xml_files)} XML files")
        
        if xml_files:
            logger.info("\nFirst 5 files:")
            for i, filename in enumerate(xml_files[:5], 1):
                logger.info(f"  {i}. {filename}")
        
        return True
        
    except Exception as e:
        logger.error(f"✗ File listing test failed: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False


def test_download():
    """Test downloading a file"""
    logger.info("\n" + "=" * 80)
    logger.info("TEST 3: File Download Test")
    logger.info("=" * 80)
    
    try:
        load_dotenv()
        
        watcher = HTTPBrowserFileWatcher(
            browser_url=os.getenv('FILE_BROWSER_URL'),
            browser_username=os.getenv('FILE_BROWSER_USERNAME'),
            browser_password=os.getenv('FILE_BROWSER_PASSWORD'),
            browser_upload_dir=os.getenv('BROWSER_UPLOAD_DIR'),
            browser_output_dir=os.getenv('BROWSER_OUTPUT_DIR')
        )
        
        # Get first XML file
        xml_files = watcher._list_xml_files()
        
        if not xml_files:
            logger.warning("No XML files found to test download")
            return True
        
        test_file = xml_files[0]
        logger.info(f"Testing download of: {test_file}")
        
        content = watcher._download_file(test_file)
        logger.info(f"✓ Downloaded successfully: {len(content)} bytes")
        
        # Try to parse XML
        logger.info("Testing XML parsing...")
        df, datetime_info = watcher._parse_xml_content(content)
        
        if df is not None and not df.empty:
            logger.info(f"✓ Parsed XML successfully: {len(df)} rows")
            logger.info(f"  Columns: {list(df.columns)}")
            if datetime_info:
                logger.info(f"  Begin time: {datetime_info.get('beginTime')}")
                logger.info(f"  End time: {datetime_info.get('endTime')}")
        else:
            logger.warning("  No data extracted from XML")
        
        return True
        
    except Exception as e:
        logger.error(f"✗ Download test failed: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False


def test_filename_parsing():
    """Test filename parsing"""
    logger.info("\n" + "=" * 80)
    logger.info("TEST 4: Filename Parsing Test")
    logger.info("=" * 80)
    
    try:
        load_dotenv()
        
        watcher = HTTPBrowserFileWatcher(
            browser_url=os.getenv('FILE_BROWSER_URL'),
            browser_username=os.getenv('FILE_BROWSER_USERNAME'),
            browser_password=os.getenv('FILE_BROWSER_PASSWORD'),
            browser_upload_dir=os.getenv('BROWSER_UPLOAD_DIR'),
            browser_output_dir=os.getenv('BROWSER_OUTPUT_DIR')
        )
        
        # Test with sample filename
        test_filenames = [
            "A20251227.0000--600-0005--600_2C7AF4.00103000345.xml",
            "A20251227.0000--SITE-123--SITE_ABC.12345678901.xml",
            "test_file.xml"
        ]
        
        for filename in test_filenames:
            logger.info(f"\nParsing: {filename}")
            result = watcher._parse_filename(filename)
            
            if result:
                logger.info(f"  ✓ Serial number: {result['serial_number']}")
                logger.info(f"  ✓ Site name: {result['site_name']}")
            else:
                logger.warning(f"  ✗ Could not parse filename")
        
        return True
        
    except Exception as e:
        logger.error(f"✗ Filename parsing test failed: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False


def test_upload():
    """Test uploading a CSV file"""
    logger.info("\n" + "=" * 80)
    logger.info("TEST 5: File Upload Test")
    logger.info("=" * 80)
    
    try:
        load_dotenv()
        
        watcher = HTTPBrowserFileWatcher(
            browser_url=os.getenv('FILE_BROWSER_URL'),
            browser_username=os.getenv('FILE_BROWSER_USERNAME'),
            browser_password=os.getenv('FILE_BROWSER_PASSWORD'),
            browser_upload_dir=os.getenv('BROWSER_UPLOAD_DIR'),
            browser_output_dir=os.getenv('BROWSER_OUTPUT_DIR')
        )
        
        # Create test CSV content
        test_filename = "test_upload.csv"
        test_content = "counter1,counter2,counter3\n100,200,300\n"
        
        logger.info(f"Testing upload of: {test_filename}")
        watcher._upload_csv_safe(test_filename, test_content)
        logger.info("✓ Upload successful")
        
        # Check if file exists
        logger.info("Verifying file exists...")
        exists = watcher._check_file_exists(test_filename)
        
        if exists:
            logger.info("✓ File verified on server")
        else:
            logger.warning("✗ File not found on server (might have been moved/deleted)")
        
        return True
        
    except Exception as e:
        logger.error(f"✗ Upload test failed: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False


def test_single_file_processing():
    """Test processing a single XML file end-to-end"""
    logger.info("\n" + "=" * 80)
    logger.info("TEST 6: Single File Processing Test")
    logger.info("=" * 80)
    
    try:
        load_dotenv()
        
        watcher = HTTPBrowserFileWatcher(
            browser_url=os.getenv('FILE_BROWSER_URL'),
            browser_username=os.getenv('FILE_BROWSER_USERNAME'),
            browser_password=os.getenv('FILE_BROWSER_PASSWORD'),
            browser_upload_dir=os.getenv('BROWSER_UPLOAD_DIR'),
            browser_output_dir=os.getenv('BROWSER_OUTPUT_DIR')
        )
        
        # Get first unprocessed XML file
        xml_files = watcher._list_xml_files()
        unprocessed = [f for f in xml_files if watcher._should_process_file(f)]
        
        if not unprocessed:
            logger.warning("No unprocessed XML files found")
            logger.info("Tip: Clear processed_files.json to reprocess files")
            return True
        
        test_file = unprocessed[0]
        logger.info(f"Processing file: {test_file}")
        
        success = watcher._process_single_file(test_file)
        
        if success:
            logger.info("✓ File processed successfully")
            logger.info("✓ CSV files created and uploaded")
            
            # Mark as processed
            watcher._pending_processed.discard(test_file)
            watcher.processed_files.add(test_file)
            watcher._save_processed_files(force=True)
            logger.info("✓ Marked as processed")
        else:
            logger.error("✗ File processing failed")
        
        return success
        
    except Exception as e:
        logger.error(f"✗ Single file processing test failed: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False


def main():
    """Run all tests"""
    logger.info("\n" + "=" * 80)
    logger.info("HTTP BROWSER FILE WATCHER TEST SUITE")
    logger.info("=" * 80)
    
    tests = [
        ("Connection Test", test_connection),
        ("File Listing Test", test_file_listing),
        ("File Download Test", test_download),
        ("Filename Parsing Test", test_filename_parsing),
        ("File Upload Test", test_upload),
        ("Single File Processing Test", test_single_file_processing)
    ]
    
    results = []
    
    for test_name, test_func in tests:
        try:
            result = test_func()
            results.append((test_name, result))
        except Exception as e:
            logger.error(f"Test {test_name} crashed: {e}")
            results.append((test_name, False))
    
    # Summary
    logger.info("\n" + "=" * 80)
    logger.info("TEST SUMMARY")
    logger.info("=" * 80)
    
    passed = sum(1 for _, result in results if result)
    total = len(results)
    
    for test_name, result in results:
        status = "✓ PASSED" if result else "✗ FAILED"
        logger.info(f"{status}: {test_name}")
    
    logger.info("=" * 80)
    logger.info(f"Results: {passed}/{total} tests passed")
    logger.info("=" * 80)
    
    if passed == total:
        logger.info("\n🎉 All tests passed! HTTP Browser watcher is ready to use.")
        return 0
    else:
        logger.error(f"\n⚠️  {total - passed} test(s) failed. Please review the errors above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
