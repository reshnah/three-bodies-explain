import http.server
import socket
import socketserver
import os
import webbrowser
import sys

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
WEB_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(WEB_DIR)


def get_lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


class NoCacheHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store, must-revalidate")
        super().end_headers()


class ReusableTCPServer(socketserver.TCPServer):
    allow_reuse_address = True


if __name__ == "__main__":
    lan_ip = get_lan_ip()
    print("=" * 56)
    print("  삼체(三体) 중국어 해설 플레이어 서버 실행 중")
    print("=" * 56)
    print(f"  PC에서 보기:     http://localhost:{PORT}")
    print(f"  폰/태블릿 접속:  http://{lan_ip}:{PORT}")
    print("  (같은 Wi-Fi에 연결되어 있어야 합니다)")
    print("  종료하려면 Ctrl+C를 누르세요.")
    print("=" * 56)

    with ReusableTCPServer(("0.0.0.0", PORT), NoCacheHandler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n서버를 종료합니다.")
