"""
Test File Browser authentication
"""
import requests
import json
from dotenv import load_dotenv
import os

load_dotenv()

browser_url = os.getenv('FILE_BROWSER_URL').rstrip('/')
username = os.getenv('FILE_BROWSER_USERNAME')
password = os.getenv('FILE_BROWSER_PASSWORD')

print(f"Testing authentication to: {browser_url}")
print(f"Username: {username}")
print(f"Password: {'*' * len(password)}")
print()

# Test 1: Try with JSON payload
print("Test 1: JSON payload")
try:
    response = requests.post(
        f"{browser_url}/api/login",
        json={"username": username, "password": password},
        timeout=10
    )
    print(f"Status: {response.status_code}")
    print(f"Response: {response.text[:200]}")
    print()
except Exception as e:
    print(f"Error: {e}")
    print()

# Test 2: Try with form data
print("Test 2: Form data")
try:
    response = requests.post(
        f"{browser_url}/api/login",
        data={"username": username, "password": password},
        timeout=10
    )
    print(f"Status: {response.status_code}")
    print(f"Response: {response.text[:200]}")
    print()
except Exception as e:
    print(f"Error: {e}")
    print()

# Test 3: Try with Content-Type header
print("Test 3: JSON with explicit Content-Type")
try:
    response = requests.post(
        f"{browser_url}/api/login",
        json={"username": username, "password": password},
        headers={"Content-Type": "application/json"},
        timeout=10
    )
    print(f"Status: {response.status_code}")
    print(f"Response: {response.text[:200]}")
    print()
except Exception as e:
    print(f"Error: {e}")
    print()

# Test 4: Check if server is reachable
print("Test 4: Server health check")
try:
    response = requests.get(f"{browser_url}/", timeout=10)
    print(f"Status: {response.status_code}")
    print(f"Server is reachable")
except Exception as e:
    print(f"Error: {e}")
