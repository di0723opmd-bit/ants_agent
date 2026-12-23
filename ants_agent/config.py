"""Réglages lus dans l'environnement. Aucune clé n'est écrite dans le code ni dans la base."""
import os
from dataclasses import dataclass


def _num(name, default, low, high, kind=int):
    try:
        return max(low, min(high, kind(os.environ.get(name, default))))
    except ValueError:
        return default


@dataclass
class Config:
    package: str = ""                 # ANTS_PACKAGE : nom du paquet Android du jeu (voir « doctor »)
    adb_path: str = "adb"
    serial: str = ""                  # ADB_SERIAL (si plusieurs appareils)
    db_path: str = "ants.db"
    kill_file: str = "STOP"           # créer ce fichier arrête l'agent
    dry_run: bool = False             # True : décide et journalise, ne touche à rien
    allow_items: bool = False         # ALLOW_SPEND=items : peut utiliser des accélérateurs ; les diamants et l'argent réel : jamais
    max_calls_day: int = 400
    session_min: int = 25
    rest_min: tuple = (20, 60)
    delay_s: tuple = (2.0, 5.0)
    goal_max_steps: int = 25
    pause_every: int = 15             # PAUSE_EVERY_STEPS : une pause toutes les N actions
    pause_s: int = 180                # PAUSE_S : durée de cette pause (3 min)
    stuck_after: int = 4              # écrans identiques de suite avant de reculer

    @classmethod
    def from_env(cls):
        e = os.environ
        return cls(
            package=e.get("ANTS_PACKAGE", "").strip(), adb_path=e.get("ADB_PATH", "adb"), serial=e.get("ADB_SERIAL", "").strip(),
            db_path=e.get("ANTS_DB", "ants.db"), kill_file=e.get("ANTS_KILL_FILE", "STOP"),
            dry_run=e.get("DRY_RUN", "").lower() in ("1", "true", "yes", "on"),
            allow_items=e.get("ALLOW_SPEND", "none").lower() == "items",
            max_calls_day=_num("MAX_CALLS_DAY", 400, 10, 5000), session_min=_num("SESSION_MIN", 25, 1, 240),
            rest_min=(_num("REST_MIN_LOW", 20, 1, 600), _num("REST_MIN_HIGH", 60, 1, 1200)),
            goal_max_steps=_num("GOAL_MAX_STEPS", 25, 5, 100),
            pause_every=_num("PAUSE_EVERY_STEPS", 15, 1, 1000), pause_s=_num("PAUSE_S", 180, 0, 3600),
        )
