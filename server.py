#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
互帮医 - 就医帮扶平台  Web服务器
==================================
局域网访问：  python server.py
公网访问：    python server.py --public    （任何人只要有链接就能打开）

数据存储在服务端 help_data.json 中，所有用户共享数据。

启动方式：
    python server.py                  # 局域网模式，端口 8080
    python server.py --public         # 公网模式（自动生成公网链接）
    python server.py --port 9000      # 自定义端口
    python server.py --public --port 8080
"""

import http.server
import json
import os
import sys
import socket
import argparse
import subprocess
import re
import urllib.parse
from pathlib import Path

# ==================== 配置 ====================
ROOT_DIR = Path(__file__).parent.resolve()
DATA_FILE = ROOT_DIR / "help_data.json"
HTML_FILE = ROOT_DIR / "互帮医.html"

# 初始数据模板
DEFAULT_DATA = {
    "user_info": {},
    "help_orders": [],
    "report_list": [],
    "vote_list": [],
    "shared_posts": [],
    "order_id_auto": 1001,
    "report_id_auto": 2001,
    "post_id_auto": 3001,
}


# ==================== 数据管理 ====================
def load_data():
    """从 JSON 文件加载数据"""
    if DATA_FILE.exists():
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            pass
    # 不存在或损坏则返回默认数据并保存
    save_data(DEFAULT_DATA)
    return dict(DEFAULT_DATA)


def save_data(data):
    """保存数据到 JSON 文件"""
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ==================== HTTP 请求处理器 ====================
class HubangyiHandler(http.server.BaseHTTPRequestHandler):
    """处理 HTTP 请求"""

    # 缓存 HTML 内容
    _html_cache = None
    _html_mtime = 0

    def log_message(self, format, *args):
        """自定义日志格式"""
        print(f"[{self.client_address[0]}] {args[0]}")

    # ---------- 路由分发 ----------
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"

        if path == "/" or path == "/index.html":
            self._serve_html()
        elif path == "/api/data":
            self._api_get_data()
        elif path == "/api/status":
            self._api_status()
        else:
            self._send_error(404, "Not Found")

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"

        if path == "/api/data":
            self._api_save_data()
        else:
            self._send_error(404, "Not Found")

    # ---------- 静态文件 ----------
    def _serve_html(self):
        """返回 HTML 文件（带缓存）"""
        try:
            mtime = HTML_FILE.stat().st_mtime
            if self._html_cache is None or mtime > self._html_mtime:
                with open(HTML_FILE, "r", encoding="utf-8") as f:
                    self._html_cache = f.read()
                self._html_mtime = mtime
                print(f"[server] HTML 已加载 ({len(self._html_cache)} 字节)")

            body = self._html_cache.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(body)
        except FileNotFoundError:
            self._send_error(500, "HTML 文件未找到，请确保 互帮医.html 在同一目录")

    # ---------- API ----------
    def _api_get_data(self):
        """GET /api/data — 获取全部数据"""
        data = load_data()
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send_json(200, body)

    def _api_save_data(self):
        """POST /api/data — 保存全部数据"""
        try:
            content_len = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(content_len)
            new_data = json.loads(raw.decode("utf-8"))

            # 基本验证：必须包含核心字段
            required_keys = ["user_info", "help_orders", "report_list",
                             "vote_list", "shared_posts",
                             "order_id_auto", "report_id_auto", "post_id_auto"]
            for key in required_keys:
                if key not in new_data:
                    self._send_json(400, json.dumps(
                        {"error": f"缺少字段: {key}"}).encode("utf-8"))
                    return

            save_data(new_data)
            self._send_json(200, b'{"ok":true}')
            print(f"[server] 数据已保存 (用户:{len(new_data.get('user_info',{}))}, "
                  f"订单:{len(new_data.get('help_orders',[]))}, "
                  f"帖子:{len(new_data.get('shared_posts',[]))})")
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            self._send_json(400, json.dumps({"error": f"JSON 解析失败: {e}"}).encode("utf-8"))

    def _api_status(self):
        """GET /api/status — 服务器状态"""
        data = load_data()
        info = {
            "users": len(data.get("user_info", {})),
            "orders": len(data.get("help_orders", [])),
            "reports": len(data.get("report_list", [])),
            "posts": len(data.get("shared_posts", [])),
            "data_file": str(DATA_FILE),
        }
        body = json.dumps(info, ensure_ascii=False).encode("utf-8")
        self._send_json(200, body)

    # ---------- 工具方法 ----------
    def _send_json(self, code, body: bytes):
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _send_error(self, code, message):
        body = json.dumps({"error": message}, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        """处理 CORS 预检请求"""
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()


# ==================== 公网隧道（ngrok） ====================
def start_public_tunnel(port):
    """
    通过 ngrok 创建公网隧道，返回公网 URL。
    优先使用 pyngrok 库，其次尝试本地 ngrok 命令。
    """
    public_url = None

    # 方式1：pyngrok Python 库
    try:
        from pyngrok import ngrok, conf
        # 检查是否有 auth token
        token = conf.get_default().auth_token
        if not token:
            config_path = conf.get_default().config_path
            # 尝试从 ngrok 配置文件读取
            try:
                import configparser
                c = configparser.ConfigParser()
                c.read(config_path)
                token = c.get("default", "authtoken", fallback=None)
            except Exception:
                pass

        if token:
            print("[ngrok] 正在创建公网隧道...")
            tunnel = ngrok.connect(port, "http")
            public_url = tunnel.public_url
            print(f"[ngrok] ✅ 公网隧道已建立")
            return public_url
        else:
            print("[ngrok] pyngrok 已安装但未配置 authtoken")
    except ImportError:
        print("[ngrok] pyngrok 未安装，尝试本地 ngrok 命令...")
    except Exception as e:
        print(f"[ngrok] pyngrok 启动失败: {e}")

    # 方式2：本地 ngrok 可执行文件
    try:
        result = subprocess.run(
            ["ngrok", "http", str(port), "--log=stdout"],
            capture_output=True, text=True, timeout=3
        )
        # ngrok 会阻塞，所以这个通常不会成功返回
    except subprocess.TimeoutExpired:
        # ngrok 在后台运行了，尝试从输出解析 URL
        pass
    except FileNotFoundError:
        pass
    except Exception:
        pass

    # 方式3：尝试使用 bore（Rust 写的免费隧道，无需注册）
    try:
        print("[bore] 尝试使用 bore 公网隧道（无需注册）...")
        result = subprocess.run(
            ["bore", "local", str(port), "--to", "bore.pub"],
            capture_output=True, text=True, timeout=4
        )
        output = result.stdout + result.stderr
        match = re.search(r"(https?://[^\s]+\.bore\.pub[^\s]*)", output)
        if match:
            public_url = match.group(1)
            print(f"[bore] ✅ 公网隧道已建立")
            return public_url
        # bore 也可能在前台运行
        match2 = re.search(r"(bore\.pub:\d+)", output)
        if match2:
            public_url = f"http://{match2.group(1)}"
            return public_url
    except subprocess.TimeoutExpired:
        pass
    except FileNotFoundError:
        print("[bore] bore 未安装")
    except Exception:
        pass

    return None


def print_ngrok_setup_guide():
    """打印 ngrok 注册指南"""
    print("""
