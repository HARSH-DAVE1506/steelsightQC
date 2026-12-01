import os, shutil
from pathlib import Path


def temp_c():
    try:
        return int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000
    except Exception:
        return None


def meminfo():
    try:
        m = {l.split(":")[0]: int(l.split()[1]) // 1024 for l in open("/proc/meminfo")}
        return m["MemTotal"], m["MemAvailable"]
    except Exception:
        return None, None


def health():
    total, free = meminfo()
    d = shutil.disk_usage(Path(__file__).parent)
    return {"temp_c": temp_c(), "ram_total_mb": total, "ram_free_mb": free,
            "disk_free_gb": round(d.free / 1e9, 1), "load": round(os.getloadavg()[0], 2), "cores": os.cpu_count()}
