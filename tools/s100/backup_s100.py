"""把 S100 板端产物备份到主机本地目录（_backups/s100/<日期>-<slug>/）。

备份内容：vision_ws 的 install 树、板端 ROS/运行日志、源码 md5 清单、系统状态快照、
以及板端 colcon 离线引导用的 tar 包。源码以 git 仓库为准，这里只留可取证/可还原的板端副本。

用法：py -3.12 backup_s100.py [--port COM27] [--slug stage02]
"""

import argparse
import datetime
import hashlib
import pathlib
import sys
import tempfile

from serial_console import Console

ROOT = pathlib.Path(__file__).resolve().parents[2]
BOARD_SCRIPT = pathlib.Path(__file__).with_name('backup_collect.sh')
BOARD_FILES = [
    'vision_ws_install.tgz',
    'board_logs.tgz',
    'stage03_perf.tgz',
    'src_md5.txt',
    'board_state.txt',
    'md5sums.txt',
]
COLCON_NAMES = ['colcon-jazzy.tgz', 'colcon-bin.tgz']


def md5(path):
    return hashlib.md5(pathlib.Path(path).read_bytes()).hexdigest()


def collect_src_md5(repo_vision: pathlib.Path):
    """本地仓库 vision/ 的相对路径 -> md5，用于和板端 src 比对。"""
    result = {}
    for path in repo_vision.rglob('*'):
        if path.is_file() and '__pycache__' not in path.parts:
            result[path.relative_to(repo_vision).as_posix()] = md5(path)
    return result


