"""
Inspect MinIO XML file to see what counters it contains
"""
import boto3
from botocore.client import Config
from dotenv import load_dotenv
import os
import xml.etree.ElementTree as ET

load_dotenv()

# MinIO config
endpoint = os.getenv('MINIO_ENDPOINT')
access_key = os.getenv('MINIO_ACCESS_KEY')
secret_key = os.getenv('MINIO_SECRET_KEY')
bucket = os.getenv('MINIO_BUCKET')
prefix = os.getenv('MINIO_UPLOAD_PREFIX')

# Create S3 client
s3_client = boto3.client(
    's3',
    endpoint_url=f"http://{endpoint}",
    aws_access_key_id=access_key,
    aws_secret_access_key=secret_key,
    config=Config(signature_version='s3v4')
)

# Get first XML file
print("Fetching file list...")
response = s3_client.list_objects_v2(Bucket=bucket, Prefix=f"{prefix}/", MaxKeys=1)

if 'Contents' not in response:
    print("No files found!")
    exit(1)

first_file_key = response['Contents'][0]['Key']
filename = first_file_key.split('/')[-1]

print(f"\nInspecting: {filename}")
print("=" * 80)

# Download file
obj = s3_client.get_object(Bucket=bucket, Key=first_file_key)
xml_content = obj['Body'].read().decode('utf-8')

print(f"File size: {len(xml_content)} bytes")
print()

# Parse XML
try:
    root = ET.fromstring(xml_content)
    
    # Show XML structure
    print("XML Root Tag:", root.tag)
    print()
    
    # Find measInfo elements
    meas_infos = root.findall('.//{*}measInfo')
    print(f"Found {len(meas_infos)} measInfo elements")
    print()
    
    if meas_infos:
        # Show structure of first measInfo
        first_meas = meas_infos[0]
        print("Structure of first measInfo:")
        print("-" * 80)
        for child in first_meas:
            tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
            text_preview = (child.text[:50] + '...') if child.text and len(child.text) > 50 else child.text
            print(f"  <{tag}> = {text_preview}")
        print()
        
        # Try to find measTypes
        meas_types_elem = first_meas.find('{*}measTypes')
        
        if meas_types_elem is not None and meas_types_elem.text:
            counters = meas_types_elem.text.strip().split()
            print(f"Counters in this file ({len(counters)} total):")
            print("-" * 80)
            for i, counter in enumerate(counters, 1):
                print(f"{i:3}. {counter}")
            
            print()
            print("=" * 80)
            print("Expected counters (in COUNTER_AGGREGATION):")
            print("-" * 80)
            expected = [
                "RRC.SuccConnEstab", "RRC.AttConnEstab", "CONTEXT.AttRel.Abnormal",
                "CONTEXT.AttRel.Normal", "ERAB.NbrSuccEstab", "ERAB.EstabAddSuccNbr.1",
                "ERAB.EstabAddSuccNbr.2", "ERAB.EstabAddSuccNbr.3", "ERAB.EstabAddSuccNbr.4",
                "ERAB.EstabAddSuccNbr.5", "ERAB.EstabAddSuccNbr.6", "ERAB.EstabAddSuccNbr.7",
                "ERAB.EstabAddSuccNbr.8", "ERAB.EstabAddSuccNbr.9", "ERAB.EstabAddSuccNbr.10",
                "ERAB.NbrReqRelEnb.Normal", "ERAB.NbrSuccRelEnb.Normal",
                "ERAB.NbrReqRelEnb.Abnormal", "ERAB.NbrSuccRelEnb.Abnormal",
                "ERAB.AttMod.Qos", "ERAB.SuccMod.Qos", "RRU.RSSIMax.Path_1",
                "RRU.RSSIMax.Path_2", "RRU.RSSI.Path_1", "RRU.RSSI.Path_2",
                "ERAB.SessionTime.Volte"
            ]
            for i, counter in enumerate(expected, 1):
                in_file = "✅" if counter in counters else "❌"
                print(f"{in_file} {counter}")
            
            # Count matches
            matches = sum(1 for c in expected if c in counters)
            print()
            print(f"Matches: {matches}/{len(expected)} expected counters found")
            
            if matches == 0:
                print()
                print("⚠️  WARNING: NO expected counters found in this file!")
                print("This is why all files are being skipped.")
                print()
                print("Solution:")
                print("1. Check if these are the correct XML files")
                print("2. Or update COUNTER_AGGREGATION in minio_file_watcher.py")
                print("   to include the actual counter names from your files")
        else:
            print("No measTypes found in measInfo")
    else:
        print("No measInfo elements found - file may be empty or wrong format")
    
except Exception as e:
    print(f"Error parsing XML: {e}")
    print()
    print("First 500 characters of file:")
    print("-" * 80)
    print(xml_content[:500])
