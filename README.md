# Voxel Foundry

**Un jeu de construction voxel multijoueur dans le navigateur.**

Construis, explore, combats et collabore dans un monde procedural infini — le tout directement depuis ton navigateur. Aucune installation client requise, juste un serveur Python et c'est parti.

![Concept de l'interface de jeu](docs/design/gameplay-hud-concept.png)

---

## Fonctionnalites

### Monde procedural
- Terrain genere par bruit OpenSimplex avec **5 biomes** : plaines, forets, collines, montagnes et desert
- Iles flottantes dans le ciel
- Systeme de grottes avec tunnels spaghetti et cavernes massives
- Arbres varies : buissons, arbres standards, coniferes, chenes geants
- Monde persistant dans SQLite avec sauvegarde periodique et snapshots
- 14 blocs constructibles, dont pierre runique, cristal arcanique, obsidienne et brique lumineuse
- Monuments propres aux biomes : cercle des Veilleurs, sanctuaire verdoyant, cairn des vents, balise d'orage et porte solaire
- Micro-sites d'exploration propres aux biomes : bornes a lucioles, troncs fongiques, cairns murmures, cristaux de givre et ruines solaires
- Corridors architecturaux intermediaires : chemins aux lanternes, arches vivantes, routes du vent, vigies de givre et colonnades solaires
- Citadelles-vistas multi-chunks avec murailles, portes, quatre tours, donjon central, approches suspendues et palette propre au biome
- Profils visuels Économie, Équilibrée, Adaptative et Épique : résolution dynamique, bloom, ombres et distance de vue ajustés sans changer la direction artistique
- Streaming progressif avec décodage ordonné, reconstruction des meshes budgétée par image et caches bornés pour les longues explorations
- LOD sémantique : le terrain reste intact tandis que végétation, accessoires, magie, ombres et créatures distantes s'allègent progressivement
- Vegetation procedurale et palette atmospherique adaptees a chaque biome
- Atlas hybride haute definition : surfaces naturelles procedurales et six materiaux fantasy peints en 64 px avec fallback automatique
- Huit sprites de vegetation fantasy en 128 px avec transparence, vent dynamique et fallback procedural
- Pollen, spores, lucioles, givre et braises de sable propres a chaque biome
- Vegetation reactive au passage du joueur, aux bourrasques et aux impulsions arcaniques
- Accessoires 3D de premier plan : fleurs arcaniques, champignons lumineux, bruyere, cristaux de givre et braises du desert
- Meteo fantasy synchronisee : brume, pluie argentee, pollen, spores, neige cristalline et poussiere arcanique
- Paysage sonore procedural adapte au biome, a la meteo, a la nuit et a l'immersion sous l'eau, avec appels lointains et pas propres aux materiaux
- Voix animales procedurales et spatialisees : cris sociaux, curiosite, pature, grondements, hurlements, enchantements et benedictions, limites de 2 a 4 voix selon le profil de performance
- Lune, aurores arcaniques, halos lumineux, lucioles magiques et bannieres de decouverte

### Multijoueur temps reel
- Jusqu'a **5 joueurs** simultanes via WebSocket
- Synchronisation positions, blocs et chat en temps reel
- Chargement de chunks en streaming autour de chaque joueur

### Bot IA compagnon
- Un bot autonome pilote par **LLM** (modele de langage)
- Supporte **Ollama** et **OpenAI**, avec basculement automatique configure par `AI_PROVIDER_ORDER`
- Repond aux messages des joueurs, explore, commente le paysage
- Construit des structures sur demande : tours, sanctuaires, maisons, ponts, fontaines, forteresses et arbres monumentaux
- Bibliotheque hors ligne de **35 architectures fantasy** : 7 silhouettes, chacune remaniee avec les materiaux et la signature visuelle des 5 biomes
- Systeme de memoire : se souvient des conversations et des joueurs
- Personnalite configurable via `.env`
- File mondiale equitable : `/build`, selection selon le biome vise, projection holographique avec grille et balayage, revision, confirmation et `/undo`
- Materialisation visible bloc par bloc : la silhouette fantome s'efface avec la progression reelle et chaque lot produit des impacts arcaniques

### Combat FPS
- Tire des projectiles avec systeme de charge (maintenir clic gauche)
- Outil de forge visible en vue subjective, anime pendant la marche, la construction, l'inspection et le tir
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
- 10 variantes visuelles liees aux biomes : cinq especes passives et cinq predateurs
- IA visible et rythmee par le monde : repos nocturne, pature, curiosite, sociabilite, marche, saut, fuite, chasse, attaque et repas
- Predateurs en meute : patrouille, cohesion de groupe, observation a distance et hurlements nocturnes
- Yeux et cristaux emissifs, silhouettes, oreilles, course et posture propres aux especes
- Interaction `E` : lien arcanique temporaire et suivi du joueur, ou refus d'un predateur en chasse
- Gardiens monumentaux flottants, avec silhouette, couleurs et benediction propres a leur biome
- Progression d'exploration : chaque nouveau site examine restaure un fragment de vestige dans le HUD
- Cinq secrets de biome conditionnels : les vestiges donnent des indices puis s'eveillent selon l'aube, la brume, le crepuscule, la nuit arcanique ou le haut soleil
- Chaque secret eveille restaure le joueur et augmente sa vitalite maximale, avec une progression individuelle compatible avec les expeditions a quatre
- L'eveil d'un secret traverse l'ecosysteme : les gardiens benissent, la faune se rassemble et les predateurs observent le groupe a distance
- Impulsion arcanique `R` : revele les vestiges proches, eveille les gardiens, attire la faune passive et repousse les predateurs
- Perception locale indexee spatialement et cadence reseau adaptative : poursuites fluides, faune calme environ quatre fois moins bavarde
- Noyade dans l'eau et despawn a distance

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

### Inviter des amis en HTTPS

1. Installe `cloudflared` et copie `.env.example` vers `.env`.
2. Remplace `FRIEND_ACCESS_CODE` par un code prive.
3. Double-clique sur `run-public.bat` puis partage l'adresse HTTPS affichee et le code separement.

Le tunnel n'ouvre aucun port sur la box. L'alpha est limitee a cinq joueurs et cible Chrome/Edge sur ordinateur.

---

## Configuration

Copie `.env.example` en `.env` et modifie selon tes besoins :

| Variable | Defaut | Description |
|----------|--------|-------------|
| `AI_PROVIDER` | `ollama` | Provider IA : `ollama` ou `openai` |
| `AI_PROVIDER_ORDER` | `ollama,openai` | Ordre de basculement des providers IA |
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
| `MAX_RABBITS` | `10` | Population passive de base ; jusqu'a 16 a quatre joueurs, plafond strict |
| `MAX_WOLVES` | `2` | Nombre maximal de predateurs simultanes (`0` les desactive) |
| `WOLF_SPAWN_RABBIT_THRESHOLD` | `5` | Population passive requise avant l'apparition d'un predateur |
| `FRIEND_ACCESS_CODE` | *(vide)* | Code exige avant l'entree dans le monde |
| `DATA_DIR` | `./data` | Base du monde et snapshots locaux |
| `WORLD_SEED` | `42` | Graine déterministe utilisée pour générer les biomes et monuments |
| `SPAWN_X`, `SPAWN_Z` | `8`, `8` | Point d’arrivée des joueurs dans le monde |
| `BACKUP_INTERVAL` | `1800` | Frequence des snapshots en secondes |
| `BOT_UNDO_TTL` | `600` | Fenetre d'annulation des constructions IA |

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

Commandes du chat : `/build une tour runique`, `/undo`, `help` et `go:X:Y:Z`.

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

Le bot repond en JSON structure avec des actions (parler, se deplacer, construire...) et passe au provider suivant si le premier est indisponible.

### Administration du monde

Le serveur doit etre arrete pour une remise a zero :

```bash
py -m server.admin status
py -m server.admin snapshot --label avant-soiree
py -m server.admin reset --seed 4242
```

La commande `reset` cree d'abord un snapshot recuperable.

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
│       ├── texture_atlas.js  # Atlas hybride procedural + materiaux fantasy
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
- Ajouter des creatures volantes et des gardiens de monuments
- Ajouter des villages et des donjons multi-chunks
- Systeme d'inventaire et de craft
- Ajouter un pipeline de post-traitement optionnel pour les machines puissantes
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
