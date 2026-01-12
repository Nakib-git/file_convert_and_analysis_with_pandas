"""
MinIO Connection Test and Setup Guide

This script helps you test your MinIO connection and find credentials.
"""

print("=" * 80)
print("MinIO Setup Guide")
print("=" * 80)
print()
print("Step 1: Get your MinIO Access Key and Secret Key")
print("----------------------------------------------")
print("1. Open MinIO Console in your browser:")
print("   http://192.168.68.61:9001")
print()
print("2. Login with your admin credentials")
print()
print("3. Go to 'Access Keys' or 'Identity' → 'Service Accounts'")
print()
print("4. Either:")
print("   - Use existing root credentials (username/password)")
print("   - Create new Access Key (click 'Create Access Key')")
print()
print("5. Copy:")
print("   - Access Key (like: minioadmin or a long string)")
print("   - Secret Key (like: password or a long string)")
print()
print("=" * 80)
print()

# Ask user if they want to test connection
test_now = input("Do you have your Access Key and Secret Key ready? (y/n): ").strip().lower()

if test_now == 'y':
    print()
    print("Enter your MinIO credentials:")
    print()
    
    endpoint = input("MinIO Endpoint [192.168.68.61:9000]: ").strip() or "192.168.68.61:9000"
    access_key = input("Access Key: ").strip()
    secret_key = input("Secret Key: ").strip()
    bucket = input("Bucket Name [nybsys]: ").strip() or "nybsys"
    
    print()
    print("Testing connection...")
    print()
    
    try:
        import boto3
        from botocore.client import Config
        
        # Create S3 client
        s3_client = boto3.client(
            's3',
            endpoint_url=f"http://{endpoint}",
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            config=Config(signature_version='s3v4')
        )
        
        # Test connection
        response = s3_client.head_bucket(Bucket=bucket)
        
        print("✅ SUCCESS! Connection to MinIO established!")
        print()
        print("Your configuration:")
        print(f"  Endpoint: {endpoint}")
        print(f"  Access Key: {access_key}")
        print(f"  Secret Key: {'*' * len(secret_key)}")
        print(f"  Bucket: {bucket}")
        print()
        print("=" * 80)
        print("Update your .env file:")
        print("=" * 80)
        print(f"MINIO_ENDPOINT={endpoint}")
        print(f"MINIO_ACCESS_KEY={access_key}")
        print(f"MINIO_SECRET_KEY={secret_key}")
        print(f"MINIO_BUCKET={bucket}")
        print(f"MINIO_UPLOAD_PREFIX=test_xml")
        print(f"MINIO_OUTPUT_PREFIX=csv_output")
        print(f"MINIO_SECURE=false")
        print("=" * 80)
        print()
        print("Then run: python run_minio_watcher.py")
        print()
        
    except Exception as e:
        print(f"❌ FAILED: {e}")
        print()
        print("Common issues:")
        print("1. Wrong Access Key or Secret Key")
        print("2. Bucket doesn't exist")
        print("3. MinIO server not running")
        print("4. Firewall blocking port 9000")
        print()
        print("Try these Access Key / Secret Key combinations:")
        print("  - minioadmin / minioadmin (default)")
        print("  - admin / password")
        print("  - Or check your MinIO Console at http://192.168.68.61:9001")
else:
    print()
    print("No problem! Get your credentials from MinIO Console first:")
    print("http://192.168.68.61:9001")
    print()
    print("Then run this script again.")
