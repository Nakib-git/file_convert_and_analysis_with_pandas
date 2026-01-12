"""
Test Script for XML File Watcher

This script helps test the file watcher functionality with sample data
"""

import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from typing import Optional
import random


def create_sample_xml(
    serial_number: str = "00103000345",
    site_name: str = "600_2C7AF4",
    begin_time: Optional[datetime] = None,
    num_cells: int = 3
) -> str:
    """
    Create a sample XML file in 3GPP format
    
    Args:
        serial_number: Device serial number
        site_name: Site identifier
        begin_time: Start time for measurements
        num_cells: Number of cells to generate data for
    
    Returns:
        XML content as string
    """
    if begin_time is None:
        begin_time = datetime.now()
    
    end_time = begin_time + timedelta(minutes=5)
    
    # Format times in ISO format with timezone
    begin_str = begin_time.strftime('%Y-%m-%dT%H:%M:%S-06:00')
    end_str = end_time.strftime('%Y-%m-%dT%H:%M:%S-06:00')
    
    # Create XML root
    root = ET.Element('measCollecFile', {
        'xmlns': 'http://www.3gpp.org/ftp/specs/archive/32_series/32.435#measCollec'
    })
    
    # Add file header
    file_header = ET.SubElement(root, 'fileHeader', {
        'fileFormatVersion': '32.435 V10.0',
        'vendorName': 'Test',
        'dnPrefix': ''
    })
    
    ET.SubElement(file_header, 'fileSender', {'localDn': f'serial={serial_number}'})
    ET.SubElement(file_header, 'measCollec', {'beginTime': begin_str})
    
    # Add measurement data
    meas_data = ET.SubElement(root, 'measData')
    meas_info = ET.SubElement(meas_data, 'measInfo')
    
    # Add granularity period
    ET.SubElement(meas_info, 'granPeriod', {
        'duration': 'PT300S',
        'endTime': end_str,
        'beginTime': begin_str
    })
    
    # Add measurement types (counters)
    counters = [
        'RRC.AttConnEstab',
        'RRC.SuccConnEstab',
        'ERAB.NbrSuccEstab',
        'ERAB.NbrAttEstab',
        'CONTEXT.AttRel.Normal',
        'CONTEXT.AttRel.Abnormal',
        'PDCP.UpOctDl',
        'PDCP.UpOctUl',
        'RRC.ConnMax',
        'RRC.ConnMean'
    ]
    
    for i, counter in enumerate(counters, start=1):
        ET.SubElement(meas_info, 'measType', {'p': str(i)}).text = counter
    
    # Add measurement values for each cell
    # Using realistic cellIdentity values (starting from 26523429)
    base_cell_id = 26523429
    for i in range(num_cells):
        cell_id = base_cell_id + i
        meas_value = ET.SubElement(meas_info, 'measValue')
        
        # Add measObjLdn with cell identity in CellIdentity=XXXXXX format
        ldn = f'CellIdentity={cell_id},SctpAssoc=1'
        ET.SubElement(meas_value, 'measObjLdn').text = ldn
        
        # Add counter values (random data for testing)
        counter_values = {
            '1': str(random.randint(80, 120)),   # RRC.AttConnEstab
            '2': str(random.randint(75, 115)),   # RRC.SuccConnEstab
            '3': str(random.randint(60, 100)),   # ERAB.NbrSuccEstab
            '4': str(random.randint(65, 105)),   # ERAB.NbrAttEstab
            '5': str(random.randint(80, 120)),   # CONTEXT.AttRel.Normal
            '6': str(random.randint(0, 5)),      # CONTEXT.AttRel.Abnormal
            '7': str(random.randint(1000000, 5000000)),  # PDCP.UpOctDl
            '8': str(random.randint(500000, 2000000)),   # PDCP.UpOctUl
            '9': str(random.randint(10, 50)),    # RRC.ConnMax
            '10': str(random.randint(5, 30))     # RRC.ConnMean
        }
        
        for pos, value in counter_values.items():
            ET.SubElement(meas_value, 'r', {'p': pos}).text = value
    
    # Add file footer
    file_footer = ET.SubElement(root, 'fileFooter')
    ET.SubElement(file_footer, 'measCollec', {'endTime': end_str})
    
    # Convert to string with XML declaration
    xml_str = ET.tostring(root, encoding='unicode')
    return f'<?xml version="1.0" encoding="UTF-8"?>\n{xml_str}'


