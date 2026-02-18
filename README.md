# Voxel Foundry

**Un jeu de construction voxel multijoueur dans le navigateur.**

Construis, explore, combats et collabore dans un monde procedural infini — le tout directement depuis ton navigateur. Aucune installation client requise, juste un serveur Python et c'est parti.

<!-- Ajoute ici des screenshots ou un GIF du jeu -->
<!-- ![Screenshot](docs/screenshot.png) -->

---

## Fonctionnalites

### Monde procedural
- Terrain genere par bruit OpenSimplex avec **5 biomes** : plaines, forets, collines, montagnes et desert
- Iles flottantes dans le ciel
- Systeme de grottes avec tunnels spaghetti et cavernes massives
- Arbres varies : buissons, arbres standards, coniferes, chenes geants
- Blocs : herbe, terre, pierre, bois, sable, eau, feuilles, pave

### Multijoueur temps reel
- Jusqu'a **5 joueurs** simultanes via WebSocket
- Synchronisation positions, blocs et chat en temps reel
- Chargement de chunks en streaming autour de chaque joueur

### Bot IA compagnon
- Un bot autonome pilote par **LLM** (modele de langage)
- Supporte **Ollama** (LLM local) ou **OpenAI / ChatGPT** (cloud)
- Repond aux messages des joueurs, explore, commente le paysage
- Construit des structures sur demande : maison, tour, mur, pont, arbre, fontaine, pilier
- Systeme de memoire : se souvient des conversations et des joueurs
- Personnalite configurable via `.env`

### Combat FPS
- Tire des projectiles avec systeme de charge (maintenir clic gauche)
- Degats de zone avec splash proportionnel a la charge
- Barre de vie, respawn, compteur de kills
- Taches de sang sur les blocs

### Physique de l'eau
- Simulation fluide style Minecraft : l'eau se propage horizontalement et vers le bas
- 7 niveaux de hauteur d'eau
- Shader anime avec vagues

### Portails
- Place 2 portails (bleu et orange) sur les murs et sols
- Teleportation instantanee avec transformation de vitesse et orientation
- Fonctionne pour les joueurs, projectiles et creatures

### Creatures
- Lapins avec IA : idle, marche, saut, fuite devant les joueurs
- 4 variantes de couleur
- Noyade dans l'eau, despawn a distance

### Cycle jour/nuit
- Ciel dynamique avec transitions de couleurs
- Duree configurable (4 minutes par defaut)

---

## Demarrage rapide

### Prerequis

