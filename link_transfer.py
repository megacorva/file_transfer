#!/usr/bin/env python3
"""Public link file transfer via Cloudflare Quick Tunnel. Python 3.10+."""
import argparse
import hmac
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import tempfile
import threading
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlsplit


PAGE = r'''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>链接文件传输</title><style>
body{font:16px system-ui;max-width:760px;margin:32px auto;padding:0 20px;background:#f4f6fa;color:#19243a}
section{background:white;padding:22px;border-radius:16px;margin:18px 0}button,input{font:inherit}
button{padding:10px 18px;border:0;border-radius:8px;background:#265fe8;color:white;cursor:pointer}
li{padding:12px 0;overflow-wrap:anywhere}a{color:#265fe8}progress{width:100%}small{color:#58677d}
</style><h1>链接文件传输</h1><small>凭链接收发文件，无需安装。上传每个文件最多 90 MB，请保持页面在前台。</small>
<section><h2>发送到电脑</h2><input id="files" type="file" multiple>
<p><button id="send">开始上传</button> <button id="cancel" disabled>取消</button></p>
<progress id="progress" value="0" max="100"></progress><p id="status" role="status">请选择文件</p></section>
<section><h2>从电脑下载</h2><button id="refresh">刷新文件列表</button><ul id="list"></ul></section>
<script>
const token=new URLSearchParams(location.search).get('token')||'';
const $=id=>document.getElementById(id); let active=null,cancelled=false;
function endpoint(path){return path+'?token='+encodeURIComponent(token)}
async function refresh(){try{const r=await fetch(endpoint('/api/files'));if(!r.ok)throw Error(await r.text());
const files=await r.json();$('list').replaceChildren();for(const f of files){const li=document.createElement('li'),a=document.createElement('a');
a.textContent=f.name+' ('+(f.size/1048576).toFixed(2)+' MB)';a.href=endpoint('/download/'+encodeURIComponent(f.name));a.download=f.name;li.append(a);$('list').append(li)}
if(!files.length)$('list').textContent='暂无文件。将文件放入电脑的共享目录后刷新。';
}catch(e){$('list').textContent='无法读取：'+e.message}}
function upload(file){return new Promise((resolve,reject)=>{const x=new XMLHttpRequest();active=x;
x.open('POST',endpoint('/upload')+'&name='+encodeURIComponent(file.name));
x.upload.onprogress=e=>{if(e.lengthComputable)$('progress').value=e.loaded/e.total*100};
x.onload=()=>{active=null;x.status===201?resolve():reject(Error(x.responseText||'上传失败'))};
x.onerror=()=>{active=null;reject(Error('连接中断，请重新上传'))};x.onabort=()=>{active=null;reject(Error('已取消，当前文件未保存'))};x.send(file)})}
$('send').onclick=async()=>{const files=Array.from($('files').files);if(!files.length){$('status').textContent='请先选择文件';return}
cancelled=false;$('send').disabled=true;$('cancel').disabled=false;
try{for(let i=0;i<files.length;i++){if(cancelled)break;$('progress').value=0;$('status').textContent=`正在上传 ${i+1}/${files.length}：${files[i].name}`;await upload(files[i])}
if(!cancelled){$('status').textContent='全部上传完成';$('files').value=''}}catch(e){$('status').textContent=e.message}
finally{$('send').disabled=false;$('cancel').disabled=true;refresh()}};
$('cancel').onclick=()=>{cancelled=true;if(active)active.abort()};$('refresh').onclick=refresh;refresh();
</script></html>'''


def safe_name(name):
    # Windows rules apply even when this script is tested on another OS.
    if (not name or len(name) > 180 or name in {'.', '..'}
            or any(ord(c) < 32 or c in '<>:"/\\|?*' for c in name)
            or name.endswith((' ', '.'))
            or name.split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL',
                *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}):
        raise ValueError('文件名无效或过长')
    return name


