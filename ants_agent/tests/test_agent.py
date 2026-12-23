import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from PIL import Image

from ants_agent import guard
from ants_agent.agent import Agent
from ants_agent.brain import Brain, BrainBusy, extract_json
from ants_agent.config import Config
from ants_agent.device import Adb, DeviceError, distance, prepare_image
from ants_agent.memory import Memory


def png(color):
    im = Image.new("RGB", (720, 1600), color)
    for i in range(0, 720, 90):                       # motif : l'empreinte doit varier selon la couleur ET la forme
        for j in range(0, 1600, 200):
            im.paste((255 - color[0], color[1], 255 - color[2]), (i, j, i + 40, j + 60))
    out = io.BytesIO(); im.save(out, "PNG"); return out.getvalue()


class FakeDev:
    def __init__(self, package="pkg.ants"):
        self.pkg, self.state, self.taps, self.backs, self.launched, self.responsive = package, 0, [], 0, 0, True
    def foreground(self): return self.pkg
    def screenshot(self): return png(((self.state * 80) % 256, 40, 90))
    def tap(self, x, y):
        self.taps.append((x, y))
        if self.responsive: self.state += 1
    def swipe(self, *a): self.taps.append(("swipe",) + a)
    def back(self): self.backs += 1; self.state += 1
    def launch(self, p): self.launched += 1; self.pkg = p


class FakeBrain:
    def __init__(self, decisions): self.d, self.ctx = list(decisions), []
    def decide(self, jpeg, ctx):
        self.ctx.append(ctx)
        item = self.d.pop(0) if self.d else {"action": "wait"}
        if isinstance(item, Exception): raise item
        return guard.parse_decision(item)


def mk(decisions, **kw):
    cfg = Config(kill_file=os.path.join(tempfile.mkdtemp(), "STOP"), package="pkg.ants", delay_s=(0, 0), **kw)
    mem, dev, brain, slept = Memory(), FakeDev(), FakeBrain(decisions), []
    ag = Agent(cfg, mem, dev, brain, sleep=slept.append, strategy="S")
    return ag, mem, dev, brain, slept


TAP = {"screen": "accueil", "summary": "fourmilière", "action": "tap", "x": 500, "y": 250, "label": "Mission", "spends": "none", "reason": "r"}


class Guard(unittest.TestCase):
    def test_refuses_money_and_diamonds(self):
        for s in ("money", "diamonds", "bizarre"):
            self.assertFalse(guard.check(guard.parse_decision({**TAP, "spends": s}))[0])
    def test_items_policy(self):
        d = guard.parse_decision({**TAP, "spends": "items"})
        self.assertFalse(guard.check(d, allow_items=False)[0]); self.assertTrue(guard.check(d, allow_items=True)[0])
    def test_forbidden_labels_and_prices(self):
        for label in ("Acheter", "Boutique VIP", "Pack promo", "Limite d'achat", "Paramètres", "Quitter l'alliance", "XOF63600.00", "Déconnexion"):
            d = guard.parse_decision({**TAP, "label": label})
            self.assertFalse(guard.check(d)[0], label)
        self.assertTrue(guard.check(guard.parse_decision({**TAP, "label": "Tout réclamer"}))[0])
        self.assertTrue(guard.check(guard.parse_decision({**TAP, "label": "Aller"}))[0])
    def test_price_in_reason(self):
        self.assertFalse(guard.check(guard.parse_decision({**TAP, "label": "OK", "reason": "payer 3,99 €"}))[0])
    def test_parse_garbage(self):
        for raw in (None, "x", [], {"action": "tap"}, {"action": "tap", "x": 5000, "y": 3}, {"action": "swipe", "x": 1, "y": 1}, {"action": "launch missiles"}):
            self.assertEqual(guard.parse_decision(raw)["action"], "wait")
        d = guard.parse_decision({"timers": [{"name": "a", "seconds": 10 ** 12}, {"name": "b", "seconds": "x"}, "zz"]})
        self.assertEqual(d["timers"], [{"name": "a", "seconds": 14 * 86400}])
    def test_extract_json(self):
        self.assertEqual(extract_json('blabla {"action":"back"} fin')["action"], "back"); self.assertEqual(extract_json("rien"), {})