def compare_src(board_md5_text: str, repo_md5: dict):
    board = {}
    for line in board_md5_text.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2:
            continue
        digest, name = parts
        name = name.strip()
        if name.startswith('./'):
            name = name[2:]
        if name.startswith('vision/'):
            name = name[len('vision/'):]
        board[name] = digest
    only_board = sorted(set(board) - set(repo_md5))
    only_repo = sorted(set(repo_md5) - set(board))
    changed = sorted(name for name in set(board) & set(repo_md5)
                     if board[name] != repo_md5[name])
    return board, only_board, only_repo, changed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', default='COM27')
    parser.add_argument('--slug', default='stage02')
    parser.add_argument(
        '--out-dir', default=None,
        help='默认 _backups/s100/<YYYY-MM-DD>-<slug>')
    parser.add_argument(
        '--colcon-dir', default=str(ROOT / '_probe' / 's100_serial'),
        help='本地存放 colcon 引导 tar 包的目录')
    args = parser.parse_args(argv)

    stamp = datetime.datetime.now()
    out_dir = pathlib.Path(args.out_dir) if args.out_dir else (
        ROOT / '_backups' / 's100' / f'{stamp:%Y-%m-%d}-{args.slug}')
    out_dir.mkdir(parents=True, exist_ok=True)

    con = Console(args.port)
    tmp_script = pathlib.Path(tempfile.gettempdir()) / 'backup_collect.sh'
    # 板端是 Linux，Windows 的 CRLF 会让 `set -e` 变成 `set -e\r` 而报错
    body = BOARD_SCRIPT.read_text(encoding='utf-8').replace('\r\n', '\n')
    tmp_script.write_text(body, encoding='utf-8', newline='\n')
    try:
        con.connect()
        con.put(str(tmp_script), '/tmp/backup_collect.sh')
        out = con.run('sh /tmp/backup_collect.sh', max_wait=300)
        if 'COLLECT_OK' not in out:
            raise RuntimeError('板端收集脚本失败:\n' + out[-800:])
        for name in BOARD_FILES:
            local = out_dir / name
            digest = con.get(f'/tmp/s100_backup/{name}', str(local))
            print(f'[get] {name} {local.stat().st_size} B md5={digest}')
    finally:
        con.close()
        tmp_script.unlink(missing_ok=True)

    # 用板端 md5sums.txt 复核拉回的文件，防止串口传输静默丢字节
    board_sums = {}
    for line in (out_dir / 'md5sums.txt').read_text(encoding='utf-8').splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            board_sums[parts[1].strip()] = parts[0]
    for name in BOARD_FILES:
        local = out_dir / name
        if name in board_sums and md5(local) != board_sums[name]:
            raise RuntimeError(
                f'{name} 拉回后 md5 与板端不符（板端 {board_sums[name]}，'
                f'本地 {md5(local)}），重跑本脚本')

    # colcon 引导包（板端装的就是这两份，本地副本一并留档）
    colcon_dir = pathlib.Path(args.colcon_dir)
    colcon_notes = []
    for name in COLCON_NAMES:
        source = colcon_dir / name
        if source.exists():
            target = out_dir / name
            target.write_bytes(source.read_bytes())
            colcon_notes.append((name, target.stat().st_size, md5(target)))
        else:
            colcon_notes.append((name, 0, '缺失（可重打包，见 tools/s100/README.md §3）'))

    repo_md5 = collect_src_md5(ROOT / 'vision')
    board_md5_text = (out_dir / 'src_md5.txt').read_text(encoding='utf-8')
    board_md5, only_board, only_repo, changed = compare_src(board_md5_text, repo_md5)

    lines = [
        f'# S100 板端备份 {stamp:%Y-%m-%d %H:%M:%S}（{args.slug}）',
        '',
        f'- 备份目录：`{out_dir}`（`_backups/` 已在 .gitignore，本地留档不入库）',
        f'- 板端收集脚本：`tools/s100/backup_collect.sh`，主机入口 `tools/s100/backup_s100.py`',
        '',
        '## 文件',
        '',
        '| 文件 | 大小 | md5 | 内容 |',
        '|---|---|---|---|',
        f'| vision_ws_install.tgz | {(out_dir / "vision_ws_install.tgz").stat().st_size} '
        f'| `{md5(out_dir / "vision_ws_install.tgz")}` | 板端 `/home/sunrise/vision_ws/install` 树 |',
        f'| board_logs.tgz | {(out_dir / "board_logs.tgz").stat().st_size} '
        f'| `{md5(out_dir / "board_logs.tgz")}` | `/home/sunrise/.ros/log`、历史 root 日志与 /tmp 下运行日志 |',
        f'| board_state.txt | {(out_dir / "board_state.txt").stat().st_size} '
        f'| `{md5(out_dir / "board_state.txt")}` | 系统/ROS/colcon 状态快照 |',
        f'| src_md5.txt | {(out_dir / "src_md5.txt").stat().st_size} '
        f'| `{md5(out_dir / "src_md5.txt")}` | 板端源码逐文件 md5 |',
    ]
    for name, size, digest in colcon_notes:
        lines.append(f'| {name} | {size} | `{digest}` | 板端 colcon 离线引导包 |')
    lines += [
        '',
        '## 源码一致性（板端 `/home/sunrise/vision_ws/src/vision` ↔ 仓库 `vision/`）',
        '',
        f'- 板端文件 {len(board_md5)} 个，仓库文件 {len(repo_md5)} 个',
        f'- 不一致：{len(changed)} 个 {changed[:5]}',
        f'- 只在板端：{only_board[:5]}',
        f'- 只在仓库：{only_repo[:5]}',
        '',
        '## 恢复（重灌/换板后）',
        '',
        '1. 串口装入 colcon：`py -3.12 tools\\s100\\serial_console.py put '
        'colcon-jazzy.tgz /tmp/colcon-jazzy.tgz`（bin 同理），按 README §3 解包到 `/usr/local`。',
        '2. 部署源码并构建：`py -3.12 tools\\s100\\vision_deploy.py`，通过 SSH 登录 sunrise，在 '
        '`~/vision_ws` 中执行 `colcon build --symlink-install`。',
        '3. 如需还原当时的 install 树（含生成的 setup 脚本）：板上执行 '
        '`tar -xzf vision_ws_install.tgz -C ~/vision_ws`。',
        '4. 日志解包查看：`tar -xzf board_logs.tgz`（内含 sunrise、root 的 ROS 日志及 `/tmp` 运行日志）。',
        '',
    ]
    (out_dir / 'manifest.md').write_text('\n'.join(lines), encoding='utf-8')
    print(f'备份完成 -> {out_dir}')
    print(f'源码比对：changed={len(changed)} only_board={len(only_board)} '
          f'only_repo={len(only_repo)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