class Handler(BaseHTTPRequestHandler):
    server_version = 'LANTransfer/1.0'

    def setup(self):
        super().setup()
        self.connection.settimeout(120)

    def log_message(self, fmt, *args):
        # Do not write access tokens or user-controlled URLs to logs.
        pass

    def reply(self, code, data, kind='text/plain; charset=utf-8'):
        if isinstance(data, str):
            data = data.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.end_headers()
        self.wfile.write(data)

    def authorized(self):
        supplied = parse_qs(urlsplit(self.path).query).get('token', [''])[0]
        if not hmac.compare_digest(supplied.encode(), self.server.token.encode()):
            self.reply(403, '连接口令错误，请使用电脑显示的完整链接。')
            return False
        return True

    def do_GET(self):
        if not self.authorized():
            return
        path = urlsplit(self.path).path
        if path == '/':
            self.reply(200, PAGE, 'text/html; charset=utf-8')
        elif path == '/api/files':
            files = []
            for p in self.server.folder.iterdir():
                try:
                    if p.is_file() and not p.is_symlink() and not p.name.startswith('.'):
                        files.append({'name': p.name, 'size': p.stat().st_size})
                except OSError:
                    continue
            self.reply(200, json.dumps(sorted(files, key=lambda f: f['name'].lower())), 'application/json; charset=utf-8')
        elif path.startswith('/download/'):
            try:
                name = safe_name(unquote(path[len('/download/'):]))
                p = self.server.folder / name
                if p.is_symlink() or p.resolve().parent != self.server.folder:
                    raise ValueError('无效路径')
                f = p.open('rb')
            except (ValueError, OSError):
                self.reply(404, '文件不存在或不可读取')
                return
            with f:
                self.send_response(200)
                self.send_header('Content-Type', 'application/octet-stream')
                self.send_header('Content-Length', str(os.fstat(f.fileno()).st_size))
                self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" + quote(name, safe=''))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Referrer-Policy', 'no-referrer')
                self.end_headers()
                try:
                    shutil.copyfileobj(f, self.wfile, 1024 * 1024)
                except (OSError, TimeoutError):
                    pass
        else:
            self.reply(404, '页面不存在')

    def do_POST(self):
        self.close_connection = True
        if not self.authorized():
            return
        if urlsplit(self.path).path != '/upload':
            self.reply(404, '页面不存在')
            return
        temporary = None
        try:
            if self.headers.get('Transfer-Encoding'):
                raise ValueError('不支持此上传编码')
            name = safe_name(parse_qs(urlsplit(self.path).query).get('name', [''])[0])
            length = int(self.headers.get('Content-Length', '-1'))
            if length < 0:
                raise ValueError('缺少文件长度')
            if length > self.server.max_bytes:
                self.reply(413, '文件超过单文件大小限制')
                return
            if shutil.disk_usage(self.server.folder).free < length + 16 * 1024 * 1024:
                self.reply(507, '电脑磁盘空间不足')
                return
            with tempfile.NamedTemporaryFile(dir=self.server.folder, prefix='.upload-', delete=False) as out:
                temporary = Path(out.name)
                remaining = length
                while remaining:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise ValueError('上传中断，文件未保存')
                    out.write(chunk)
                    remaining -= len(chunk)
            # Lock protects name selection against simultaneous uploads.
            with self.server.save_lock:
                target = self.server.folder / name
                stem, suffix = Path(name).stem, Path(name).suffix
                index = 1
                while target.exists() or target.is_symlink():
                    target = self.server.folder / f'{stem} ({index}){suffix}'
                    index += 1
                # Exclusive creation also protects existing files against local races.
                with target.open('xb') as dest, temporary.open('rb') as src:
                    try:
                        shutil.copyfileobj(src, dest, 1024 * 1024)
                    except BaseException:
                        dest.close()
                        target.unlink(missing_ok=True)
                        raise
            temporary.unlink()
            temporary = None
            self.reply(201, json.dumps({'saved_as': target.name}), 'application/json')
        except (ValueError, OSError, TimeoutError) as e:
            try:
                self.reply(400, '上传失败：' + (str(e) if isinstance(e, ValueError) else '连接中断或磁盘写入失败'))
            except OSError:
                pass
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)


