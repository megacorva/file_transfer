"""Windows desktop controls for link_transfer.py. Python 3.10+, Tkinter."""
import os
import json
from pathlib import Path
import queue
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / '_ui_lib'))
import qrcode
import link_transfer as core


def load_saved_folder(settings_path):
    """A fresh installation has no selected directory."""
    try:
        data = json.loads(Path(settings_path).read_text(encoding='utf-8'))
        folder = data.get('folder') if isinstance(data, dict) else None
        if isinstance(folder, str) and folder.strip() and '\x00' not in folder and Path(folder).is_absolute():
            return folder
    except (OSError, ValueError):
        pass
    return ''


def save_folder(settings_path, folder):
    """Replace settings atomically; never save share URLs or access tokens."""
    settings_path = Path(settings_path)
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                         dir=settings_path.parent, prefix='.settings-',
                                         suffix='.tmp', delete=False) as out:
            temporary = Path(out.name)
            json.dump({'folder': str(folder)}, out, ensure_ascii=False, indent=2)
            out.write('\n')
        temporary.replace(settings_path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def qr_matrix(link):
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4)
    qr.add_data(link)
    qr.make(fit=True)
    return qr.get_matrix()


def stop_process(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


class Channel:
    """Network work runs on one background thread; UI receives queued events."""
    def __init__(self, emit, folder, hours, file_lock):
        self.emit, self.folder, self.hours = emit, folder, hours
        self.file_lock = file_lock
        self.stop = threading.Event()

    def run(self):
        server = process = config = None
        serving = None
        try:
            self.emit('status', '正在准备隧道工具，首次使用可能需要下载……')
            executable = core.prepare_tunnel()
            if self.stop.is_set():
                return
            self.folder.mkdir(parents=True, exist_ok=True)
            server = core.ThreadingHTTPServer(('127.0.0.1', 0), core.Handler)
            server.folder, server.token = self.folder, secrets.token_urlsafe(32)
            server.max_bytes = 90 * 1000 * 1000
            server.save_lock = self.file_lock
            serving = threading.Thread(target=server.serve_forever, daemon=True)
            serving.start()
            with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', delete=False, encoding='utf-8') as out:
                out.write('{}\n')
                config = Path(out.name)
            command = [executable, 'tunnel', '--config', str(config), '--no-autoupdate',
                       '--protocol', 'http2', '--url', f'http://127.0.0.1:{server.server_port}']
            self.emit('status', '正在建立公网通道……')
            process, public, recent = core.start_quick_tunnel(
                command, stop_event=self.stop, report=lambda text: self.emit('status', text))
            if self.stop.is_set():
                return
            expires = time.monotonic() + self.hours * 3600
            self.emit('ready', (public + '/?token=' + server.token, expires))
            while not self.stop.wait(0.5):
                if process.poll() is not None:
                    raise RuntimeError('公网通道已断开，请重新开启。\n' + '\n'.join(recent))
                if time.monotonic() >= expires:
                    self.emit('status', '通道已到期，正在关闭……')
                    break
        except Exception as exc:
            if not self.stop.is_set():
                self.emit('error', str(exc))
        finally:
            try:
                stop_process(process)
            finally:
                if server:
                    if serving and serving.is_alive():
                        server.shutdown()
                    server.server_close()
                if config:
                    config.unlink(missing_ok=True)
                self.emit('stopped', None)


class App:
    BG, INK, MUTED, BLUE = '#f3f6fb', '#14243d', '#65748b', '#2563eb'

    def __init__(self, root, settings_path=None):
        self.root = root
        self.events = queue.Queue()
        self.channel = self.worker = None
        self.file_lock = threading.Lock()
        self.closing = self.copying = False
        self.state = 'idle'
        self.link = ''
        self.expires = 0
        self.log_lines = []
        self.log_widget = None
        self.settings_path = Path(settings_path) if settings_path is not None else BASE / '.file_transfer_settings.json'
        self.folder = tk.StringVar(value=load_saved_folder(self.settings_path))
        self.hours = tk.StringVar(value='2')
        self.url = tk.StringVar()
        self.status = tk.StringVar(value='尚未开启通道' if self.folder.get() else '请先选择收发文件使用的共享目录')
        self.remaining = tk.StringVar(value='开启后，手机扫码即可收发文件')
        self.root.title('文件直达 · 链接传输')
        self.root.geometry('980x730')
        self.root.minsize(900, 700)
        self.root.configure(bg=self.BG)
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.build()
        self.set_state('idle')
        self.root.after(100, self.poll)

    def emit(self, kind, value):
        self.events.put((kind, value))

    def build(self):
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('TButton', font=('Microsoft YaHei UI', 10), padding=(14, 8))
        style.configure('Primary.TButton', background=self.BLUE, foreground='white')
        style.map('Primary.TButton', background=[('active', '#1d4ed8'), ('disabled', '#aab8cc')])
        style.configure('TEntry', padding=7)
        main = tk.Frame(self.root, bg=self.BG)
        main.pack(fill='both', expand=True, padx=28, pady=16)
        tk.Label(main, text='文件直达', bg=self.BG, fg=self.INK,
                 font=('Microsoft YaHei UI', 23, 'bold')).pack(anchor='w')
        tk.Label(main, text='开启通道，分享一个链接。对方用浏览器即可收发文件。',
                 bg=self.BG, fg=self.MUTED, font=('Microsoft YaHei UI', 11)).pack(anchor='w', pady=(5, 12))
        controls = tk.Frame(main, bg=self.BG)
        controls.pack(fill='x')
        self.start_btn = ttk.Button(controls, text='开启通道', style='Primary.TButton', command=self.start)
        self.start_btn.pack(side='left')
        self.stop_btn = ttk.Button(controls, text='关闭通道', command=self.stop)
        self.stop_btn.pack(side='left', padx=10)
        tk.Label(controls, text='有效时间', bg=self.BG, fg=self.MUTED).pack(side='left', padx=(15, 6))
        self.hours_box = ttk.Combobox(controls, textvariable=self.hours, values=('1', '2', '4', '8', '24'),
                                      state='readonly', width=4)
        self.hours_box.pack(side='left')
        tk.Label(controls, text='小时', bg=self.BG, fg=self.MUTED).pack(side='left', padx=6)
        self.badge = tk.Label(controls, bg=self.BG, fg=self.MUTED, font=('Microsoft YaHei UI', 11, 'bold'))
        self.badge.pack(side='right')
        panel = tk.Frame(main, bg='white', padx=20, pady=12)
        panel.pack(fill='x', pady=12)
        left = tk.Frame(panel, bg='white')
        left.pack(side='left', fill='both', expand=True, padx=(0, 22))
        tk.Label(left, text='访问链接', bg='white', fg=self.INK, font=('Microsoft YaHei UI', 14, 'bold')).pack(anchor='w')
        tk.Label(left, text='复制完整网址发送给对方，或使用手机扫描右侧二维码。',
                 bg='white', fg=self.MUTED, wraplength=480, justify='left').pack(anchor='w', pady=(9, 12))
        self.url_box = ttk.Entry(left, textvariable=self.url, state='readonly')
        self.url_box.pack(fill='x')
        row = tk.Frame(left, bg='white')
        row.pack(fill='x', pady=12)
        self.copy_btn = ttk.Button(row, text='复制网址', command=self.copy_link)
        self.copy_btn.pack(side='left')
        self.open_btn = ttk.Button(row, text='打开传输页面', command=self.open_link)
        self.open_btn.pack(side='left', padx=8)
        tk.Label(left, textvariable=self.remaining, bg='white', fg=self.BLUE,
                 wraplength=480, justify='left').pack(anchor='w', pady=(8, 0))
        tk.Label(left, text='重启通道会生成新链接，旧链接和二维码失效。',
                 bg='white', fg=self.MUTED, wraplength=480, justify='left').pack(anchor='w', pady=(15, 0))
        self.qr = tk.Canvas(panel, width=224, height=224, bg='white', highlightthickness=0)
        self.qr.pack(side='right')
        self.clear_qr()
        files = tk.Frame(main, bg='white', padx=20, pady=12)
        files.pack(fill='x')
        tk.Label(files, text='共享文件', bg='white', fg=self.INK, font=('Microsoft YaHei UI', 14, 'bold')).pack(anchor='w')
        folder_row = tk.Frame(files, bg='white')
        folder_row.pack(fill='x', pady=(10, 8))
        ttk.Entry(folder_row, textvariable=self.folder, state='readonly').pack(side='left', fill='x', expand=True)
        self.folder_btn = ttk.Button(folder_row, text='选择目录', command=self.choose_folder)
        self.folder_btn.pack(side='right', padx=(10, 0))
        actions = tk.Frame(files, bg='white')
        actions.pack(fill='x')
        self.add_btn = ttk.Button(actions, text='添加待发送文件', command=self.add_files)
        self.add_btn.pack(side='left')
        self.open_folder_btn = ttk.Button(actions, text='打开共享文件夹', command=self.open_folder)
        self.open_folder_btn.pack(side='left', padx=8)
        tk.Label(files, text='添加后，对方刷新网页即可下载；对方上传的文件也保存在此目录。',
                 bg='white', fg=self.MUTED).pack(anchor='w', pady=(10, 0))
        tk.Label(main, textvariable=self.status, bg=self.BG, fg=self.INK, anchor='w',
                 justify='left', wraplength=890).pack(fill='x', pady=(14, 6))
        tk.Label(main, text='单个上传文件 ≤ 90 MB · 文件经 Cloudflare 中转 · 请仅向信任的人分享链接',
                 bg=self.BG, fg=self.MUTED).pack(anchor='w')
        ttk.Button(main, text='查看运行日志', command=self.show_log).pack(anchor='w', pady=(8, 0))

    def clear_qr(self):
        self.qr.delete('all')
        self.qr.create_rectangle(8, 8, 216, 216, outline='#e3e9f2', dash=(4, 4))
        self.qr.create_text(112, 112, text='开启通道后\n在此显示二维码', fill=self.MUTED,
                            font=('Microsoft YaHei UI', 12), justify='center')

    def draw_qr(self, link):
        matrix = qr_matrix(link)
        self.qr.delete('all')
        scale = max(1, 224 // len(matrix))
        offset = (224 - len(matrix) * scale) // 2
        for y, row in enumerate(matrix):
            for x, dark in enumerate(row):
                if dark:
                    x0, y0 = offset + x * scale, offset + y * scale
                    self.qr.create_rectangle(x0, y0, x0 + scale, y0 + scale, fill='black', outline='')

    def set_state(self, state):
        self.state = state
        self.badge.config(text={'idle': '● 未开启', 'starting': '● 正在开启', 'ready': '● 通道已开启',
                                'stopping': '● 正在关闭'}[state],
                          fg='#16835a' if state == 'ready' else self.MUTED)
        selected = bool(self.folder.get().strip())
        self.start_btn.config(state='normal' if state == 'idle' and not self.copying and selected else 'disabled')
        self.stop_btn.config(state='normal' if state in ('starting', 'ready') else 'disabled')
        self.folder_btn.config(state='normal' if state == 'idle' and not self.copying else 'disabled')
        self.hours_box.config(state='readonly' if state == 'idle' else 'disabled')
        self.add_btn.config(state='normal' if selected and not self.copying else 'disabled')
        self.open_folder_btn.config(state='normal' if selected else 'disabled')
        for button in (self.copy_btn, self.open_btn):
            button.config(state='normal' if state == 'ready' else 'disabled')

    def note(self, text):
        self.status.set(text.splitlines()[0])
        self.log_lines.append(time.strftime('%H:%M:%S') + '  ' + text + '\n')
        self.log_lines = self.log_lines[-300:]
        if self.log_widget and self.log_widget.winfo_exists():
            self.log_widget.config(state='normal')
            self.log_widget.delete('1.0', 'end')
            self.log_widget.insert('end', ''.join(self.log_lines))
            self.log_widget.see('end')
            self.log_widget.config(state='disabled')

    def show_log(self):
        if self.log_widget and self.log_widget.winfo_exists():
            self.log_widget.winfo_toplevel().lift()
            return
        dialog = tk.Toplevel(self.root)
        dialog.title('运行日志')
        dialog.geometry('780x420')
        self.log_widget = tk.Text(dialog, wrap='word', font=('Microsoft YaHei UI', 10), padx=12, pady=12)
        self.log_widget.pack(fill='both', expand=True)
        self.log_widget.insert('end', ''.join(self.log_lines))
        self.log_widget.config(state='disabled')

    def start(self):
        if self.state != 'idle' or self.copying:
            return
        folder = self.selected_folder()
        if folder is None:
            return
        self.url.set('')
        self.link = ''
        self.clear_qr()
        self.channel = Channel(self.emit, folder, float(self.hours.get()), self.file_lock)
        self.set_state('starting')
        self.worker = threading.Thread(target=self.channel.run, daemon=True)
        self.worker.start()

    def stop(self):
        if self.channel:
            self.channel.stop.set()
            self.set_state('stopping')
            self.link = ''
            self.url.set('')
            self.clear_qr()
            self.remaining.set('正在关闭通道，完成后旧链接失效')
            self.note('正在关闭；若首次下载尚未完成，将等待下载返回后退出。')

    def copy_link(self):
        if self.link:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.link)
            self.note('完整网址已复制')

    def open_link(self):
        if self.link:
            webbrowser.open(self.link)

    def choose_folder(self):
        if self.state != 'idle' or self.copying:
            return
        options = {'title': '选择收发文件使用的共享目录', 'mustexist': True, 'parent': self.root}
        current = self.folder.get()
        if current and Path(current).is_dir():
            options['initialdir'] = current
        selected = filedialog.askdirectory(**options)
        if selected:
            folder = Path(selected).resolve()
            if not folder.is_dir():
                messagebox.showerror('无法选择目录', '所选目录不存在，请重新选择。', parent=self.root)
                return
            try:
                save_folder(self.settings_path, folder)
            except OSError as exc:
                messagebox.showerror('设置保存失败', f'无法保存目录设置，请检查程序文件夹的写入权限。\n{exc}', parent=self.root)
                return
            self.folder.set(str(folder))
            self.set_state(self.state)
            self.note('已选择共享目录，下次启动时将自动恢复。')

    def selected_folder(self):
        value = self.folder.get().strip()
        if not value:
            messagebox.showinfo('请选择目录', '请先点击“选择目录”，指定收发文件使用的文件夹。', parent=self.root)
            return None
        try:
            folder = Path(value).resolve()
            available = folder.is_dir()
        except (OSError, ValueError):
            available = False
        if not available:
            messagebox.showerror('目录不可用', '上次选择的目录不存在或无法访问，请重新选择目录。', parent=self.root)
            return None
        return folder

    def open_folder(self):
        try:
            folder = self.selected_folder()
            if folder is None:
                return
            os.startfile(str(folder))
        except OSError as exc:
            messagebox.showerror('无法打开目录', str(exc))

    def add_files(self):
        folder = self.selected_folder()
        if folder is None:
            return
        paths = filedialog.askopenfilenames(title='选择要发送给其他设备的文件')
        if not paths:
            return
        self.copying = True
        self.set_state(self.state)
        self.note('正在复制待发送文件……')
        def copy():
            count = 0
            try:
                folder.mkdir(parents=True, exist_ok=True)
                for path in paths:
                    src = Path(path)
                    if src.resolve().parent == folder:
                        count += 1
                        continue
                    temp = None
                    try:
                        with tempfile.NamedTemporaryFile(dir=folder, prefix='.copy-', delete=False) as out:
                            temp = Path(out.name)
                        shutil.copyfile(src, temp)
                        with self.file_lock:
                            target = folder / src.name
                            n = 1
                            while target.exists() or target.is_symlink():
                                target = folder / f'{src.stem} ({n}){src.suffix}'
                                n += 1
                            # Windows rename refuses to overwrite an existing destination.
                            temp.rename(target)
                        count += 1
                    finally:
                        if temp:
                            temp.unlink(missing_ok=True)
                self.emit('status', f'已添加 {count} 个文件；其他设备刷新网页即可下载。')
            except Exception as exc:
                self.emit('error', f'已添加 {count} 个文件，后续复制失败：{exc}')
            finally:
                self.emit('copied', None)
        threading.Thread(target=copy, daemon=True).start()

    def close(self):
        self.closing = True
        if self.channel and self.state != 'idle':
            self.stop()
        elif not self.copying:
            self.root.destroy()

    def poll(self):
        while True:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == 'status':
                self.note(value)
            elif kind == 'ready' and self.state == 'starting' and not self.closing:
                self.link, self.expires = value
                self.url.set(self.link)
                self.draw_qr(self.link)
                self.set_state('ready')
                self.note('通道已开启，手机扫码或打开完整链接即可收发文件。')
            elif kind == 'error':
                if self.channel:
                    self.channel.stop.set()
                if self.state != 'idle':
                    self.set_state('stopping')
                self.link = ''
                self.url.set('')
                self.clear_qr()
                self.remaining.set('通道不可用')
                self.note(value)
                if not self.closing:
                    messagebox.showerror('操作未完成', value.splitlines()[0] + '\n\n详细信息可查看“运行日志”。')
            elif kind == 'stopped':
                self.channel = None
                self.link = ''
                self.url.set('')
                self.clear_qr()
                self.remaining.set('通道已关闭，重新开启会生成新链接')
                self.set_state('idle')
                # Preserve detailed failures in the log instead of replacing them.
                self.note('通道已关闭')
            elif kind == 'copied':
                self.copying = False
                self.set_state(self.state)
        if self.state == 'ready':
            seconds = max(0, int(self.expires - time.monotonic()))
            self.remaining.set(f'剩余时间 {seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}')
        if self.closing and self.state == 'idle' and not self.copying:
            self.root.destroy()
            return
        self.root.after(100, self.poll)


def main():
    if os.name == 'nt':
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    App(root)
    root.deiconify()
    root.after(100, root.lift)
    root.mainloop()


if __name__ == '__main__':
    main()
