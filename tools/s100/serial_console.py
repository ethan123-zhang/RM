"""S100 USB-C 调试串口（COM27 @ 921600）命令执行与文件传输。

约束与经验（2026-12-22 实测）：
- 板上 root 已常驻登录时直接用；掉到登录提示才用 root/root 登录。
- 不要用 `bash -lc`：登录 shell 会跑 profile 里的终端程序，抢走仍在串口
  缓冲区里的字符（表现为命令前半截丢失、resize 报错）。用一次 `source`
  把 ROS 环境留在当前 shell 里即可。
- 文件传输 = `stty -echo` + `base64 -d` 读 tty，逐行写、每行 flush（UART
  自然限速），Ctrl-D 收尾；上行后再比 md5。

用法：
  py -3.12 serial_console.py run <cmds.txt> [--port COM27] [--out log.txt]
  py -3.12 serial_console.py exec "cmd1" "cmd2" ...
  py -3.12 serial_console.py put <local> <remote>
  py -3.12 serial_console.py get <remote> <local>
"""

import argparse
import base64
import hashlib
import pathlib
import re
import sys
import time

import serial

BAUD = 921600
DEFAULT_PORT = 'COM27'
ANSI = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]')
PROMPT = re.compile(r'^[\w.-]+@[\w.-]+:.*#\s*$')


def clean_text(raw: bytes) -> str:
    text = raw.decode('utf-8', 'replace')
    text = ANSI.sub('', text)
    return text.replace('\r\n', '\n').replace('\r', '')


def _last_line_is_prompt(text: str) -> bool:
    lines = [line for line in text.splitlines() if line.strip()]
    return bool(lines) and bool(PROMPT.match(lines[-1]))


class Console:

    def __init__(self, port=DEFAULT_PORT, baud=BAUD):
        self.ser = serial.Serial(
            port, baud, timeout=0.2, dsrdtr=False, rtscts=False)
        self.transcript = []

    # ---- 基础 ----

    def _drain(self, idle=0.3, max_wait=2.0):
        buf = bytearray()
        start = time.time()
        last = time.time()
        while time.time() - start < max_wait:
            chunk = self.ser.read(4096)
            if chunk:
                buf += chunk
                last = time.time()
            elif time.time() - last > idle:
                break
        return clean_text(bytes(buf))

    def read_until_prompt(self, max_wait=120.0, quiet_after=0.25, stream=False):
        buf = bytearray()
        start = time.time()
        last = time.time()
        while time.time() - start < max_wait:
            chunk = self.ser.read(4096)
            if chunk:
                buf += chunk
                last = time.time()
                if stream:
                    sys.stdout.write(clean_text(chunk))
                    sys.stdout.flush()
                text = clean_text(bytes(buf))
                if _last_line_is_prompt(text):
                    time.sleep(quiet_after)
                    more = self.ser.read(4096)
                    if not more:
                        return text
                    buf += more
            elif time.time() - last > 15.0:
                break
        return clean_text(bytes(buf))

    def connect(self, login=True):
        self.ser.reset_input_buffer()
        time.sleep(0.3)
        # 上次异常退出可能把 tty 留在 stty -echo / 前台程序里：先 Ctrl-C + 回车
        self.ser.write(b'\x03\x03\r')
        self.ser.flush()
        self._drain(idle=0.3, max_wait=2)
        self.ser.write(b'\r')
        self.ser.flush()
        text = self.read_until_prompt(max_wait=8)
        if _last_line_is_prompt(text) or text.rstrip().endswith('# '):
            return text
        if not login:
            return text
        for attempt in range(2):
            self.ser.write(b'root\r')
            self.ser.flush()
            text += self._drain(idle=0.5, max_wait=5)
            if 'assword' not in text:
                break
            self.ser.write(b'root\r')
            self.ser.flush()
            text += self.read_until_prompt(max_wait=12)
            if _last_line_is_prompt(text):
                return text
        raise RuntimeError('串口未到 root shell：' + text[-300:])

    def run(self, cmd, max_wait=180.0, verify_echo=True):
        """执行一条命令，返回完整输出；echo 校验失败重发一次。"""
        for attempt in (1, 2):
            self.ser.write(cmd.encode('utf-8') + b'\r')
            self.ser.flush()
            text = self.read_until_prompt(max_wait=max_wait)
            ok = (not verify_echo) or (re.sub(r'\s+', '', cmd) in re.sub(r'\s+', '', text))
            self.transcript.append(f'\n### CMD ({attempt})\n$ {cmd}\n{text}')
            if ok:
                return text
            self.ser.write(b'\x03')
            self.ser.flush()
            time.sleep(0.5)
            self.ser.read(65536)
        raise RuntimeError(f'命令回显校验失败: {cmd[:80]}')

    # ---- 文件 ----

    def put(self, local_path, remote_path, chunk=512, attempts=3):
        """分两步：先把 base64 文本 cat 进板端文件（实测 217 KB 无丢字），
        再在板上 base64 -d 解码，最后比解码前后 md5。

        不要用 `base64 -d` 直接读 tty 的方式：长传输会在 4 KB 附近截断。
        """
        data = pathlib.Path(local_path).read_bytes()
        digest = hashlib.md5(data).hexdigest()
        b64 = base64.b64encode(data).decode()
        lines = [b64[i:i + chunk] for i in range(0, len(b64), chunk)]
        for attempt in range(1, attempts + 1):
            self.run(f'rm -f {remote_path}.b64 {remote_path}', verify_echo=False)
            self.run('stty -echo', verify_echo=False)
            self.ser.write(f'cat > {remote_path}.b64\r'.encode())
            self.ser.flush()
            time.sleep(0.2)
            for line in lines:
                self.ser.write((line + '\n').encode())
                self.ser.flush()
                time.sleep(0.001 * attempt)
            self.ser.write(b'\x04')
            self.ser.flush()
            tail = self.read_until_prompt(max_wait=30)
            self.transcript.append(f'\n### PUT {remote_path} attempt {attempt}\n{tail}')
            self.run('stty echo', verify_echo=False)
            text = ''.join(line + '\n' for line in lines)
            text_md5 = hashlib.md5(text.encode()).hexdigest()
            out = self.run(
                f'md5sum {remote_path}.b64; wc -c < {remote_path}.b64',
                verify_echo=False)
            if text_md5 in out:
                out = self.run(
                    f'base64 -d {remote_path}.b64 > {remote_path} && '
                    f'md5sum {remote_path} && wc -c < {remote_path} && '
                    f'rm -f {remote_path}.b64', verify_echo=False)
                if digest in out:
                    return digest
                print(f'[put] 解码后 md5 不符（第 {attempt} 次）：{remote_path}')
                print(out[-300:])
                continue
            print(f'[put] base64 文本 md5 不符，第 {attempt} 次重传 {remote_path}')
            print(tail[-200:])
        raise RuntimeError(f'文件重传失败: {remote_path}')

    def get(self, remote_path, local_path, max_bytes=4_000_000):
        out = self.run(f'wc -c < {remote_path}', verify_echo=False)
        size = next(
            (int(line.strip()) for line in out.splitlines() if line.strip().isdigit()),
            -1)
        if size < 0:
            raise RuntimeError(f'取文件失败：{remote_path} 不存在或不可读\n{out[-200:]}')
        if size > max_bytes:
            raise RuntimeError(f'{remote_path} 太大（{size} B），请直接在板上 tar 后取')
        text = self.run(
            f'echo B64START; base64 -w0 {remote_path}; echo; echo B64END',
            verify_echo=False)
        match = re.search(r'B64START\r?\n(.*?)\r?\nB64END', text, re.S)
        if not match:
            raise RuntimeError('取文件失败：找不到 base64 边界标记')
        payload = re.sub(r'\s+', '', match.group(1))
        data = base64.b64decode(payload)
        if len(data) != size:
            raise RuntimeError(f'取文件长度不符：{len(data)} != {size}')
        pathlib.Path(local_path).write_bytes(data)
        return hashlib.md5(pathlib.Path(local_path).read_bytes()).hexdigest()

    def close(self):
        self.ser.close()


