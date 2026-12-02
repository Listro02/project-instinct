"""Resource diagnostics/soft memory targets; storage remains a hard run gate."""
import ctypes
import os
import platform
from pathlib import Path


def artifact_bytes(root, limits=None):
    """Logical bytes including pending files; count adopted shared roots once.

    Isolated library/test roots retain their own allowance. Production CLIs
    restrict outputs to the configured research roots. No allocated-size claim.
    """
    root = Path(root).resolve()
    roots = [root]
    if limits and limits.get('artifact_total_roots'):
        workspace = Path(__file__).resolve().parents[1]
        configured = [(workspace / p).resolve() for p in limits['artifact_total_roots']]
        if any(root.is_relative_to(p) for p in configured):
            roots = configured
    return sum(p.stat().st_size for directory in roots for p in directory.rglob('*') if p.is_file())


def check_artifact_allowance(root, limits, extra_bytes=0):
    total = artifact_bytes(root, limits)
    if total + extra_bytes > limits['new_bc_rl_artifacts_limit_gib'] * 1024**3:
        raise ValueError('Shared research artifact allowance exhausted')
    return total


def memory_snapshot(limits):
    result = dict(platform=platform.platform(), pid=os.getpid(), measured=False)
    if os.name == 'nt':
        from ctypes import wintypes
        class MemoryStatus(ctypes.Structure):
            _fields_ = [('length', wintypes.DWORD), ('load', wintypes.DWORD)] + [
                (n, ctypes.c_ulonglong) for n in ('total_phys', 'avail_phys', 'total_page', 'avail_page', 'total_virtual', 'avail_virtual', 'extended')]
        class Counters(ctypes.Structure):
            _fields_ = [('cb', wintypes.DWORD), ('faults', wintypes.DWORD)] + [
                (n, ctypes.c_size_t) for n in ('peak_working_set', 'working_set', 'peak_paged', 'paged', 'peak_nonpaged', 'nonpaged', 'pagefile', 'peak_pagefile')]
        status, counters = MemoryStatus(), Counters()
        status.length, counters.cb = ctypes.sizeof(status), ctypes.sizeof(counters)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        psapi = ctypes.WinDLL('psapi', use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if kernel.GlobalMemoryStatusEx(ctypes.byref(status)) and psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            result.update(measured=True, process_rss_bytes=counters.working_set,
                          process_peak_rss_bytes=counters.peak_working_set, available_system_bytes=status.avail_phys,
                          total_system_bytes=status.total_phys)
    result['warnings'] = []
    if result['measured']:
        if result['process_rss_bytes'] > limits['research_memory_target_gib']*1024**3:
            result['warnings'].append('process_memory_above_guidance')
        if result['available_system_bytes'] < limits['system_available_memory_target_gib']*1024**3:
            result['warnings'].append('system_available_memory_below_guidance')
    result['memory_targets_are_guidance'] = True
    return result
