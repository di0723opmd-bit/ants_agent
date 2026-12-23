import argparse
import logging
import sys

from .agent import Agent
import os

from .brain import PROVIDERS, build_brain
from .config import Config
from .device import Adb, DeviceError
from .memory import Memory


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ants_agent")
    ap.add_argument("cmd", choices=["run", "dry", "doctor", "status"])
    ap.add_argument("--steps", type=int, default=None, help="s'arrête après N étapes")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = Config.from_env()
    mem = Memory(cfg.db_path)
    if args.cmd == "status":
        print("appels aujourd'hui :", mem.calls_today(), "/", cfg.max_calls_day)
        print("écrans connus :", len(mem.known_screens(1000)), "| leçons :", mem.q("SELECT COUNT(*) c FROM lessons")[0]["c"],
              "| actions :", mem.q("SELECT COUNT(*) c FROM steps")[0]["c"])
        for g in mem.q("SELECT name,priority,last_done,fails FROM goals ORDER BY priority DESC"):
            print(" objectif", g["name"], "priorité", g["priority"], "échecs", g["fails"])
        return 0
    dev = Adb(cfg.adb_path, cfg.serial)
    if args.cmd == "doctor":
        try:
            print("écran :", dev.size(), "| premier plan :", dev.foreground() or "inconnu")
            print("paquets contenant « ant » :", ", ".join(dev.packages("ant")) or "aucun")
            print("Ouvre le jeu, relance « doctor » : le premier plan donne la valeur de ANTS_PACKAGE.")
        except DeviceError as exc:
            print("ERREUR :", exc)
            return 1
        for name, (_u, _m, key_var, _mv) in PROVIDERS.items():
            print(f"clé {name} :", "présente" if os.environ.get(key_var) else f"absente ({key_var})")
        return 0
    brain = build_brain(os.environ)
    if brain is None:
        print("Aucune clé : définis au moins GAMEBOT_GEMINI_API_KEY (clés DÉDIÉES à ce projet).")
        return 1
    if args.cmd == "dry":
        cfg.dry_run = True
    agent = Agent(cfg, mem, dev, brain)
    agent.run(max_steps=args.steps)
    return 0


if __name__ == "__main__":
    sys.exit(main())