def _cmd_run(args):
    if args.command == 'run':
        cmds = [
            line.rstrip('\n')
            for line in pathlib.Path(args.cmds_file).read_text(
                encoding='utf-8').splitlines()
            if line.strip() and not line.lstrip().startswith('#')]
    else:
        cmds = list(args.cmds)
    con = Console(args.port)
    try:
        con.connect()
        for cmd in cmds:
            print(f'>>> {cmd[:100]}')
            text = con.run(cmd)
            print(text)
    finally:
        if args.out:
            pathlib.Path(args.out).write_text(
                ''.join(con.transcript), encoding='utf-8')
            print(f'-> {args.out}')
        con.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', default=DEFAULT_PORT)
    sub = parser.add_subparsers(dest='command', required=True)

    run = sub.add_parser('run', help='执行命令文件')
    run.add_argument('cmds_file')
    run.add_argument('--out')

    exec_parser = sub.add_parser('exec', help='执行参数里的命令')
    exec_parser.add_argument('cmds', nargs='+')
    exec_parser.add_argument('--out')

    put = sub.add_parser('put')
    put.add_argument('local')
    put.add_argument('remote')

    get = sub.add_parser('get')
    get.add_argument('remote')
    get.add_argument('local')

    args = parser.parse_args(argv)
    if args.command == 'put':
        con = Console(args.port)
        try:
            con.connect()
            digest = con.put(args.local, args.remote)
            print(f'md5={digest}')
        finally:
            con.close()
    elif args.command == 'get':
        con = Console(args.port)
        try:
            con.connect()
            print(f'md5={con.get(args.remote, args.local)}')
        finally:
            con.close()
    else:
        _cmd_run(args)
    return 0


if __name__ == '__main__':
    sys.exit(main())
