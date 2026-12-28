"""Use at most one logical processor per core in a dedicated Windows CPU worker."""

import ctypes as c
import os
from contextlib import contextmanager


class Logical(c.Structure):
    _fields_ = [("mask", c.c_size_t), ("relationship", c.c_int), ("payload", c.c_uint64 * 2)]


def choose(entries, allowed, minimum):
    selected = 0
    for entry in entries:
        available = entry.mask & allowed
        if entry.relationship == 0 and available:  # RelationProcessorCore
            selected |= available & -available
    return selected if selected.bit_count() >= minimum else allowed


def topology(minimum):
    if os.name != "nt" or c.sizeof(Logical) != 32:
        raise OSError("requires Windows x64")
    api = c.WinDLL("kernel32", use_last_error=True)
    mask = c.c_size_t
    info = api.GetLogicalProcessorInformation
    info.argtypes = [c.POINTER(Logical), c.POINTER(c.c_uint32)]
    info.restype = c.c_int
    n = c.c_uint32()
    info(None, c.byref(n))
    if not 0 < n.value <= 1024 * 1024 or n.value % c.sizeof(Logical):
        raise OSError("invalid topology")
    entries = (Logical * (n.value // c.sizeof(Logical)))()
    if not info(entries, c.byref(n)):
        raise c.WinError(c.get_last_error())
    api.GetCurrentProcess.restype = c.c_void_p
    process = api.GetCurrentProcess()
    api.GetProcessAffinityMask.argtypes = [c.c_void_p, c.POINTER(mask), c.POINTER(mask)]
    api.SetProcessAffinityMask.argtypes = [c.c_void_p, mask]
    current, system = mask(), mask()
    if not api.GetProcessAffinityMask(process, c.byref(current), c.byref(system)):
        raise c.WinError(c.get_last_error())
    selected = choose(entries, current.value, minimum)

    def apply(value):
        if not api.SetProcessAffinityMask(process, value):
            raise c.WinError(c.get_last_error())

    return current.value, selected, apply


@contextmanager
def physical(minimum):
    try:
        initial, reduced, change = topology(minimum)
        if initial != reduced:
            change(reduced)
    except OSError:
        yield
        return
    try:
        yield
    finally:
        if initial != reduced:
            change(initial)
