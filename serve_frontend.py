#!/usr/bin/env python3
"""
简单的 HTTP 服务器，用于提供前端静态文件。
仅用于开发测试，生产环境应使用 Nginx 或 CDN。
"""
import http.server
import socketserver
import webbrowser
import os

PORT = 8080
DIRECTORY = "web_frontend"

class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=DIRECTORY, **kwargs)

def main():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    
    with socketserver.TCPServer(("", PORT), Handler) as httpd:
        print(f"🚀 Jalur Web Frontend 启动在 http://localhost:{PORT}")
        print(f"📁 服务目录：{DIRECTORY}/")
        print(f"🌐 API 后端：http://localhost:8000/api/v2")
        print()
        print("按 Ctrl+C 停止服务器")
        
        # 自动打开浏览器
        webbrowser.open(f"http://localhost:{PORT}")
        
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n👋 服务器已停止")

if __name__ == "__main__":
    main()