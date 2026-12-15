"""Windows 實體磁碟累積 bytes 與單程序邏輯 I/O。實體計數包含其他工作。"""
from __future__ import annotations

import ctypes as ct
import time
from ctypes import wintypes as win


class Raw(ct.Structure):
    _fields_ = [("status", win.DWORD), ("timestamp", win.FILETIME),
                ("first", ct.c_longlong), ("second", ct.c_longlong), ("multi", win.DWORD)]


class JobIo(ct.Structure):
    # JOBOBJECT_BASIC_AND_IO_ACCOUNTING_INFORMATION，含已退出的同 Job 子程序。
    _fields_ = [("times", ct.c_longlong * 4), ("counts", win.DWORD * 4),
                ("io", ct.c_uint64 * 6)]


class Meter:
    def __init__(self, disks):
        self.pdh = ct.WinDLL("pdh")
        self.query = win.HANDLE()
        self.counters = {}
        self.check(self.pdh.PdhOpenQueryW(None, 0, ct.byref(self.query)))
        for disk in disks:
            for operation in ("Read", "Write"):
                path = rf"\PhysicalDisk({disk})\Disk {operation} Bytes/sec"
                handle = win.HANDLE()
                self.check(self.pdh.PdhAddEnglishCounterW(self.query, path, 0, ct.byref(handle)))
                self.counters[f"{disk}_{operation}"] = handle
        self.sample()

    @staticmethod
    def check(status):
        if status:
            raise RuntimeError(f"pdh_error:{status}")

    def sample(self):
        self.check(self.pdh.PdhCollectQueryData(self.query))
        values = {}
        for key, handle in self.counters.items():
            raw = Raw()
            self.check(self.pdh.PdhGetRawCounterValue(handle, None, ct.byref(raw)))
            if raw.status not in (0, 1):
                raise RuntimeError("missing_disk_counter")
            values[key] = raw.first
        io = (ct.c_uint64 * 6)()
        if not ct.windll.kernel32.GetProcessIoCounters(win.HANDLE(-1), ct.byref(io)):
            raise ct.WinError()
        values.update(process_read=io[3], process_write=io[4], elapsed_ms=time.monotonic_ns()//1000000)
        accounting = JobIo()
        if ct.windll.kernel32.QueryInformationJobObject(
                None, 8, ct.byref(accounting), ct.sizeof(accounting), None):
            values.update(job_read=accounting.io[3], job_write=accounting.io[4])
        return values

    def delta(self, start):
        diff = {k: v - start[k] for k, v in self.sample().items()}
        if min(diff.values()) < 0:
            raise ValueError("counter_reset")
        return diff

    def close(self):
        self.check(self.pdh.PdhCloseQuery(self.query))