╔══════════════════════════════════════════════════════════╗
║  🌐 公网访问需要 ngrok（免费，2分钟搞定）                ║
╠══════════════════════════════════════════════════════════╣
║                                                        ║
║  步骤1：打开 https://ngrok.com 注册免费账号             ║
║  步骤2：登录后，复制你的 Authtoken                      ║
║  步骤3：在此终端执行以下命令：                          ║
║                                                        ║
║    pip install pyngrok                                  ║
║    ngrok config add-authtoken 你的token                 ║
║    python server.py --public                            ║
║                                                        ║
║  之后任何人都能通过公网链接访问你的平台！               ║
╚══════════════════════════════════════════════════════════╝
""")


# ==================== 网络工具 ====================
def get_local_ips():
    """获取本机所有局域网 IP（Windows / Linux / macOS 通用）"""
    ips = []

    # 方法1：通过 socket.getaddrinfo
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip != "127.0.0.1" and not ip.startswith("169.254"):
                ips.append(ip)
    except Exception:
        pass

    # 方法2：通过 UDP 连接探测
    if not ips:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(2)
            s.connect(("10.254.254.254", 1))
            ip = s.getsockname()[0]
            s.close()
            if ip != "127.0.0.1" and not ip.startswith("169.254"):
                ips.append(ip)
        except Exception:
            pass

    # 方法3（Windows 备用）：通过 ipconfig 命令解析
    if not ips:
        try:
            import subprocess
            result = subprocess.run(
                ["ipconfig"], capture_output=True, text=True,
                encoding="gbk", errors="ignore", timeout=5
            )
            import re
            for match in re.finditer(r"IPv4[^:]*:\s*([\d.]+)", result.stdout):
                ip = match.group(1)
                if ip != "127.0.0.1" and not ip.startswith("169.254"):
                    ips.append(ip)
        except Exception:
            pass

    # 去重
    return list(dict.fromkeys(ips))


# ==================== 启动 ====================
def main():
    parser = argparse.ArgumentParser(description="互帮医 Web 服务器")
    parser.add_argument("--host", default="0.0.0.0", help="监听地址 (默认: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=None, help="监听端口 (默认: 8080, 云平台自动读取 $PORT)")
    parser.add_argument("--public", action="store_true", help="启用公网访问（通过 ngrok 隧道）")
    args = parser.parse_args()

    # 端口优先级：命令行参数 > 环境变量 $PORT > 默认 8080
    if args.port is None:
        args.port = int(os.environ.get("PORT", 8080))

    # 确保数据文件存在
    if not DATA_FILE.exists():
        save_data(DEFAULT_DATA)
        print(f"[server] 已创建数据文件: {DATA_FILE}")

    # 确保 HTML 文件存在
    if not HTML_FILE.exists():
        print(f"[错误] HTML 文件未找到: {HTML_FILE}")
        print(f"       请确保 互帮医.html 与本脚本在同一目录")
        sys.exit(1)

    os.chdir(ROOT_DIR)

    # 启动 HTTP 服务器
    server = http.server.HTTPServer((args.host, args.port), HubangyiHandler)

    print("=" * 60)
    print("  🏥  互帮医 · 就医帮扶平台 — Web 服务器已启动")
    print("=" * 60)
    print()
    print("  📌 本机访问：")
    print(f"     http://localhost:{args.port}")
    print(f"     http://127.0.0.1:{args.port}")

    local_ips = get_local_ips()
    if local_ips:
        print()
        print("  🌐 局域网访问：")
        for ip in local_ips:
            print(f"     http://{ip}:{args.port}")

    # ---- 公网隧道 ----
    public_url = None
    if args.public:
        print()
        print("  🌍 正在创建公网隧道...")
        public_url = start_public_tunnel(args.port)

    if public_url:
        # 公网隧道成功
        print()
        print("  ╔══════════════════════════════════════════════╗")
        print("  ║  🌍  公网访问地址（任何人可打开）            ║")
        print("  ╠══════════════════════════════════════════════╣")
        print(f"  ║  {public_url:<42s}║")
        print("  ╚══════════════════════════════════════════════╝")
    elif args.public:
        # 公网隧道失败，打印指南
        print_ngrok_setup_guide()

    print()
    print(f"  📂 数据文件：{DATA_FILE}")
    print()
    print("  💡 提示：")
    print("     - 所有用户共享同一份数据")
    if public_url:
        print("     - 把公网地址发给任何人即可访问")
    else:
        print("     - 局域网模式：同WiFi下才能访问")
        print("     - 公网模式：python server.py --public")
        print("     - 用不同浏览器打开即可模拟多用户")
    print("     - 按 Ctrl+C 停止服务器")
    print()
    print("  ⏳ 等待连接中...")
    print()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
        print("[server] 服务器已停止")
        server.server_close()


if __name__ == "__main__":
    main()
