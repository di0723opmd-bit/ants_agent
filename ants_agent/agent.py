"""La boucle : regarder -> décider -> vérifier (garde-fou) -> agir -> constater -> apprendre."""
import logging
import os
import random
import time
from collections import deque

from . import guard
from .brain import BrainBusy, BrainError
from .device import DeviceError, distance, prepare_image

log = logging.getLogger("ants")
STRATEGY_PATH = os.path.join(os.path.dirname(__file__), "strategy.md")


class Agent:
    def __init__(self, cfg, mem, device, brain, clock=time.time, sleep=time.sleep, rng=None, strategy=None):
        self.cfg, self.mem, self.dev, self.brain = cfg, mem, device, brain
        self.clock, self.sleep, self.rng = clock, sleep, rng or random.Random()
        if strategy is None:
            try:
                with open(STRATEGY_PATH, encoding="utf-8") as f:
                    strategy = f.read()
            except OSError:
                strategy = ""
        self.strategy = strategy
        self.goal, self.goal_steps = None, 0
        self.pending = None                 # (écran, bouton) de la dernière action, pour enregistrer où elle a mené
        self.last_screen = ""
        self.refused = ""
        self.same = 0
        self.fg_fail = 0
        self.errors = 0
        self.fps = deque(maxlen=3)
        self.since_pause = 0

    # ------------------------------------------------------------------ une étape
    def step(self):
        if os.path.exists(self.cfg.kill_file):
            return "stop"
        if self.mem.calls_today(self.clock()) >= self.cfg.max_calls_day:
            return "budget"
        try:
            if self.cfg.package:
                fg = self.dev.foreground()
                if fg != self.cfg.package:
                    self.fg_fail += 1
                    if self.fg_fail > 4:
                        log.warning("Le jeu ne revient pas au premier plan (%s) : arrêt", fg or "inconnu")
                        return "stop"
                    log.info("Le jeu n'est pas au premier plan (%s) : on le relance", fg or "inconnu")
                    if not self.cfg.dry_run:
                        self.dev.launch(self.cfg.package)
                    self.sleep(8)
                    return "relaunch"
                self.fg_fail = 0
            if self.goal is None:
                self.goal = self.mem.due_goal(self.clock())
                self.goal_steps = 0
                if self.goal is None:
                    return "idle"
                log.info("Objectif : %s", self.goal["name"])
            return self._act()
        except DeviceError as exc:
            self.errors += 1
            log.warning("Appareil : %s", exc)
            if self.errors >= 5:
                return "stop"
            self.sleep(10)
            return "pause"

    def _context(self):
        return {"goal": self.goal["description"], "strategy": self.strategy, "known_screens": self.mem.known_screens(),
                "lessons": self.mem.lessons_for(self.last_screen), "routes": self.mem.routes_from(self.last_screen),
                "recent": self.mem.recent_steps(6), "refused": self.refused}

    def _act(self):
        jpeg, fp = prepare_image(self.dev.screenshot())
        try:
            d = self.brain.decide(jpeg, self._context())
        except BrainBusy as exc:
            log.info("Modèles occupés (%s) : pause %s s", exc, self.cfg.pause_s)
            self.sleep(self.cfg.pause_s)
            return "pause"
        except BrainError as exc:
            self.errors += 1
            log.warning("Modèle : %s", exc)
            if self.errors >= 5:
                return "stop"
            self.sleep(20)
            return "pause"
        self.errors = 0
        self.mem.count_call(self.clock())
        self.mem.seen_screen(d["screen"], d["summary"], self.clock())
        if self.pending:                                     # où a mené la dernière action ?
            self.mem.transition(self.pending[0], self.pending[1], d["screen"], self.pending[2])
            self.pending = None
        for t in d["timers"]:
            self.mem.set_timer(t["name"], t["seconds"], self.clock())
        if d["lesson"]:
            self.mem.add_lesson(d["lesson"], d["screen"], self.clock())
        self.last_screen = d["screen"]
        self.goal_steps += 1
        name = self.goal["name"]

        ok, why = guard.check(d, self.cfg.allow_items)
        if not ok:
            log.warning("REFUSÉ par le garde-fou : %s (écran %s, bouton « %s »)", why, d["screen"], d["label"])
            self.refused = why
            self.mem.log_step(name, d["screen"], d, "refusé : " + why, None, self.cfg.dry_run, self.clock())
            self.mem.add_lesson(f"Ne pas toucher « {d['label']} » ({why}).", d["screen"], self.clock())
            if not self.cfg.dry_run:
                self.dev.back()
            self._maybe_end(d, False)
            return "refused"
        self.refused = ""

        if not self.cfg.dry_run:
            if d["action"] == "tap":
                self.dev.tap(d["x"], d["y"])
            elif d["action"] == "swipe":
                self.dev.swipe(d["x"], d["y"], d["x2"], d["y2"])
            elif d["action"] == "back":
                self.dev.back()
        self.sleep(self.rng.uniform(*self.cfg.delay_s) if d["action"] != "wait" else 4.0)

        changed = None
        if not self.cfg.dry_run and d["action"] in ("tap", "swipe", "back"):
            _, fp2 = prepare_image(self.dev.screenshot())
            changed = distance(fp, fp2) > 2
            self.pending = (d["screen"], d["label"] or d["action"], changed)
            self.same = 0 if changed else self.same + 1
            if not changed:
                self.mem.add_lesson(f"Toucher « {d['label']} » à cet endroit n'a rien changé.", d["screen"], self.clock())
            if self.same >= self.cfg.stuck_after:
                log.info("Écran figé après %s actions : retour arrière", self.same)
                self.dev.back()
                self.same = 0
                self._maybe_end(d, False, force=True)
        self.mem.log_step(name, d["screen"], d, "ok", changed, self.cfg.dry_run, self.clock())
        log.info("[%s] %s -> %s « %s » (%s)", name, d["screen"], d["action"], d["label"], d["reason"][:80])
        self._maybe_end(d, d["goal_done"])
        return "acted"

    def _maybe_end(self, d, done, force=False):
        if done or force or self.goal_steps >= self.cfg.goal_max_steps:
            ok = bool(done)
            self.mem.finish_goal(self.goal["name"], ok, self.clock())
            log.info("Objectif %s : %s (%s étapes)", self.goal["name"], "accompli" if ok else "abandonné", self.goal_steps)
            self.goal, self.goal_steps = None, 0

    # ------------------------------------------------------------------ sessions avec repos
    def run(self, max_steps=None):
        steps = 0
        while True:
            end = self.clock() + self.cfg.session_min * 60
            while self.clock() < end:
                status = self.step()
                steps += 1
                if status in ("stop", "budget"):
                    log.info("Arrêt : %s", "fichier STOP, erreurs ou jeu absent" if status == "stop" else "budget d'appels du jour atteint")
                    return status
                if status == "acted":
                    self.since_pause += 1
                    if self.since_pause >= self.cfg.pause_every and self.cfg.pause_s:
                        self.since_pause = 0
                        log.info("Pause de %s s (toutes les %s actions)", self.cfg.pause_s, self.cfg.pause_every)
                        self.sleep(self.cfg.pause_s)
                if status == "idle":
                    soon = [t for t in (self.mem.next_goal_time(), self.mem.next_timer(self.clock())) if t]
                    wait = min(1800, max(60, (min(soon) - self.clock()) if soon else 600))
                    log.info("Rien à faire : attente %s min", int(wait // 60))
                    self.sleep(wait)
                if max_steps is not None and steps >= max_steps:
                    return "steps"
            rest = self.rng.uniform(*self.cfg.rest_min) * 60
            log.info("Session finie : repos %s min", int(rest // 60))
            self.sleep(rest)
