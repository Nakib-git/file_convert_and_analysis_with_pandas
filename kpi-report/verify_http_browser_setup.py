"""
HTTP Browser File Watcher - Setup Verification

This script verifies that the HTTP Browser file watcher is properly configured
and ready to use.
"""

import os
import sys
from pathlib import Path

def check_files():
    """Check if all required files exist"""
    print("=" * 80)
    print("CHECKING FILES")
    print("=" * 80)
    
    required_files = [
        "services/http_browser_file_watcher.py",
        "api/http_browser_router.py",
        "run_http_browser_watcher.py",
        "test_http_browser_watcher.py",
        "HTTP_BROWSER_QUICK_START.md",
        "HTTP_BROWSER_IMPLEMENTATION.md",
        "README_HTTP_BROWSER.md",
        "HTTP_BROWSER_REFERENCE.md",
        ".env",
        "requirements.txt"
    ]
    
    all_exist = True
    for file in required_files:
        exists = Path(file).exists()
        status = "✓" if exists else "✗"
        print(f"{status} {file}")
        if not exists:
            all_exist = False
    
    return all_exist


def check_env_config():
    """Check if .env has required configuration"""
    print("\n" + "=" * 80)
    print("CHECKING CONFIGURATION")
    print("=" * 80)
    
    try:
        from dotenv import load_dotenv
        load_dotenv()
        
        required_vars = [
            "FILE_BROWSER_URL",
            "FILE_BROWSER_USERNAME",
            "FILE_BROWSER_PASSWORD",
            "BROWSER_UPLOAD_DIR",
            "BROWSER_OUTPUT_DIR"
        ]
        
        all_set = True
        for var in required_vars:
            value = os.getenv(var)
            has_value = bool(value and value.strip())
            status = "✓" if has_value else "✗"
            display_value = value if var != "FILE_BROWSER_PASSWORD" else "***"
            print(f"{status} {var} = {display_value if has_value else '(not set)'}")
            if not has_value:
                all_set = False
        
        return all_set
        
    except ImportError:
        print("✗ python-dotenv not installed")
        print("  Install with: pip install python-dotenv")
        return False


def check_dependencies():
    """Check if required packages are installed"""
    print("\n" + "=" * 80)
    print("CHECKING DEPENDENCIES")
    print("=" * 80)
    
    required_packages = [
        ("requests", "requests"),
        ("pandas", "pandas"),
        ("python-dotenv", "dotenv"),
        ("fastapi", "fastapi"),
        ("uvicorn", "uvicorn")
    ]
    
    all_installed = True
    for package_name, import_name in required_packages:
        try:
            __import__(import_name)
            print(f"✓ {package_name}")
        except ImportError:
            print(f"✗ {package_name} (not installed)")
            all_installed = False
    
    if not all_installed:
        print("\nInstall missing packages with:")
        print("  pip install -r requirements.txt")
    
    return all_installed


def check_directories():
    """Check/create required directories"""
    print("\n" + "=" * 80)
    print("CHECKING DIRECTORIES")
    print("=" * 80)
    
    required_dirs = ["logs", "services", "api"]
    
    for dir_name in required_dirs:
        dir_path = Path(dir_name)
        if not dir_path.exists():
            dir_path.mkdir(parents=True, exist_ok=True)
            print(f"✓ Created: {dir_name}")
        else:
            print(f"✓ Exists: {dir_name}")
    
    return True


def check_main_integration():
    """Check if HTTP browser router is integrated in main.py"""
    print("\n" + "=" * 80)
    print("CHECKING MAIN.PY INTEGRATION")
    print("=" * 80)
    
    try:
        with open("main.py", "r") as f:
            content = f.read()
        
        checks = [
            ("http_browser_router import", "http_browser_router" in content),
            ("Router included", "app.include_router(http_browser_router.router)" in content)
        ]
        
        all_ok = True
        for check_name, result in checks:
            status = "✓" if result else "✗"
            print(f"{status} {check_name}")
            if not result:
                all_ok = False
        
        return all_ok
        
    except FileNotFoundError:
        print("✗ main.py not found")
        return False


def print_next_steps(all_checks_passed):
    """Print next steps based on verification results"""
    print("\n" + "=" * 80)
    print("VERIFICATION SUMMARY")
    print("=" * 80)
    
    if all_checks_passed:
        print("✅ All checks passed! HTTP Browser watcher is ready to use.\n")
        print("NEXT STEPS:")
        print("1. Run tests:")
        print("   python test_http_browser_watcher.py")
        print()
        print("2. Start the watcher:")
        print("   python run_http_browser_watcher.py")
        print()
        print("3. Or use the API:")
        print("   uvicorn main:app --reload")
        print("   curl -X POST http://localhost:8000/http-browser/start")
        print()
        print("4. Monitor logs:")
        print("   tail -f logs/http_browser_watcher.log")
        print()
        print("📚 Documentation:")
        print("   - Quick Start: HTTP_BROWSER_QUICK_START.md")
        print("   - Reference: HTTP_BROWSER_REFERENCE.md")
        print("   - Full Guide: README_HTTP_BROWSER.md")
        return 0
    else:
        print("⚠️  Some checks failed. Please fix the issues above.\n")
        print("COMMON FIXES:")
        print("1. Install dependencies:")
        print("   pip install -r requirements.txt")
        print()
        print("2. Configure .env file:")
        print("   Add required FILE_BROWSER_* variables")
        print()
        print("3. Verify file locations:")
        print("   Ensure all files are in the correct directories")
        return 1


def main():
    """Run all verification checks"""
    print("\n" + "=" * 80)
    print("HTTP BROWSER FILE WATCHER - SETUP VERIFICATION")
    print("=" * 80)
    print()
    
    checks = [
        ("Files", check_files),
        ("Directories", check_directories),
        ("Dependencies", check_dependencies),
        ("Configuration", check_env_config),
        ("Main.py Integration", check_main_integration)
    ]
    
    results = []
    for check_name, check_func in checks:
        try:
            result = check_func()
            results.append((check_name, result))
        except Exception as e:
            print(f"\n✗ Error in {check_name}: {e}")
            results.append((check_name, False))
    
    all_passed = all(result for _, result in results)
    
    return print_next_steps(all_passed)


if __name__ == "__main__":
    sys.exit(main())
