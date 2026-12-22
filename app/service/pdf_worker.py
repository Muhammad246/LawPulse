"""Isolated, time-bounded PDF worker. Import only after memory limits are active."""

import io
import json
import sys
from pathlib import Path


def limit_memory():
    cap = 384 * 1024 * 1024
    if sys.platform != "win32":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
        return
    import ctypes as c
    from ctypes import wintypes as w

    class Basic(c.Structure):
        _fields_ = [
            ("process_time", c.c_int64),
            ("job_time", c.c_int64),
            ("flags", w.DWORD),
            ("minimum", c.c_size_t),
            ("maximum", c.c_size_t),
            ("count", w.DWORD),
            ("affinity", c.c_size_t),
            ("priority", w.DWORD),
            ("scheduling", w.DWORD),
        ]

    class Extended(c.Structure):
        _fields_ = [
            ("basic", Basic),
            ("io", c.c_uint64 * 6),
            ("memory", c.c_size_t),
            ("other", c.c_size_t * 3),
        ]

    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = w.HANDLE
    kernel.GetCurrentProcess.restype = w.HANDLE
    job = w.HANDLE(kernel.CreateJobObjectW(None, None))
    limits = Extended()
    limits.basic.flags = 0x100  # JOB_OBJECT_LIMIT_PROCESS_MEMORY
    limits.memory = cap
    if not (
        job
        and kernel.SetInformationJobObject(job, 9, c.byref(limits), c.sizeof(limits))
        and kernel.AssignProcessToJobObject(job, w.HANDLE(kernel.GetCurrentProcess()))
    ):
        raise RuntimeError("Unable to enforce PDF memory limit")


if __name__ == "__main__":
    limit_memory()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from document_parser import InvalidDocument, extract_text_from_pdf

    try:
        result = extract_text_from_pdf(
            io.BytesIO(sys.stdin.buffer.read()), int(sys.argv[1]), int(sys.argv[2])
        )
    except InvalidDocument as exc:
        result = {"error": str(exc)}
    print(json.dumps(result))