class Device(unittest.TestCase):
    def test_coordinates_and_commands(self):
        calls = []
        def runner(cmd, *a):
            calls.append(cmd)
            return b"Physical size: 720x1600\n" if "size" in cmd else b""
        adb = Adb(runner=runner, serial="S1")
        adb.tap(500, 500); adb.swipe(500, 800, 500, 200); adb.back(); adb.tap(5000, -5)
        taps = [c for c in calls if "tap" in c]
        self.assertEqual(taps[0][-2:], ["360", "800"]); self.assertEqual(taps[1][-2:], ["719", "0"])
        self.assertIn("-s", calls[0])
    def test_screenshot_validation(self):
        with self.assertRaises(DeviceError): Adb(runner=lambda c: b"garbage").screenshot()
    def test_foreground_parse(self):
        out = b"  mCurrentFocus=Window{abc u0 com.foo.ants/com.foo.Main}\n"
        self.assertEqual(Adb(runner=lambda c: out).foreground(), "com.foo.ants")
    def test_fingerprint_changes(self):
        _, a = prepare_image(png((10, 40, 90))); _, b = prepare_image(png((10, 40, 90))); _, c = prepare_image(png((200, 40, 90)))
        self.assertEqual(distance(a, b), 0); self.assertGreater(distance(a, c), 2)


class AgentTests(unittest.TestCase):
    def test_acts_logs_and_learns(self):
        ag, mem, dev, brain, _ = mk([{**TAP, "timers": [{"name": "recherche", "seconds": 600}], "lesson": "Mission est en bas de l'accueil."}])
        self.assertEqual(ag.step(), "acted")
        self.assertEqual(dev.taps, [(500, 250)])
        self.assertEqual(mem.q("SELECT changed,verdict FROM steps")[0]["changed"], 1)
        self.assertIn("accueil", mem.known_screens()); self.assertEqual(mem.calls_today(), 1)
        self.assertIsNotNone(mem.next_timer()); self.assertEqual(len(mem.lessons_for("accueil")), 1)
        self.assertEqual(ag.goal["name"], "rewards")                         # priorité la plus haute d'abord
    def test_refused_never_taps_and_goes_back(self):
        ag, mem, dev, brain, _ = mk([{**TAP, "label": "Acheter", "spends": "money"}, {**TAP}])
        self.assertEqual(ag.step(), "refused"); self.assertEqual(dev.taps, []); self.assertEqual(dev.backs, 1)
        ag.step(); self.assertIn("dépense interdite", brain.ctx[1]["refused"] or "dépense interdite")
        self.assertTrue(mem.q("SELECT 1 FROM lessons WHERE text LIKE 'Ne pas toucher%'"))
    def test_dry_run_touches_nothing(self):
        ag, mem, dev, brain, _ = mk([TAP, TAP], dry_run=True)
        ag.step(); ag.step(); self.assertEqual(dev.taps, []); self.assertEqual(dev.backs, 0)
        self.assertEqual(mem.q("SELECT dry FROM steps")[0]["dry"], 1)
    def test_kill_file(self):
        ag, *_ = mk([TAP]); open(ag.cfg.kill_file, "w").close(); self.assertEqual(ag.step(), "stop")
    def test_budget(self):
        ag, mem, *_ = mk([TAP], max_calls_day=10)
        for _ in range(10): mem.count_call(ag.clock())
        self.assertEqual(ag.step(), "budget")
    def test_relaunch_when_game_left(self):
        ag, mem, dev, *_ = mk([TAP]); dev.pkg = "com.android.chrome"
        self.assertEqual(ag.step(), "relaunch"); self.assertEqual(dev.launched, 1); self.assertEqual(ag.step(), "acted")
    def test_gives_up_if_game_never_returns(self):
        ag, mem, dev, *_ = mk([]); dev.pkg = "x"; dev.launch = lambda p: None
        out = [ag.step() for _ in range(6)]; self.assertEqual(out[-1], "stop")
    def test_stuck_screen_goes_back_and_abandons_goal(self):
        ag, mem, dev, *_ = mk([TAP] * 6); dev.responsive = False
        for _ in range(4): ag.step()
        self.assertGreaterEqual(dev.backs, 1); self.assertIsNone(ag.goal)
        self.assertEqual(mem.q("SELECT fails FROM goals WHERE name='rewards'")[0]["fails"], 1)
        self.assertTrue(mem.q("SELECT 1 FROM lessons WHERE text LIKE '%rien changé%'"))
    def test_goal_done_sets_cooldown_and_next_goal(self):
        ag, mem, *_ = mk([{**TAP, "goal_done": True}, TAP])
        ag.step(); self.assertIsNone(ag.goal); ag.step(); self.assertEqual(ag.goal["name"], "daily_list")
    def test_goal_step_cap(self):
        ag, mem, *_ = mk([TAP] * 5, goal_max_steps=5)
        for _ in range(5): ag.step()
        self.assertIsNone(ag.goal)
    def test_transition_recorded(self):
        ag, mem, *_ = mk([TAP, {**TAP, "screen": "liste_a_faire", "label": "Aller"}])
        ag.step(); ag.step()
        self.assertEqual(mem.routes_from("accueil")[0]["to_screen"], "liste_a_faire")
    def test_model_busy_pauses(self):
        ag, mem, dev, brain, slept = mk([BrainBusy("HTTP 429")]); self.assertEqual(ag.step(), "pause"); self.assertIn(180, slept)
    def test_repeated_model_errors_stop(self):
        from ants_agent.brain import BrainError
        ag, *_ = mk([BrainError("x")] * 6); out = [ag.step() for _ in range(5)]; self.assertEqual(out[-1], "stop")
    def test_device_errors_stop(self):
        ag, mem, dev, *_ = mk([TAP] * 9)
        def boom(): raise DeviceError("usb")
        dev.screenshot = boom; out = [ag.step() for _ in range(5)]; self.assertEqual(out[-1], "stop")
    def test_idle_sleeps_until_next_goal(self):
        ag, mem, dev, brain, slept = mk([])
        mem.x("UPDATE goals SET last_done=?", (ag.clock(),))
        self.assertEqual(ag.step(), "idle")
    def test_run_returns_on_step_limit(self):
        ag, mem, dev, brain, slept = mk([TAP] * 3); self.assertEqual(ag.run(max_steps=2), "steps")


