"""Visible, diagnostic desktop launcher; never silently swallow startup errors."""
from pathlib import Path
import sys
import traceback


def launch():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    try:
        if sys.version_info < (3, 10):
            raise RuntimeError('Python 3.10 or newer is required.')
        import link_transfer_ui as ui
        if '--check' in sys.argv:
            root = ui.tk.Tk()
            root.withdraw()
            app = ui.App(root)
            root.withdraw()
            app.draw_qr('https://example.trycloudflare.com/?token=launcher-check')
            root.update_idletasks()
            root.destroy()
            print('PASS: launcher, Tk window, UI imports and QR rendering')
            return 0
        print('Opening the desktop window. Keep this console open while using the app.', flush=True)
        ui.main()
        return 0
    except Exception:
        detail = traceback.format_exc()
        log = Path(__file__).resolve().parent / 'ui_startup_error.log'
        try:
            log.write_text(detail, encoding='utf-8')
        except OSError:
            pass
        print(detail, file=sys.stderr, flush=True)
        try:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror('启动失败', f'桌面窗口未能启动。\n\n错误详情已保存到：\n{log}\n\n{detail.splitlines()[-1]}', parent=root)
            root.destroy()
        except Exception:
            pass
        return 1


if __name__ == '__main__':
    raise SystemExit(launch())
