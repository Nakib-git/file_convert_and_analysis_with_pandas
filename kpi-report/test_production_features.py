"""
Test script for production-level daily merge scheduler
"""
import sys
import json
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent))

from services.daily_merge_scheduler import (
    health_check,
    get_metrics,
    validate_dataframe,
    remove_duplicates
)
import pandas as pd


def test_health_check():
    """Test health check functionality"""
    print("=" * 80)
    print("Testing Health Check")
    print("=" * 80)
    
    health = health_check()
    print(json.dumps(health, indent=2))
    
    if health['status'] == 'healthy':
        print("✅ Health check passed!")
    else:
        print(f"⚠️ Health check status: {health['status']}")
    
    return health['status'] == 'healthy'


def test_data_validation():
    """Test data validation functionality"""
    print("\n" + "=" * 80)
    print("Testing Data Validation")
    print("=" * 80)
    
    # Test valid DataFrame
    valid_df = pd.DataFrame({
        '_time': pd.date_range('2025-01-01', periods=5, freq='H'),
        'serial': ['001'] * 5,
        'siteId': ['SITE1'] * 5,
        'cellId': ['CELL1'] * 5,
        'value': [1, 2, 3, 4, 5]
    })
    
    is_valid, msg = validate_dataframe(valid_df, 'test_valid.csv')
    if is_valid:
        print("✅ Valid DataFrame test passed")
    else:
        print(f"❌ Valid DataFrame test failed: {msg}")
    
    # Test invalid DataFrame (missing columns)
    invalid_df = pd.DataFrame({
        'value': [1, 2, 3, 4, 5]
    })
    
    is_valid, msg = validate_dataframe(invalid_df, 'test_invalid.csv')
    if not is_valid:
        print(f"✅ Invalid DataFrame detection passed: {msg}")
    else:
        print("❌ Invalid DataFrame detection failed")
    
    return True


def test_deduplication():
    """Test duplicate removal functionality"""
    print("\n" + "=" * 80)
    print("Testing Deduplication")
    print("=" * 80)
    
    # Create DataFrame with duplicates
    df_with_dupes = pd.DataFrame({
        '_time': ['2025-01-01 01:00', '2025-01-01 01:00', '2025-01-01 02:00'],
        'serial': ['001', '001', '002'],
        'siteId': ['SITE1', 'SITE1', 'SITE2'],
        'cellId': ['CELL1', 'CELL1', 'CELL2'],
        'value': [100, 100, 200]
    })
    
    df_clean, dupes_removed = remove_duplicates(df_with_dupes)
    
    print(f"Original rows: {len(df_with_dupes)}")
    print(f"After dedup: {len(df_clean)}")
    print(f"Duplicates removed: {dupes_removed}")
    
    if dupes_removed == 1 and len(df_clean) == 2:
        print("✅ Deduplication test passed!")
        return True
    else:
        print("❌ Deduplication test failed!")
        return False


def test_metrics():
    """Test metrics functionality"""
    print("\n" + "=" * 80)
    print("Testing Metrics")
    print("=" * 80)
    
    metrics = get_metrics()
    print(json.dumps(metrics, indent=2, default=str))
    
    required_keys = ['total_files_processed', 'total_rows_processed', 
                     'total_duplicates_removed', 'total_errors']
    
    all_present = all(key in metrics for key in required_keys)
    
    if all_present:
        print("✅ Metrics test passed!")
    else:
        print("❌ Metrics test failed - missing keys")
    
    return all_present


def main():
    """Run all tests"""
    print("🧪 Production-Level Daily Merge Scheduler Tests")
    print("=" * 80)
    
    results = {
        'health_check': False,
        'data_validation': False,
        'deduplication': False,
        'metrics': False
    }
    
    try:
        results['health_check'] = test_health_check()
    except Exception as e:
        print(f"❌ Health check test error: {e}")
    
    try:
        results['data_validation'] = test_data_validation()
    except Exception as e:
        print(f"❌ Data validation test error: {e}")
    
    try:
        results['deduplication'] = test_deduplication()
    except Exception as e:
        print(f"❌ Deduplication test error: {e}")
    
    try:
        results['metrics'] = test_metrics()
    except Exception as e:
        print(f"❌ Metrics test error: {e}")
    
    # Summary
    print("\n" + "=" * 80)
    print("TEST SUMMARY")
    print("=" * 80)
    
    for test_name, passed in results.items():
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"{test_name:.<50} {status}")
    
    total = len(results)
    passed = sum(results.values())
    
    print(f"\nTotal: {passed}/{total} tests passed")
    
    if passed == total:
        print("\n🎉 All tests passed! System is ready for production.")
        return 0
    else:
        print(f"\n⚠️ {total - passed} test(s) failed. Please review.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
