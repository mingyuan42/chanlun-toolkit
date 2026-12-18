#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""HTML 研报渲染验证：启动本地 HTTP 服务 → playwright 打开 → 检查 canvas 数量
与控制台错误 → 截图 → 关闭浏览器与服务。

playwright-cli 会阻止 file:// 协议，必须通过 http:// 打开。
用法：
  python3 verify_render.py <html_path> [--screenshot out.png] [--port 8899]
"""
import argparse
import http.server
import os
import shutil
import socketserver
import subprocess
import threading
import time
import urllib.parse


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('html')
    ap.add_argument('--screenshot', default='render_check.png')
    ap.add_argument('--port', type=int, default=8899)
    args = ap.parse_args()

    html_abs = os.path.abspath(args.html)
    workdir = os.path.dirname(html_abs)
    name = os.path.basename(html_abs)
    url = 'http://127.0.0.1:{}/{}'.format(args.port, urllib.parse.quote(name))

    handler = lambda *a, **kw: http.server.SimpleHTTPRequestHandler(*a, directory=workdir, **kw)
    httpd = socketserver.TCPServer(('127.0.0.1', args.port), handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    print(f"[服务] {url}")

    pcli = shutil.which('playwright-cli')
    if not pcli:
        httpd.shutdown()
        raise SystemExit('未找到 playwright-cli，无法渲染验证')

    try:
        subprocess.run([pcli, 'open', url], capture_output=True, text=True, timeout=60)
        time.sleep(3)
        # canvas 数量
        r = subprocess.run([pcli, 'eval', 'document.querySelectorAll("canvas").length'],
                           capture_output=True, text=True, timeout=30)
        out = (r.stdout or '') + (r.stderr or '')
        nums = re.findall(r'^\s*(\d+)\s*$', out, re.M)
        canvas_n = int(nums[-1]) if nums else 0
        # 控制台错误
        c = subprocess.run([pcli, 'console', 'error'], capture_output=True, text=True, timeout=30)
        cerr = (c.stdout or '')
        real_err = [ln for ln in cerr.splitlines() if 'ERROR' in ln and 'favicon' not in ln]
        # 截图
        shot_abs = os.path.abspath(args.screenshot)
        subprocess.run([pcli, 'screenshot', '--filename', shot_abs],
                       capture_output=True, text=True, timeout=60)

        print(f"[canvas] 检测到 {canvas_n} 个图表画布")
        if real_err:
            print('[控制台错误]')
            for ln in real_err:
                print('  ' + ln)
        else:
            print('[控制台] 无实质错误（favicon 404 已忽略）')
        print(f'[截图] {shot_abs}')

        if canvas_n < 2:
            raise SystemExit('渲染验证失败：ECharts 图表未正常生成')
        print('[结果] 渲染验证通过')
    finally:
        subprocess.run([pcli, 'close'], capture_output=True, text=True, timeout=30)
        httpd.shutdown()
        print('[清理] 浏览器与服务已关闭')


if __name__ == '__main__':
    import re
    main()