def create_filename(serial_number: str, site_name: str, begin_time: datetime) -> str:
    """
    Create filename in expected format
    
    Format: A{YYYYMMDD}.{HHMM}--{start_code}-{end_code}--{site_name}.{serial_number}
    """
    date_str = begin_time.strftime('%Y%m%d')
    time_str = begin_time.strftime('%H%M')
    
    # Calculate end time (5 minutes later)
    end_time = begin_time + timedelta(minutes=5)
    end_time_str = end_time.strftime('%H%M')
    
    filename = f'A{date_str}.{time_str}--600-{end_time_str}--{site_name}.{serial_number}'
    
    return filename


def generate_test_files(output_dir: str = './test_xml_files', num_files: int = 5):
    """
    Generate multiple test XML files
    
    Args:
        output_dir: Directory to save test files
        num_files: Number of test files to generate
    """
    from pathlib import Path
    
    output_path = Path(output_dir)
    output_path.mkdir(exist_ok=True)
    
    print(f"Generating {num_files} test XML files in {output_dir}")
    
    # Base time
    base_time = datetime(2025, 12, 27, 0, 0, 0)
    
    for i in range(num_files):
        # Increment time by 5 minutes for each file
        file_time = base_time + timedelta(minutes=5 * i)
        
        # Generate XML content
        xml_content = create_sample_xml(
            serial_number="00103000345",
            site_name="600_2C7AF4",
            begin_time=file_time,
            num_cells=3
        )
        
        # Create filename
        filename = create_filename("00103000345", "600_2C7AF4", file_time)
        filepath = output_path / f"{filename}.xml"
        
        # Save file
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(xml_content)
        
        print(f"  Created: {filepath.name}")
    
    print(f"\nTest files generated successfully!")
    print(f"You can now upload these files to your FTP server for testing.")


def test_parse_filename():
    """Test filename parsing"""
    from services.xml_file_watcher import XMLFileWatcher
    
    watcher = XMLFileWatcher(
        ftp_host="test",
        ftp_username="test",
        ftp_password="test"
    )
    
    test_filename = "A20251227.0000--600-0005--600_2C7AF4.00103000345.xml"
    
    print(f"Testing filename parsing: {test_filename}")
    result = watcher._parse_filename(test_filename)
    
    if result:
        print(f"  Serial Number: {result['serial_number']}")
        print(f"  Site Name: {result['site_name']}")
        print(f"  Date: {result['date_str']}")
        print(f"  Start Time: {result['start_time']}")
    else:
        print("  Failed to parse filename")


def test_parse_xml():
    """Test XML parsing"""
    from services.xml_file_watcher import XMLFileWatcher
    import pandas as pd
    
    watcher = XMLFileWatcher(
        ftp_host="test",
        ftp_username="test",
        ftp_password="test"
    )
    
    print("Testing XML parsing...")
    
    # Generate sample XML
    xml_content = create_sample_xml(num_cells=2)
    xml_bytes = xml_content.encode('utf-8')
    
    # Parse XML
    df, datetime_info = watcher._parse_xml_content(xml_bytes)
    
    if df is not None:
        print(f"  Successfully parsed XML")
        print(f"  Rows: {len(df)}")
        print(f"  Columns: {len(df.columns)}")
        print(f"  Cell Identities: {df['cellIdentity'].unique()}")
        print(f"  DateTime Info: {datetime_info}")
        print(f"\nSample data:")
        print(df.head())
    else:
        print("  Failed to parse XML")


if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1:
        command = sys.argv[1]
        
        if command == "generate":
            num_files = int(sys.argv[2]) if len(sys.argv) > 2 else 5
            output_dir = sys.argv[3] if len(sys.argv) > 3 else './test_xml_files'
            generate_test_files(output_dir, num_files)
        elif command == "test-filename":
            test_parse_filename()
        elif command == "test-xml":
            test_parse_xml()
        else:
            print(f"Unknown command: {command}")
            print("Usage:")
            print("  python test_file_watcher.py generate [num_files] [output_dir]")
            print("  python test_file_watcher.py test-filename")
            print("  python test_file_watcher.py test-xml")
    else:
        print("XML File Watcher Test Script")
        print("\nUsage:")
        print("  python test_file_watcher.py generate [num_files] [output_dir]")
        print("    Generate test XML files")
        print("\n  python test_file_watcher.py test-filename")
        print("    Test filename parsing")
        print("\n  python test_file_watcher.py test-xml")
        print("    Test XML parsing")
        print("\nExamples:")
        print("  python test_file_watcher.py generate 10")
        print("  python test_file_watcher.py generate 5 ./my_test_files")
        print("  python test_file_watcher.py test-filename")
