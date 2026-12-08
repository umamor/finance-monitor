# -*- coding: utf-8 -*-
"""把本地站点同步到 finance-monitor 仓库并推送到 GitHub Pages。
用法: python -X utf8 publish.py
同步: 每日热榜/site → hot/ ；账号矩阵数据站(E:\\账号数据\\site_web) → douyin/（沿用原地址，排除 preview）
"""
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent
TOOLS = REPO.parent
ACC_SITE = Path(r"E:\账号数据\site_web")   # 账号矩阵数据站（全平台，浅色）
# C 盘桥接镜像（2026-11-26 起本机 E/D 盘上的仓库执行 git push 会报
# "not a git repository"——经排查为环境级问题，推送统一走 C 盘裸镜像中转）
MIRROR = Path.home() / "AppData" / "Local" / "hermes" / ".fmpush"
ORIGIN_URL = "https://github.com/umamor/finance-monitor.git"


def sync(src: Path, dst: Path, ignore=None) -> bool:
    if not src.exists():
        print(f"[跳过] {src} 不存在")
        return False
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*(ignore or [])))
    print(f"[同步] {src} → {dst.relative_to(REPO)}")
    return True


def run(*args) -> int:
    r = subprocess.run(args, cwd=str(REPO), capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    out = (r.stdout or "").strip()
    if out:
        print(out)
    err = (r.stderr or "").strip()
    if r.returncode != 0 and err:
        print(err)
    return r.returncode


def _git(cwd: Path, *args) -> int:
    r = subprocess.run(("git",) + args, cwd=str(cwd), capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    out = (r.stdout or "").strip()
    if out:
        print(out)
    err = (r.stderr or "").strip()
    if r.returncode != 0 and err:
        print(err)
    return r.returncode


def ensure_mirror() -> bool:
    if (MIRROR / "HEAD").exists():
        return True
    print(f"[桥接] 镜像不存在，创建：{MIRROR}")
    try:
        MIRROR.parent.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    if _git(MIRROR.parent, "clone", "--bare", str(REPO), str(MIRROR)) != 0:
        return False
    _git(MIRROR, "remote", "set-url", "origin", ORIGIN_URL)
    return True


def push_retry(n=3) -> bool:
    """经 C 盘镜像推送（本机 E/D 盘仓库直接 push 异常；镜像桥接已验证）"""
    if not ensure_mirror():
        print("[失败] 桥接镜像不可用")
        return False
    for i in range(n):
        _git(MIRROR, "fetch", str(REPO), "+refs/heads/main:refs/remotes/src/main")
        if _git(MIRROR, "push", "origin", "refs/remotes/src/main:refs/heads/main") == 0:
            return True
        if i < n - 1:
            wait = 10 * (i + 1)
            print(f"[重试] push 失败，{wait}s 后第 {i + 2}/{n} 次…")
            time.sleep(wait)
    return False


LOCK = REPO.parent / ".fmpush_publish.lock"   # ⚠ 放在仓库外：放仓库内会被 git add -A 误提交（2026-12-08 实锤一次）


def _lock_acquire(timeout=900, stale=1200):
    """跨进程发布互斥：两个 publish 同时跑会 git 撞车（2026-12-08 热点任务撞守望发布实锤）。
    锁定文件 O_EXCL 创建；超过 stale 秒视为死锁强制接管；等待超 timeout 放弃。"""
    t0 = time.time()
    while True:
        try:
            fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {datetime.now():%Y-%m-%d %H:%M:%S}\n".encode())
            os.close(fd)
            return True
        except FileExistsError:
            try:
                if time.time() - LOCK.stat().st_mtime > stale:
                    LOCK.unlink()
                    continue
            except Exception:  # noqa: BLE001
                pass
            if time.time() - t0 > timeout:
                return False
            time.sleep(5)


def _lock_release():
    try:
        LOCK.unlink()
    except Exception:  # noqa: BLE001
        pass


def main():
    if not _lock_acquire():
        print("[失败] 等待发布锁超时（另一发布进程未结束）")
        sys.exit(1)
    try:
        _main()
    finally:
        _lock_release()


def _main():
    sync(TOOLS / "每日热榜" / "site", REPO / "hot")
    sync(ACC_SITE, REPO / "douyin", ignore=["preview"])   # 账号矩阵数据站（全平台）
    run("git", "add", "-A")
    if run("git", "commit", "-m", f"站点更新 {datetime.now():%Y-%m-%d %H:%M}") != 0:
        print("（无新变更）")
    # 无论本轮有无新提交都推送——上一次推送失败时在这里自愈补推
    if push_retry(3):
        print("[完成] 已推送，线上 1-2 分钟生效（CDN 缓存约 5-10 分钟）")
    else:
        print("[失败] 推送失败（已重试 3 次）——线上未更新！")
        sys.exit(1)


if __name__ == "__main__":
    main()