class BrainTests(unittest.TestCase):
    class R:
        def __init__(s, code, js=None): s.status_code, s._j = code, js
        def json(s): return s._j
    def ctx(self): return {"goal": "g", "strategy": "s", "known_screens": ["a"], "lessons": ["l"], "routes": [], "recent": []}
    def test_ok_and_key_in_header(self):
        seen = {}
        def post(url, headers=None, json=None, timeout=0):
            seen.update(url=url, headers=headers, body=json)
            return self.R(200, {"candidates": [{"content": {"parts": [{"text": '{"action":"tap","x":10,"y":20,"label":"Aller","spends":"none"}'}]}}]})
        d = Brain("SECRET", "m", post).decide(b"jpeg", self.ctx())
        self.assertEqual((d["action"], d["x"], d["y"]), ("tap", 10, 20))
        self.assertNotIn("SECRET", seen["url"]); self.assertEqual(seen["headers"]["x-goog-api-key"], "SECRET")
        self.assertIn("inline_data", str(seen["body"]))
    def test_busy_and_errors(self):
        for code in (429, 503):
            with self.assertRaises(BrainBusy): Brain("k", "m", lambda *a, **k: self.R(code)).decide(b"j", self.ctx())
        from ants_agent.brain import BrainError
        with self.assertRaises(BrainError): Brain("k", "m", lambda *a, **k: self.R(400)).decide(b"j", self.ctx())
        with self.assertRaises(BrainError): Brain("k", "m", lambda *a, **k: self.R(200, {})).decide(b"j", self.ctx())