- **Python 3.7+**
- Un navigateur moderne (Chrome, Firefox, Edge)
- *(Optionnel)* [Ollama](https://ollama.ai) pour le bot IA en local
- *(Optionnel)* Une cle API OpenAI pour utiliser ChatGPT

### Installation

```bash
# 1. Clone le repo
git clone https://github.com/ton-user/voxel-foundry.git
cd voxel-foundry

# 2. Copie la config
cp .env.example .env

# 3. Lance le serveur
py -m pip install -r requirements.txt
py -m server.main
```

Ou sur Windows, double-clique sur `run.bat`.

Puis ouvre **http://localhost:5000** dans ton navigateur et joue !

---

## Configuration

Copie `.env.example` en `.env` et modifie selon tes besoins :

| Variable | Defaut | Description |
|----------|--------|-------------|
| `AI_PROVIDER` | `ollama` | Provider IA : `ollama` ou `openai` |
| `OLLAMA_URL` | `http://localhost:11434` | URL du serveur Ollama |
| `OLLAMA_MODEL` | `qwen2.5:7b` | Modele Ollama a utiliser |
| `OPENAI_API_KEY` | *(vide)* | Ta cle API OpenAI |
| `OPENAI_MODEL` | `gpt-4o-mini` | Modele OpenAI a utiliser |
| `BOT_ENABLED` | `true` | Active/desactive le bot compagnon |
| `BOT_NAME` | `[BOT] Compagnon` | Nom affiche du bot |
| `BOT_PERSONALITY` | *(voir .env.example)* | Prompt systeme du bot |
| `BOT_THINK_INTERVAL` | `300` | Secondes entre les messages autonomes |
| `DAY_NIGHT_CYCLE` | `true` | Active le cycle jour/nuit |
| `DAY_DURATION` | `600` | Duree d'un jour complet (secondes) |
| `TEXTURES_ENABLED` | `true` | Active les textures |
| `MAX_RABBITS` | `10` | Nombre max de creatures |

---

## Controles

| Touche | Action |
|--------|--------|
| `ZQSD` / `WASD` | Se deplacer |
| `Espace` | Sauter (double saut possible) |
| `Shift` | Sprinter |
| `Alt` | Mode vol |
| `Tab` | Changer de mode (construction / portail) |
| `T` | Ouvrir le chat |
| `1-8` | Selectionner un type de bloc |
| `Clic gauche` | Casser un bloc / Tirer (mode portail) |
| `Clic droit` | Placer un bloc / Portail bleu |
| `Molette` | Bloc suivant/precedent |

---

## Bot IA

Le bot compagnon est pilote par un modele de langage. Tu as le choix entre deux providers :

### Ollama (local, gratuit)

1. Installe [Ollama](https://ollama.ai)
2. Le serveur le demarre automatiquement et telecharge le modele si besoin
3. C'est tout — ca marche out of the box

### OpenAI / ChatGPT (cloud)

1. Mets ta cle API dans `.env` :
   ```
   AI_PROVIDER=openai
   OPENAI_API_KEY=sk-...
   OPENAI_MODEL=gpt-4o-mini
   ```
2. Relance le serveur

Le bot repond en JSON structure avec des actions (parler, se deplacer, construire...) — le meme format quel que soit le provider.

---

## Architecture

```
voxel-foundry/
├── server/                    # Backend Python (aiohttp)
│   ├── main.py               # Point d'entree, boucles async
│   ├── config.py             # Configuration (.env)
│   ├── network.py            # WebSocket, routes, broadcast
│   ├── world.py              # Gestion des chunks
│   ├── chunk.py              # Structure de donnees chunk
│   ├── terrain.py            # Generation procedurale (biomes, grottes, arbres)
│   ├── noise.py              # Bruit OpenSimplex
│   ├── player.py             # Entite joueur
│   ├── water.py              # Simulation fluide
│   ├── creature.py           # IA et physique des creatures
│   ├── projectile.py         # Systeme de tir
│   ├── portal.py             # Systeme de portails
│   ├── bot.py                # Controleur du bot compagnon
│   ├── bot_brain.py          # Integration LLM (Ollama / OpenAI)
│   ├── bot_memory.py         # Memoire du bot
│   ├── bot_actions.py        # Types d'actions
│   ├── bot_building.py       # Templates de structures
│   └── bot_movement.py       # Deplacement et pathfinding
├── client/                    # Frontend JavaScript (Three.js)
│   ├── index.html            # Page d'entree
│   ├── css/style.css         # Styles
│   └── js/
│       ├── main.js           # Boucle de jeu, initialisation
│       ├── player_controller.js  # Controleur premiere personne
│       ├── world.js          # Etat du monde cote client
│       ├── chunk_mesh.js     # Generation de mesh
│       ├── block_interaction.js  # Casser/placer des blocs
│       ├── shooting.js       # Rendu des projectiles
│       ├── players.js        # Rendu des autres joueurs
│       ├── creatures.js      # Rendu des creatures
│       ├── portal.js         # Rendu des portails
│       ├── particles.js      # Systeme de particules
│       ├── audio.js          # Effets sonores
│       ├── chat.js           # Interface de chat
│       ├── sky.js            # Ciel et cycle jour/nuit
│       ├── network.js        # Client WebSocket
│       ├── texture_atlas.js  # Atlas de textures procedural
│       ├── constants.js      # Constantes du jeu
│       └── utils.js          # Utilitaires
├── textures/                  # Documentation textures
├── .env.example               # Template de configuration
├── requirements.txt           # Dependances Python
└── run.bat                    # Lanceur Windows
```

---

## Stack technique

| Composant | Technologie |
|-----------|------------|
| Backend | Python 3 + aiohttp (async) |
| Frontend | JavaScript vanilla + Three.js (WebGL) |
| Reseau | WebSocket temps reel |
| IA | Ollama (local) ou OpenAI API (cloud) |
| Rendu | Three.js avec tone mapping, ombres, fog |
| Audio | Web Audio API |

Aucune dependance npm, aucun bundler — Three.js est charge depuis un CDN. Le frontend est du JavaScript pur.

---

## Contribuer

Le projet est ouvert aux contributions ! Voici quelques idees :

- Nouveaux types de blocs et biomes
- Ameliorer l'IA des creatures (nouveaux animaux, comportements)
- Ajouter des structures generees (villages, donjons)
- Systeme d'inventaire et de craft
- Ameliorer le rendu (ombres, eclairage)
- Support d'autres providers IA
- Optimisations performances (LOD, frustum culling)

### Comment contribuer

1. Fork le repo
2. Cree une branche (`git checkout -b ma-feature`)
3. Commit tes changements (`git commit -m "Ajout de ma feature"`)
4. Push (`git push origin ma-feature`)
5. Ouvre une Pull Request

---

## Licence

MIT
