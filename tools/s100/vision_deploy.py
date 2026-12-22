"""把仓库里的 vision/ 源码同步到板上 ~/vision_ws/src/vision。

整包传输（tar.gz 一次上行 + md5 校验），不做增量；板上只部署不开发。

用法：py -3.12 vision_deploy.py [--port COM27] [--src E:\\RM\\vision] [--dest ~/vision_ws]
"""

import argparse
import hashlib
import io
import pathlib
import sys
import tarfile
import tempfile

from serial_console import Console

SKIP = {'__pycache__', 'build', 'install', 'log', '.pytest_cache'}


def build_archive(src: pathlib.Path) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w:gz') as tar:
        files = sorted(
            path for path in src.rglob('*')
            if path.is_file() and not (set(path.parts) & SKIP))
        for path in files:
            tar.add(path, arcname=path.relative_to(src.parent).as_posix())
    return buffer.getvalue()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', default='COM27')
    parser.add_argument('--src', default=str(
        pathlib.Path(__file__).resolve().parents[2] / 'vision'))
    parser.add_argument('--dest', default='~/vision_ws')
    args = parser.parse_args(argv)

    src = pathlib.Path(args.src).resolve()
    archive = build_archive(src)
    local = pathlib.Path(tempfile.gettempdir()) / 'vision_src.tgz'
    local.write_bytes(archive)
    file_count = sum(1 for path in src.rglob('*')
                     if path.is_file() and not (set(path.parts) & SKIP))
    digest = hashlib.md5(archive).hexdigest()
    print(f'打包 {file_count} 个文件 / {len(archive)} B / md5={digest}')

    con = Console(args.port)
    try:
        con.connect()
        con.run("source /opt/ros/humble/setup.bash && echo ROS_SOURCED "
                "$ROS_DISTRO", verify_echo=False)
        remote_tgz = '/tmp/vision_src.tgz'
        con.put(str(local), remote_tgz)
        con.run(f'mkdir -p {args.dest}/src', verify_echo=False)
        con.run(f'rm -rf {args.dest}/src/vision', verify_echo=False)
        out = con.run(
            f'tar -xzf {remote_tgz} -C {args.dest}/src && '
            f'find {args.dest}/src/vision -type f | wc -l', verify_echo=False)
        print(out)
        con.run('rm -f /tmp/vision_src.tgz', verify_echo=False)
    finally:
        con.close()
        local.unlink(missing_ok=True)
    print('部署完成')
    return 0


if __name__ == '__main__':
    sys.exit(main())
