"""Verify the Linux PID 1 settings of the CI test container."""

import subprocess
import sys


def check_runtime(status, mountinfo):
    fields = {}
    for line in status.splitlines():
        key, sep, value = line.partition(":")
        if sep:
            fields[key] = value.split()

    for key in ("Uid", "Gid"):
        if fields.get(key) != ["101"] * 4:
            raise ValueError(f"Expected all PID 1 {key} values to be 101")
    if fields.get("NoNewPrivs") != ["1"]:
        raise ValueError("PID 1 must have NoNewPrivs enabled")
    for key in ("CapEff", "CapPrm", "CapBnd"):
        bits = fields.get(key, [])
        if len(bits) != 1 or set(bits[0]) != {"0"}:
            raise ValueError(f"Expected an empty PID 1 {key} capability mask")

    mounts = {}
    for line in mountinfo.splitlines():
        left, sep, right = line.partition(" - ")
        parts = left.split()
        if not sep or len(parts) < 6 or not right.split():
            raise ValueError("Malformed mountinfo record")
        path = parts[4]
        if path in ("/", "/tmp"):
            if path in mounts:
                raise ValueError(f"Ambiguous mount at {path}")
            mounts[path] = (set(parts[5].split(",")), right.split()[0])

    root, _ = mounts.get("/", (set(), None))
    if "ro" not in root or "rw" in root:
        raise ValueError("Expected a read-only root mount")
    temp, fs = mounts.get("/tmp", (set(), None))
    if fs != "tmpfs" or not {"rw", "noexec", "nosuid"} <= temp or "ro" in temp:
        raise ValueError("Expected /tmp on tmpfs with rw,noexec,nosuid")


def read_proc(name):
    return subprocess.check_output(
        ["docker", "exec", "platform-cicd-test", "cat", f"/proc/1/{name}"],
        text=True, timeout=15,
    )


if __name__ == "__main__":
    try:
        check_runtime(read_proc("status"), read_proc("mountinfo"))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"Runtime verification failed: {exc}")
    print("PID 1 identity, privilege and mount checks passed")