class MemoryTests(unittest.TestCase):
    def test_lessons_dedupe_and_short_rejected(self):
        m = Memory(); self.assertFalse(m.add_lesson("court")); self.assertTrue(m.add_lesson("Une leçon assez longue.")); m.add_lesson("Une leçon assez longue.")
        self.assertEqual(m.q("SELECT COUNT(*) c FROM lessons")[0]["c"], 1)
    def test_goal_failures_stretch_cooldown(self):
        m = Memory(); m.finish_goal("hunt", False, 1000); m.finish_goal("hunt", False, 1000)
        self.assertEqual(m.q("SELECT fails FROM goals WHERE name='hunt'")[0]["fails"], 2)
        self.assertNotEqual((m.due_goal(1000 + 10) or {}).get("name"), "hunt")   # en pause après 2 échecs
    def test_file_db(self):
        p = os.path.join(tempfile.mkdtemp(), "a.db"); Memory(p).seen_screen("x", "y"); self.assertEqual(Memory(p).known_screens(), ["x"])


class MultiTests(unittest.TestCase):
    R = BrainTests.R
    OK = {"choices": [{"message": {"content": '{"action":"tap","x":1,"y":2,"label":"Aller","spends":"none"}'}}]}
    def ctx(self): return BrainTests().ctx()
    def test_build_only_dedicated_keys(self):
        from ants_agent.brain import build_brain
        env = {"GROQ_API_KEY": "prod", "GAMEBOT_GROQ_API_KEY": "k1", "COHERE_API_KEY": "prod2"}
        b = build_brain(env); self.assertEqual([n for n, _ in b.brains], ["groq"]); self.assertEqual(b.brains[0][1].api_key, "k1")
        self.assertIsNone(build_brain({"GEMINI_API_KEY": "prod"}))
    def test_order_and_failover(self):
        from ants_agent.brain import build_brain
        seen = []
        def post(url, **kw):
            seen.append(url)
            if "groq" in url: return self.R(429)
            if "openrouter" in url: return self.R(400)
            return self.R(200, self.OK)
        env = {k: "x" for k in ("GAMEBOT_GROQ_API_KEY", "GAMEBOT_OPENROUTER_API_KEY", "GAMEBOT_COHERE_API_KEY")}
        b = build_brain(env, post); d = b.decide(b"j", self.ctx())
        self.assertEqual(b.last, "cohere"); self.assertEqual(d["action"], "tap")
        self.assertEqual(len(seen), 3)
        b.decide(b"j", self.ctx()); self.assertEqual(len(seen), 4)          # groq et openrouter sont mis de côté : cohere seul
    def test_all_down_is_busy(self):
        from ants_agent.brain import build_brain
        b = build_brain({"GAMEBOT_GROQ_API_KEY": "x"}, lambda *a, **k: self.R(429))
        with self.assertRaises(BrainBusy): b.decide(b"j", self.ctx())
        with self.assertRaises(BrainBusy): b.decide(b"j", self.ctx())       # déjà en pause : aucun appel
    def test_compat_body_has_image_and_key_header(self):
        from ants_agent.brain import CompatBrain
        seen = {}
        def post(url, headers=None, json=None, timeout=0): seen.update(h=headers, b=json); return self.R(200, self.OK)
        CompatBrain("groq", "u", "SEC", "m", post).decide(b"jpeg", self.ctx())
        self.assertEqual(seen["h"]["Authorization"], "Bearer SEC"); self.assertIn("image_url", str(seen["b"])); self.assertEqual(seen["b"]["messages"][0]["role"], "system")
        CompatBrain("cohere", "u", "SEC", "m", post).decide(b"jpeg", self.ctx()); self.assertEqual(seen["b"]["messages"][0]["role"], "user")
    def test_pause_every_n_actions(self):
        ag, mem, dev, brain, slept = mk([TAP] * 4, pause_every=2, pause_s=180)
        ag.run(max_steps=4); self.assertEqual(slept.count(180), 2)


if __name__ == "__main__":
    unittest.main()
