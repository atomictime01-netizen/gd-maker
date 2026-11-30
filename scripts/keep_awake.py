r"""Keep Windows from going to sleep while a long job runs (for example the section build).

Why: the section build takes about two days. A laptop that goes to sleep pauses it. A looping video in Media
Player did the job but leaked memory: 36 GB of commit in 10 hours (2026-11-27), enough to starve the build.

How: SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) is a power request held by this process, the
same thing a playing video holds. It changes no settings and ends when this script ends. It stops idle sleep
only: closing the lid or choosing Sleep still sleeps, and the screen may still turn off.

Usage:  .venv\Scripts\python.exe -I scripts\keep_awake.py <pid>
        <pid> = the process to wait for (the job's main Python process); the script releases the request and
        exits when that process ends.
"""
import ctypes
import sys
import time

ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
PROCESS_QUERY_LIMITED_INFORMATION, STILL_ACTIVE = 0x1000, 259


def main() -> int:
    pid = int(sys.argv[1])
    k32 = ctypes.windll.kernel32
    handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        print(f"process {pid} not found")
        return 1
    if not k32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED):
        print("SetThreadExecutionState failed")
        return 1
    print(time.strftime("%H:%M"), f"holding the PC awake while process {pid} runs", flush=True)
    code = ctypes.c_ulong()
    while k32.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value == STILL_ACTIVE:
        time.sleep(60)
    k32.SetThreadExecutionState(ES_CONTINUOUS)
    print(time.strftime("%H:%M"), f"process {pid} ended; released", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