def prepare_tunnel(explicit=None):
    import hashlib
    import platform
    import urllib.request
    if explicit:
        path = Path(explicit).resolve()
        if not path.is_file():
            raise RuntimeError('指定的 cloudflared 文件不存在')
        return str(path)
    existing = shutil.which('cloudflared')
    if existing:
        return existing
    if os.name != 'nt':
        raise RuntimeError('自动下载目前支持 Windows；其他系统请先安装 cloudflared。')
    arch = platform.machine().lower()
    suffix = 'arm64' if arch in ('arm64', 'aarch64') else 'amd64' if arch in ('amd64', 'x86_64') else '386'
    asset_name = f'cloudflared-windows-{suffix}.exe'
    cache = Path(__file__).resolve().parent / '.tunnel_tools'
    cache.mkdir(exist_ok=True)
    binary = cache / asset_name
    checksum = cache / (asset_name + '.sha256')
    if binary.is_file() and checksum.is_file():
        if hashlib.sha256(binary.read_bytes()).hexdigest() == checksum.read_text().strip():
            return str(binary)
    print('首次运行：从 Cloudflare 官方 GitHub 发布下载隧道工具，并校验 SHA-256……', flush=True)
    def fetch(url):
        return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'PersonalFileTransfer/1.0'}), timeout=60)
    with fetch('https://api.github.com/repos/cloudflare/cloudflared/releases/latest') as response:
        release = json.load(response)
    asset = next((a for a in release.get('assets', []) if a['name'] == asset_name), None)
    if not asset:
        raise RuntimeError('官方发布中没有适用的隧道工具')
    digest = asset.get('digest') or ''
    if not digest.startswith('sha256:') or len(digest) != 71:
        raise RuntimeError('官方发布未提供 SHA-256，已停止自动安装。可自行安装官方 cloudflared 后重试。')
    url = asset['browser_download_url']
    if not url.startswith('https://github.com/cloudflare/cloudflared/releases/download/'):
        raise RuntimeError('下载地址不是预期的官方发布地址')
    partial = None
    try:
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as out:
            partial = Path(out.name)
            sha = hashlib.sha256()
            with fetch(url) as response:
                count = 0
                while chunk := response.read(1024 * 1024):
                    count += len(chunk)
                    if count > 200 * 1024 * 1024:
                        raise RuntimeError('工具下载大小异常')
                    out.write(chunk)
                    sha.update(chunk)
        if not hmac.compare_digest(sha.hexdigest(), digest[7:]):
            raise RuntimeError('工具校验失败，未执行下载的文件')
        partial.replace(binary)
        checksum.write_text(digest[7:], encoding='ascii')
        return str(binary)
    finally:
        if partial:
            partial.unlink(missing_ok=True)


def extract_tunnel_url(line):
    import re
    # cloudflared prints the assigned URL in a banner. Error messages can
    # contain https://api.trycloudflare.com/tunnel; that is never a share URL.
    match = re.search(r'(?:^|\|)\s*(https://([a-z0-9-]+)\.trycloudflare\.com)\s*(?:\||$)', line)
    if match and match.group(2) not in {'api', 'www'}:
        return match.group(1)
    return None


def start_quick_tunnel(command, retry_delays=(60, 120), stop_event=None, report=print):
    import collections
    import queue
    import re
    import subprocess
    import time
    for attempt in range(len(retry_delays) + 1):
        if stop_event and stop_event.is_set():
            raise RuntimeError('已取消启动')
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   text=True, encoding='utf-8', errors='replace',
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        events = queue.Queue()
        recent = collections.deque(maxlen=12)
        rate_limited = threading.Event()
        def read_output(proc=process, output=events, lines=recent, limited=rate_limited):
            try:
                for line in proc.stdout:
                    lines.append(line.strip())
                    if re.search(r'\b429\b', line):
                        limited.set()
                    public = extract_tunnel_url(line)
                    if public:
                        output.put(public)
            finally:
                output.put(None)
        reader = threading.Thread(target=read_output, daemon=True)
        reader.start()
        try:
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                if stop_event and stop_event.is_set():
                    raise RuntimeError('已取消启动')
                try:
                    public = events.get(timeout=1)
                except queue.Empty:
                    if rate_limited.is_set():
                        break
                    continue
                if public:
                    return process, public, recent
                break
        except BaseException:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            reader.join(timeout=2)
            raise
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        reader.join(timeout=2)
        detail = '\n'.join(recent)
        if not rate_limited.is_set():
            if 'no such host' in detail.lower() or 'lookup api.trycloudflare.com' in detail.lower():
                raise RuntimeError('无法解析 Cloudflare 接口域名，尚未建立公网通道。请检查 DNS 或网络连接后重试。\n' + detail)
            raise RuntimeError('未能建立临时隧道；以下为隧道工具日志：\n' + detail)
        if attempt == len(retry_delays):
            raise RuntimeError('Cloudflare 创建临时隧道时持续返回 HTTP 429（请求受限）。\n'
                               '这不是手机连接或 Windows 入站防火墙问题，尚未生成公网地址。\n'
                               '自动等待重试仍未恢复，请停止反复启动，稍后再试。'
                               '具体恢复时间及限制范围无法从日志确定。\n' + detail)
        delay = retry_delays[attempt]
        report(f'Cloudflare 创建隧道返回 429。等待 {delay} 秒后重试 '
               f'({attempt + 1}/{len(retry_delays)})；请勿重复启动。')
        if stop_event:
            if stop_event.wait(delay):
                raise RuntimeError('已取消启动')
        else:
            time.sleep(delay)


