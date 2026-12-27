"""Windows-only job rate-control feasibility check. No external process targets."""
import ctypes as c
import json
import subprocess
import sys

NET_RATE = 32  # JobObjectNetRateControlInformation in winnt.h
ENABLE_MAX = 1 | 2


class Rate(c.Structure):
    _fields_ = [("bandwidth", c.c_uint64), ("flags", c.c_uint32), ("dscp", c.c_uint8)]


def check(ok, step):
    if not ok:
        code = c.get_last_error()
        raise OSError(f"{step} failed ({code}): {c.FormatError(code).strip()}")


def trial():
    # A fresh pair per window prevents late responses contaminating the next.
    import loopback
    import statistics
    try:
        rows = loopback.run("udp", 4, 20, 1200, direction="upload")
    except TimeoutError:
        return {"timeout": True}
    return dict(exchanges=len(rows), up_bytes=sum(r["up_bytes"] for r in rows),
                median_ms=statistics.median(r["rtt_ms"] for r in rows),
                max_ms=max(r["rtt_ms"] for r in rows))


def probe(loopback=False):
    kernel = c.WinDLL("kernel32", use_last_error=True)
    handle, word = c.c_void_p, c.c_uint32

    def bind(name, result, *args):
        f = getattr(kernel, name)
        f.restype, f.argtypes = result, args
        return f

    create = bind("CreateJobObjectW", handle, handle, c.c_wchar_p)
    assign = bind("AssignProcessToJobObject", c.c_int, handle, handle)
    current = bind("GetCurrentProcess", handle)
    set_info = bind("SetInformationJobObject", c.c_int, handle, word, handle, word)
    query = bind("QueryInformationJobObject", c.c_int, handle, word, handle, word, handle)
    close = bind("CloseHandle", c.c_int, handle)
    job = create(None, None)
    check(job, "create")
    try:
        # Membership lasts until this disposable Python process exits.
        check(assign(job, current()), "assign self")
        observed = []
        limits = (0, 4096, 0) if loopback else (125000, 250000, 0)
        for limit in limits:
            request = Rate(limit, ENABLE_MAX if limit else 0, 0)
            if limit or observed:  # Fresh jobs have no rule to clear.
                check(set_info(job, NET_RATE, c.byref(request), c.sizeof(request)), f"set {limit}")
            actual = Rate()
            check(query(job, NET_RATE, c.byref(actual), c.sizeof(actual), None), "query")
            if actual.flags != request.flags or (limit and actual.bandwidth != limit):
                raise ValueError(f"Unexpected readback for {limit}")
            sample = dict(flags=actual.flags, bandwidth=actual.bandwidth)
            if loopback:
                sample.update(trial())
            observed.append(sample)
        return observed
    finally:
        close(job)


if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("Windows required")
    if sys.argv[1:] in (["--worker"], ["--worker", "--loopback"]):
        try:
            active = "--loopback" in sys.argv
            print(json.dumps(dict(readback=probe(active), loopback_only=active)))
        except (OSError, ValueError) as exc:
            raise SystemExit(str(exc))
    elif sys.argv[1:] in ([], ["--loopback"]):
        result = subprocess.run([sys.executable, __file__, "--worker", *sys.argv[1:]], timeout=25)
        raise SystemExit(result.returncode)
    else:
        raise SystemExit("Usage: python job_probe.py [--loopback]")
