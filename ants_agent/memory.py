"""Mémoire SQLite : carte des écrans, journal, leçons, minuteries, objectifs, budget d'appels."""
import os
import sqlite3
import threading
import time

SCHEMA = os.path.join(os.path.dirname(__file__), "schema.sql")

# Objectifs de départ (modifiables dans la base). L'agent choisit le « comment » ; le code choisit le « quoi, et quand ».
DEFAULT_GOALS = [
    ("rewards", "Réclamer toutes les récompenses gratuites visibles : pastilles rouges, « Tout réclamer », éclosion gratuite quand le "
                "minuteur est à zéro, récompenses d'événements, pointage quotidien.", 100, 3600),
    ("daily_list", "Ouvrir la « Liste à faire » (Mission) et avancer les tâches quotidiennes qui ne coûtent rien.", 90, 7200),
    ("queues", "Garder les files occupées : construction, recherche (flore fongique), incubation, formation de troupes. "
               "Lancer ce qui est libre, choisir l'option marquée « Recommandé » quand il y en a une.", 80, 1800),
    ("alliance", "Alliance : aider les membres (« Aide »), réclamer les cadeaux, contribuer à l'évolution avec ce qui est gratuit.", 70, 3600),
    ("hunt", "Chasse automatique de créatures sauvages avec la stamina disponible, cible la plus forte que les formations battent.", 60, 5400),
    ("collect", "Envoyer ou rappeler les fourmis ouvrières pour récolter ; collecter les explorations terminées.", 50, 3600),
    ("explore", "Explorer un écran ou un menu que tu n'as jamais vu (voir la liste des écrans connus), le décrire, puis revenir à l'accueil. "
                "Ne rien acheter, ne rien dépenser.", 10, 900),
]


class Memory:
    def __init__(self, path=":memory:"):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with open(SCHEMA, encoding="utf-8") as f:
            self.db.executescript(f.read())
        for name, desc, prio, cool in DEFAULT_GOALS:
            self.db.execute("INSERT OR IGNORE INTO goals(name,description,priority,cooldown_s) VALUES (?,?,?,?)", (name, desc, prio, cool))
        self.db.commit()

    def q(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def x(self, sql, args=()):
        with self.lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            return cur

    # --- budget d'appels
    @staticmethod
    def day(now=None):
        return time.strftime("%Y-%m-%d", time.gmtime(now or time.time()))

    def calls_today(self, now=None):
        r = self.q("SELECT count FROM calls WHERE day=?", (self.day(now),))
        return r[0]["count"] if r else 0

    def count_call(self, now=None):
        self.x("INSERT INTO calls(day,count) VALUES (?,1) ON CONFLICT(day) DO UPDATE SET count=count+1", (self.day(now),))

    # --- écrans et transitions
    def seen_screen(self, name, summary, now=None):
        now = now or time.time()
        name = (name or "inconnu")[:60]
        self.x("INSERT INTO screens(name,summary,visits,first_seen,last_seen) VALUES (?,?,1,?,?) "
               "ON CONFLICT(name) DO UPDATE SET visits=visits+1,last_seen=?,summary=COALESCE(NULLIF(?, ''),summary)",
               (name, (summary or "")[:200], now, now, now, (summary or "")[:200]))

    def known_screens(self, limit=60):
        return [r["name"] for r in self.q("SELECT name FROM screens ORDER BY visits DESC LIMIT ?", (limit,))]

    def transition(self, src, label, dst, ok):
        self.x("INSERT INTO transitions(from_screen,via_label,to_screen,count,ok_count) VALUES (?,?,?,1,?) "
               "ON CONFLICT(from_screen,via_label,to_screen) DO UPDATE SET count=count+1, ok_count=ok_count+?",
               (src[:60], label[:60], dst[:60], int(ok), int(ok)))

    def routes_from(self, screen, limit=8):
        return [dict(r) for r in self.q("SELECT via_label,to_screen,ok_count,count FROM transitions WHERE from_screen=? AND ok_count>0 "
                                        "ORDER BY ok_count DESC LIMIT ?", (screen, limit))]

    # --- journal
    def log_step(self, goal, screen, d, verdict, changed, dry, now=None):
        self.x("INSERT INTO steps(ts,goal,screen,action,label,x,y,spends,reason,verdict,changed,dry) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               (now or time.time(), goal, screen, d.get("action"), str(d.get("label", ""))[:80], d.get("x"), d.get("y"),
                d.get("spends"), str(d.get("reason", ""))[:200], verdict, None if changed is None else int(changed), int(dry)))

    def recent_steps(self, n=6):
        return [dict(r) for r in self.q("SELECT screen,action,label,verdict,changed FROM steps ORDER BY id DESC LIMIT ?", (n,))][::-1]

    # --- leçons
    def add_lesson(self, text, screen="", now=None):
        text = " ".join(str(text or "").split())[:240]
        if len(text) < 15:
            return False
        self.x("INSERT OR IGNORE INTO lessons(ts,screen,text) VALUES (?,?,?)", (now or time.time(), screen[:60], text))
        return True

    def lessons_for(self, screen, n=8):
        rows = self.q("SELECT id,text FROM lessons WHERE screen=? OR screen='' ORDER BY (screen=?) DESC, hits DESC, id DESC LIMIT ?",
                      (screen, screen, n))
        for r in rows:
            self.x("UPDATE lessons SET hits=hits+1 WHERE id=?", (r["id"],))
        return [r["text"] for r in rows]

    # --- minuteries
    def set_timer(self, name, seconds, now=None):
        now = now or time.time()
        self.x("INSERT INTO timers(name,ready_at,updated) VALUES (?,?,?) ON CONFLICT(name) DO UPDATE SET ready_at=?,updated=?",
               (name[:60], now + max(0, int(seconds)), now, now + max(0, int(seconds)), now))

    def next_timer(self, now=None):
        now = now or time.time()
        r = self.q("SELECT MIN(ready_at) AS t FROM timers WHERE ready_at>?", (now,))
        return r[0]["t"] if r and r[0]["t"] else None

    # --- objectifs
    def due_goal(self, now=None):
        now = now or time.time()
        rows = self.q("SELECT * FROM goals WHERE enabled=1 AND last_done+cooldown_s*(1+fails)<=? ORDER BY priority DESC LIMIT 1", (now,))
        return dict(rows[0]) if rows else None

    def finish_goal(self, name, ok, now=None):
        if ok:
            self.x("UPDATE goals SET last_done=?, fails=0 WHERE name=?", (now or time.time(), name))
        else:
            self.x("UPDATE goals SET last_done=?, fails=MIN(fails+1,4) WHERE name=?", (now or time.time(), name))

    def next_goal_time(self):
        r = self.q("SELECT MIN(last_done+cooldown_s*(1+fails)) AS t FROM goals WHERE enabled=1")
        return r[0]["t"] if r and r[0]["t"] else None
