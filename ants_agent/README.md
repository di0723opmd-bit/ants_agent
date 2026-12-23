# ants_agent : agent autonome pour The Ants (Android)

Il regarde l'écran (capture ADB), un modèle qui voit les images propose UNE action, un garde-fou dur la vérifie, ADB l'exécute, puis il
constate si l'écran a changé et apprend (SQLite : écrans, chemins, leçons, minuteries, journal). Le code choisit l'objectif du moment
(récompenses, liste à faire, files, alliance, chasse, récolte, exploration) ; le modèle décide du « comment ».

## Il ne tourne PAS sur Render
Il lui faut un téléphone/émulateur relié en ADB. Deux montages :
- **PC + téléphone** (USB ou « Débogage sans fil ») : `adb devices` doit lister le téléphone.
- **Tout sur le téléphone avec Termux** : `pkg install python android-tools`, activer « Débogage sans fil », `adb pair` puis `adb connect`
  vers lui-même. Le jeu et l'agent tournent sur le même téléphone.

## Installation
```
pip install requests pillow
export GAMEBOT_GEMINI_API_KEY=...      # clés DÉDIÉES à ce projet (jamais celles de tes agents Moltbook) ; au moins une
export GAMEBOT_GROQ_API_KEY=...  GAMEBOT_OPENROUTER_API_KEY=...  GAMEBOT_COHERE_API_KEY=...   # facultatives : relais si le premier est en quota
python -m ants_agent doctor            # liste les paquets ; ouvre le jeu et relance pour lire le paquet au premier plan
export ANTS_PACKAGE=<paquet affiché par doctor>
python -m ants_agent dry --steps 10    # il décide et journalise, il ne touche à rien : REGARDE ce qu'il aurait fait
python -m ants_agent run               # pour de vrai
python -m ants_agent status            # ce qu'il a appris
```
Arrêt immédiat : créer un fichier nommé `STOP` dans le dossier de lancement.

## Réglages (variables d'environnement)
`ALLOW_SPEND=items` (autorise les accélérateurs ; défaut : non) · `MAX_CALLS_DAY=400` · `SESSION_MIN=25` · `REST_MIN_LOW/HIGH=20/60` ·
`GOAL_MAX_STEPS=25` · `GAMEBOT_ORDER=gemini,groq,openrouter,cohere` · `GAMEBOT_<FOURNISSEUR>_MODEL` · `PAUSE_EVERY_STEPS=15` + `PAUSE_S=180` (pause de 3 min toutes les 15 actions) · `ANTS_DB=ants.db` · `DRY_RUN=1`.
Les diamants et l'argent réel sont refusés par le code, il n'y a aucun réglage pour les autoriser.

## Ce que je n'ai pas pu vérifier
Je n'ai pas de téléphone ni d'émulateur ici : la boucle est testée avec un faux appareil et un faux modèle (tests/), pas sur le vrai jeu.
La précision des clics du modèle sur ton écran, le nom du paquet et la réaction du jeu sont à constater chez toi, d'où le mode `dry`.
Le jeu interdit sans doute les bots : le compte peut être sanctionné.

## Fournisseurs
L'agent essaie les fournisseurs dans l'ordre ; en cas de quota (429) il passe au suivant et met le fautif de côté 10 min (1 h après un refus).
Modèles par défaut : Gemini `gemini-3.5-flash`, Groq `meta-llama/llama-4-scout-17b-16e-instruct`, OpenRouter `google/gemma-4-31b-it:free`,
Cohere `command-a-vision-07-2025`. Il faut des modèles qui LISENT LES IMAGES : je n'ai pas pu vérifier que ces trois derniers acceptent les
images chez toi, change-les avec `GAMEBOT_<FOURNISSEUR>_MODEL` si l'un répond « 400 ». Gemini est en général le plus précis pour viser un bouton.

## GitHub
Tu peux déposer le dossier dans un dépôt PRIVÉ (le `.gitignore` exclut la base, les captures et les clés). Les clés ne vont JAMAIS dans le dépôt.
GitHub ne fait que stocker le code : l'agent tourne sur ton PC ou ton téléphone.