def main():
    import collections
    import math
    import queue
    import re
    import subprocess
    import time
    import webbrowser
    parser = argparse.ArgumentParser(description='运行后分享 HTTPS 链接，对方仅需浏览器。首次运行自动下载 cloudflared。')
    parser.add_argument('--folder', type=Path, default=Path(__file__).resolve().parent / 'public_shared_files')
    parser.add_argument('--port', type=int, default=0, help='本机端口，默认自动选择')
    parser.add_argument('--hours', type=float, default=2, help='服务持续小时数，默认两小时')
    parser.add_argument('--cloudflared', help='可选：自行安装的 cloudflared.exe 路径')
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    if not 0 <= args.port <= 65535 or not math.isfinite(args.hours) or not 0 < args.hours <= 168:
        parser.error('端口需为 0～65535，有效时间需为大于 0、至多 168 的小时数')
    server = process = None
    config = None
    worker = None
    try:
        executable = prepare_tunnel(args.cloudflared)
        folder = args.folder.resolve()
        folder.mkdir(parents=True, exist_ok=True)
        server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
        server.folder, server.token = folder, secrets.token_urlsafe(32)
        server.max_bytes = 90 * 1000 * 1000
        server.save_lock = threading.Lock()
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        # An explicit empty config avoids interference from a user's named tunnel configuration.
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False, encoding='utf-8') as f:
            f.write('{}\n')
            config = Path(f.name)
        command = [executable, 'tunnel', '--config', str(config), '--no-autoupdate',
                   '--protocol', 'http2', '--url', f'http://127.0.0.1:{server.server_port}']
        print('正在建立公网链接，通常需要数秒……', flush=True)
        process, public, recent = start_quick_tunnel(command)
        link = public + '/?token=' + server.token
        print(f'\n分享这个完整链接给对方：\n\n{link}\n', flush=True)
        print(f'共享目录：{folder}\n把待发送文件放进该目录，对方刷新网页即可下载。')
        print(f'此会话持续 {args.hours:g} 小时；按 Ctrl+C 可提前停止，停止后链接无法使用。')
        print('对方无需安装或注册，可使用手机移动数据或任意可访问此链接的网络。')
        print('本试用版每个上传文件最多 90 MB；大文件分块与断点续传尚未实现。')
        print('持有完整链接者可下载共享文件和上传文件，请仅发给信任的人。')
        print('文件经 Cloudflare 中转，HTTPS 在 Cloudflare 终止，并非端到端加密。')
        print('如刚打开显示 502/1033，请稍等几秒刷新；该临时隧道不保证可用性。\n', flush=True)
        if not args.no_browser:
            try:
                webbrowser.open(link)
            except Exception:
                pass
        expires = time.monotonic() + args.hours * 3600
        while time.monotonic() < expires:
            if process.poll() is not None:
                raise RuntimeError('公网隧道进程已退出，请重新启动脚本生成新链接。\n' + '\n'.join(recent))
            time.sleep(0.5)
        print('会话到期，正在关闭链接。')
    except KeyboardInterrupt:
        print('\n正在停止。')
    except Exception as exc:
        print(f'\n启动或运行失败：{exc}', flush=True)
        return 1
    finally:
        if process:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        if server:
            if worker and worker.is_alive():
                server.shutdown()
            server.server_close()
        if config:
            config.unlink(missing_ok=True)
    return 0


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    # Starting the main script normally opens the desktop window.
    # Keep the existing command-line mode available for scripts and diagnostics.
    if len(sys.argv) == 1 or '--gui' in sys.argv:
        if '--gui' in sys.argv:
            sys.argv.remove('--gui')
        from launch_transfer_ui import launch
        raise SystemExit(launch())
    if '--cli' in sys.argv:
        sys.argv.remove('--cli')
    raise SystemExit(main())
