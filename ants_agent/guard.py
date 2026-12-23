"""Garde-fous durs : appliqués par le code, jamais laissés au jugement du modèle."""
import re

FORBIDDEN_LABEL = re.compile(
    r"achet|achat|buy|purchase|paiement|payer|pay\b|recharge|abonn|subscribe|boutique|shop|magasin|pack\b|offre|promo|sale\b|"
    r"deconnex|d[ée]connexion|logout|supprimer|delete|quitter l.alliance|dissoudre|param[èe]tres|settings|"
    r"changer de nom|renommer|migrer|transf[ée]rer|lier le compte|bind|service client|support", re.I)
PRICE = re.compile(r"(\d[\d\s.,]*\s*(xof|usd|eur|cfa|fcfa|[$€£])|[$€£]\s*\d|xof\s*\d)", re.I)
ACTIONS = ("tap", "swipe", "back", "wait", "done")


def parse_decision(raw):
    """Normalise la réponse du modèle ; tout ce qui est douteux devient « wait »."""
    d = raw if isinstance(raw, dict) else {}
    out = {"screen": str(d.get("screen") or "inconnu")[:60], "summary": str(d.get("summary") or "")[:200],
           "action": str(d.get("action") or "wait").lower(), "label": str(d.get("label") or "")[:80],
           "spends": str(d.get("spends") or "none").lower(), "reason": str(d.get("reason") or "")[:200],
           "goal_done": bool(d.get("goal_done")), "lesson": str(d.get("lesson") or "")[:240], "timers": []}
    if out["action"] not in ACTIONS:
        out["action"] = "wait"
    for key in ("x", "y", "x2", "y2"):
        v = d.get(key)
        out[key] = int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1000 else None
    if out["action"] == "tap" and (out["x"] is None or out["y"] is None):
        out["action"] = "wait"
    if out["action"] == "swipe" and None in (out["x"], out["y"], out["x2"], out["y2"]):
        out["action"] = "wait"
    for t in d.get("timers") or []:
        if isinstance(t, dict) and isinstance(t.get("seconds"), (int, float)) and not isinstance(t.get("seconds"), bool) and t.get("name"):
            out["timers"].append({"name": str(t["name"])[:60], "seconds": max(0, min(int(t["seconds"]), 14 * 86400))})
    return out


def check(d, allow_items=True):
    """(autorisé ?, raison). Seuls tap et swipe sont contrôlés : back, wait et done ne dépensent rien."""
    if d["action"] not in ("tap", "swipe"):
        return True, ""
    if d["spends"] in ("diamonds", "money"):
        return False, f"dépense interdite ({d['spends']})"
    if d["spends"] not in ("none", "items"):
        return False, "dépense inconnue : on ne touche pas"
    if d["spends"] == "items" and not allow_items:
        return False, "utilisation d'objets désactivée (ALLOW_SPEND=none)"
    text = f"{d['label']} {d['reason']}"
    if FORBIDDEN_LABEL.search(d["label"]):
        return False, f"bouton interdit : « {d['label']} »"
    if PRICE.search(text):
        return False, "un prix apparaît : on ne touche pas"
    return True, ""
