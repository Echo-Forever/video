#!/usr/bin/env python3
"""
测试即梦API连接
使用方法: python3 test_api.py
"""
import requests
import json
import os

# 禁用代理
session = requests.Session()
session.trust_env = False

# 配置
ACCESS_KEY = os.environ.get("JIMENG_ACCESS_KEY", "YOUR_ACCESS_KEY_ID")
SECRET_KEY = os.environ.get("JIMENG_SECRET_KEY", "YOUR_SECRET_ACCESS_KEY")
BASE_URL = os.environ.get("JIMENG_BASE_URL", "https://jimeng.jinritemai.com/api")

def test_api():
    """测试即梦API"""
    print("Testing 即梦 API...")

    # 测试端点
    endpoints = [
        "/v1/text_to_image",
        "/v1/image_to_video",
    ]

    headers = {"Content-Type": "application/json"}

    for endpoint in endpoints:
        url = BASE_URL + endpoint
        print(f"\nTesting: {endpoint}")

        # 尝试不带认证的请求
        try:
            resp = session.post(url, json={"prompt": "test"}, headers=headers, timeout=10)
            print(f"  Status: {resp.status_code}")
            print(f"  Response: {resp.text[:300]}")
        except Exception as e:
            print(f"  Error: {e}")

if __name__ == "__main__":
    # 设置代理
    proxies = {
        "http": os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy"),
        "https": os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    }
    proxies = {k: v for k, v in proxies.items() if v}

    if proxies:
        print(f"Using proxies: {proxies}")
        session.proxies.update(proxies)
    else:
        print("No proxy configured")

    test_api()
