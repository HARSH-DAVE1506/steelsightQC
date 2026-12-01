import datetime as dt, os, signal, subprocess, sys
from . import db, dataset
from .config import cfg, ROOT, DATA
from .engine import engine
from .system import meminfo

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def window(now, t):
    """Return hours left in the active training window, or None. Handles windows crossing midnight."""
    sh, sm = map(int, t["start"].split(":"))
    eh, em = map(int, t["end"].split(":"))
    for back in (0, 1):
        day = now.date() - dt.timedelta(days=back)
        if DAYS[day.weekday()] not in t["days"]:
            continue
        a = dt.datetime.combine(day, dt.time(sh, sm))
        b = dt.datetime.combine(day, dt.time(eh, em))
        if b <= a:
            b += dt.timedelta(days=1)
        if a <= now < b:
            return (b - now).total_seconds() / 3600
    return None


class Scheduler:
    def __init__(self):
        self.proc, self.run_id, self.deadline, self.last_window = None, None, None, None

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, trigger="manual", hours=0.0):
        if self.running():
            raise ValueError("Training is already running")
        if engine.auto:
            raise ValueError("Stop auto inspection before training")
        _, free = meminfo()
        if free is not None and free < cfg["training"]["min_free_ram_mb"]:
            raise ValueError(f"Only {free} MB RAM free; training needs {cfg['training']['min_free_ram_mb']} MB")
        self.run_id = db.run("INSERT INTO runs(started,status,trigger) VALUES(?, 'running', ?)", (db.now(), trigger))
        self.deadline = dt.datetime.now() + dt.timedelta(hours=hours + 0.5) if hours else None
        log = open(DATA / "runs" / f"run{self.run_id}.log", "w")
        env = dict(os.environ, STEELSIGHT_HOURS=f"{hours * 0.85:.2f}")   # leave time to validate and export
        self.proc = subprocess.Popen([sys.executable, "-m", "qc.trainer", str(self.run_id)], cwd=ROOT,
                                     stdout=log, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        return self.run_id

    def cancel(self, why="Cancelled by operator"):
        if self.running():
            os.killpg(self.proc.pid, signal.SIGTERM)
            self.proc.wait(10)
            db.run("UPDATE runs SET status='cancelled', ended=?, message=? WHERE id=? AND status='running'",
                   (db.now(), why, self.run_id))

    def tick(self, now=None):
        now = now or dt.datetime.now()
        t = cfg["training"]
        if self.proc and self.proc.poll() is not None:
            db.run("UPDATE runs SET status='failed', ended=?, message='Process exited unexpectedly; see log'"
                   " WHERE id=? AND status='running'", (db.now(), self.run_id))
            self.proc = None
        if self.running():
            if self.deadline and now > self.deadline:
                self.cancel("Stopped: night window ended")
            return
        left = window(now, t)
        if not t["enabled"] or left is None or left < 1:
            return
        if engine.auto:                      # auto mode left on after the shift: stop it once the line is idle
            last = db.one("SELECT MAX(ts) t FROM inspections")["t"] or 0
            if db.now() - last < t["idle_minutes"] * 60:
                return
            engine.set_auto(False)
        key = (now + dt.timedelta(hours=left)).strftime("%Y-%m-%d")      # one attempt per window
        if key == self.last_window or dataset.stats()["new_since_training"] < t["min_new_images"]:
            return
        recent = db.one("SELECT MAX(started) s FROM runs WHERE trigger='scheduled'")["s"]
        if recent and db.now() - recent < 20 * 3600:
            return
        try:
            self.start("scheduled", left)
            self.last_window = key
        except ValueError:
            pass

    def loop(self, stop):
        db.run("UPDATE runs SET status='failed', message='Interrupted by restart' WHERE status='running'")
        while not stop.wait(30):
            self.tick()


scheduler = Scheduler()
