"""Append human-readable bars to an existing log without changing the worker."""
from __future__ import annotations
import argparse
from collections import Counter
import ctypes
from ctypes import wintypes
import datetime as dt
import json
import math
import msvcrt
import os
from pathlib import Path
import time


PHASES = {
    'INITIALIZING': '初始化', 'PILOT_EXTRACTION': '试标',
    'FULL_ANNOTATION': '全量标注',
    'TRAIN_CLAIM_COVERAGE_AUDIT': '命题证据核验',
    'FAILED_DOCUMENT_RECOVERY': '失败论文补标', 'AGGREGATING': '汇总',
    'COMPLETED': '全部完成', 'PARTIAL': '部分完成，存在未完成项',
    'PAUSED': '已暂停', 'INTERRUPTED': '进程中断，等待恢复',
}


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def bar(done, total, width=32):
    fraction = min(1, max(0, done / total)) if total else 0
    filled = math.floor(fraction * width)
    partial = math.floor((fraction * width - filled) * 8)
    if 0 < done < total and filled == 0:
        partial = max(1, partial)
    tip = ['', '▏', '▎', '▍', '▌', '▋', '▊', '▉'][partial] if filled < width else ''
    return '[' + '█' * filled + tip + '░' * (width - filled - bool(tip)) + ']'


def alive(pid):
    if not pid:
        return False
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, int(pid))
    if not handle:
        return False
    try:
        code = wintypes.DWORD()
        return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
    finally:
        kernel.CloseHandle(handle)


class Observer:
    def __init__(self, run):
        self.run = Path(run).resolve()
        self.log = self.run / 'progress.log'
        self.config = load(self.run / 'config.json')
        self.total = sum(1 for _ in (self.run.parent.parent / 'data' / 'corpus.jsonl').open(encoding='utf-8'))
        self.audit_total = self.config['audit']['count']
        self.cache = {}
        self.phase = 'FULL_ANNOTATION'
        self.terminal = None
        self.last_line = 0
        self.last_counts = None

    def records(self, directory):
        records = []
        if not directory.exists():
            return records
        for entry in directory.glob('*.json'):
            try:
                stat = entry.stat()
            except OSError:
                continue
            signature = (stat.st_mtime_ns, stat.st_size)
            cached = self.cache.get(entry)
            if not cached or cached[0] != signature:
                try:
                    cached = (signature, load(entry))
                except (OSError, ValueError):
                    continue
                self.cache[entry] = cached
            records.append(cached[1])
        return records

    def snapshot(self):
        states = self.records(self.run / 'state')
        valid = [s for s in states if s.get('status') == 'VALIDATED']
        audited = self.records(self.run / 'claim_audit')
        audit_valid = [a for a in audited if a.get('status') == 'VALIDATED']
        failed = sum(s.get('status') == 'FAILED' for s in states)
        audit_failed = sum(a.get('status') in ('FAILED', 'BLOCKED') for a in audited)
        flags = sum(bool(s.get('warnings')) for s in valid)
        semantic = dict(Counter(a['model_review']['coverage'] for a in audit_valid))
        return {'annotated': len(valid), 'failed': failed,
                'audit_done': len(audit_valid), 'audit_failed': audit_failed,
                'warnings': flags, 'semantic_coverage': semantic,
                'finding_count': sum(s.get('finding_count', 0) for s in valid)}

    def emit(self, reason, force=False):
        counts = self.snapshot()
        signature = (tuple((k, str(v)) for k, v in counts.items()), self.phase, self.terminal)
        if not force and signature == self.last_counts:
            return
        done = counts['annotated']; audited = counts['audit_done']
        percent = 100 * done / self.total
        audit_percent = 100 * audited / self.audit_total
        task_status = '进行中' if not self.terminal else PHASES.get(self.terminal, self.terminal)
        stamp = dt.datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S%z')
        line = (f'{stamp} 【进度条】 标注 {bar(done, self.total)} '
                f'{done}/{self.total} ({percent:.2f}%) '
                f'| 命题核验 {audited}/{self.audit_total} ({audit_percent:.1f}%) '
                f'| 阶段：{PHASES.get(self.phase, self.phase)} '
                f'| 失败：论文{counts["failed"]}、核验{counts["audit_failed"]} '
                f'| 总任务：{task_status}\n')
        # One append write, preserving all existing worker output and file identity.
        descriptor = os.open(self.log, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_BINARY)
        try:
            os.write(descriptor, line.encode('utf-8'))
        finally:
            os.close(descriptor)
        snapshot = {'time': stamp, 'annotation_total': self.total,
                    'annotation_percent': round(percent, 2),
                    'audit_total': self.audit_total, 'audit_percent': round(audit_percent, 2),
                    'phase': self.phase, 'task_status': self.terminal or 'RUNNING',
                    'update_reason': reason, **counts}
        destination = self.run / 'progress_bar_status.json'
        tmp = destination.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        tmp.replace(destination)
        self.last_counts = signature
        self.last_line = time.monotonic()

    def run_forever(self):
        lock = (self.run / 'progress_observer.lock').open('a+b')
        lock.write(b'0'); lock.flush(); lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        # Read historical phase only; do not replay historical completions.
        with self.log.open('r', encoding='utf-8') as source:
            for text in source:
                try:
                    entry = json.loads(text)
                except ValueError:
                    continue
                self.phase = entry.get('phase', self.phase)
                if entry.get('event') in ('FINISHED', 'PAUSED'):
                    self.terminal = entry.get('status', 'PAUSED')
                if entry.get('event') == 'STARTED':
                    self.terminal = None
            self.emit('OBSERVER_STARTED', force=True)
            pid = self.run / 'progress_observer.json'
            pid.write_text(json.dumps({'pid': os.getpid(), 'started': dt.datetime.now().astimezone().isoformat(),
                                       'run_dir': str(self.run), 'mode': 'append-only observer'}, ensure_ascii=False, indent=2), encoding='utf-8')
            if self.terminal:
                return
            while True:
                text = source.readline()
                if text and text.endswith('\n'):
                    try:
                        entry = json.loads(text)
                    except ValueError:
                        continue  # Includes this observer's own progress lines.
                    self.phase = entry.get('phase', self.phase)
                    event = entry.get('event')
                    if event in ('FINISHED', 'PAUSED'):
                        self.terminal = entry.get('status', 'PAUSED')
                        self.emit(event, force=True)
                        return
                    if event in ('ITEM_COMPLETED', 'ITEM_FAILED', 'AUDIT_ITEM_COMPLETED',
                                 'STAGE_STARTED', 'STARTED', 'VALIDATION_RETRY', 'HTTP_RETRY'):
                        self.emit(event)
                else:
                    if text:
                        # Do not parse a concurrently written partial line.
                        source.seek(source.tell() - len(text.encode('utf-8')))
                    if time.monotonic() - self.last_line >= 60:
                        try:
                            process = load(self.run / 'process.json')
                            if not alive(process['worker_pid']) and not alive(process['supervisor_pid']):
                                self.phase = 'INTERRUPTED'
                        except (OSError, ValueError, KeyError):
                            pass
                        self.emit('HEARTBEAT', force=True)
                    time.sleep(0.5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--run-dir', required=True)
    args = parser.parse_args()
    Observer(args.run_dir).run_forever()
