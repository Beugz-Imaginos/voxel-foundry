"""Bot brain: LLM integration via Ollama or OpenAI API."""

import json
import asyncio
import logging
import aiohttp
from server.config import (
    AI_PROVIDER, OLLAMA_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT,
    OPENAI_API_KEY, OPENAI_MODEL, BOT_PERSONALITY, AI_PROVIDER_ORDER,
    PLACEABLE_BLOCK_IDS,
)
from server.bot_actions import (
    ChatAction, MoveToAction, MoveToPlayerAction,
    PlaceBlockAction, BreakBlockAction, BuildStructureAction, WaitAction,
    ShootAction, CommandCreaturesAction, CreativeBuildAction,
)

logger = logging.getLogger("bot.brain")

# ---- Base rules (appended to personality prompt from .env) ----

_BASE_RULES = """
Blocs: herbe(1), terre(2), pierre(3), bois(4), sable(5), feuilles(7), pave(8), pierre runique(10), cristal arcanique(11), obsidienne(12), bois sombre(13), pierre lunaire(14), brique lumineuse(15)

Reponds UNIQUEMENT en JSON valide:
{
  "thoughts": "reflexion interne (invisible pour les joueurs)",
  "actions": [
    {"type": "chat", "message": "ton message"},
    {"type": "move_to_player", "player_name": "Nom"},
    {"type": "move_to", "x": 10, "y": 25, "z": 10},
    {"type": "build", "structure": "maison", "x": 0, "y": 0, "z": 0},
    {"type": "place_block", "x": 10, "y": 25, "z": 10, "block_type": 3},
    {"type": "break_block", "x": 10, "y": 25, "z": 10},
    {"type": "wait", "duration": 3.0},
    {"type": "shoot", "target_type": "player", "target_name": "NomDuJoueur", "charge": 0.5},
    {"type": "shoot", "target_type": "creature", "target_name": "all", "charge": 0.0},
    {"type": "shoot", "target_type": "creature", "target_name": "id_exact", "charge": 0.0},
    {"type": "command_creatures", "command": "encircle", "target": "Nom", "radius": 15, "params": {"radius": 4}},
    {"type": "command_creatures", "command": "follow", "target": "Nom"},
    {"type": "command_creatures", "command": "move_to", "target": "10,25,10"},
    {"type": "command_creatures", "command": "scatter"}
  ]
}

Structures disponibles (utilise EXACTEMENT ces noms): maison, tour, mur, pont, arbre, fontaine, pilier
Pour une structure de la liste, utilise: {"type": "build", "structure": "nom", "x": 0, "y": 0, "z": 0}
Pour une construction ORIGINALE (pas dans la liste), utilise:
{"type": "creative_build", "description": "description courte de ce que tu veux construire", "x": 0, "y": 0, "z": 0}
Exemples de constructions creatives: un phare, un champignon geant, une arche, un bateau, une statue, un igloo, un cactus geant...
Utilise creative_build quand un joueur demande quelque chose qui n'est PAS dans la liste, ou quand tu veux construire quelque chose d'original.
Utilise les coordonnees (0, 0, 0) pour construire la ou le joueur regarde.

CREATURES:
- Tu peux voir les creatures (lapins et loups) autour de toi. Leur id, position, etat et sante sont dans le contexte.
- Les loups sont dangereux: ils chassent les lapins et attaquent les joueurs proches. Tu peux prevenir les joueurs.
- Commandes creatures: encircle (encercler un joueur), follow (suivre), move_to (aller a), scatter (disperser)
- Les lapins proches obeiront pendant 30 secondes.
- Pour tirer sur une creature, utilise l'id exact du lapin ou du loup.

TIR:
- Tu peux tirer sur des joueurs ou des creatures (lapins)
- Le tir est CONTINU: une fois lance, tu tires en rafale, te rapproches et traques la cible
- Pour tirer sur TOUS les lapins: target_type="creature", target_name="all" — tu chasseras automatiquement chaque lapin un par un
- Pour tirer sur un joueur: target_type="player", target_name = le nom exact du joueur (ex: "Yoann")
- Pour tirer sur TOUS les joueurs: target_type="player", target_name="all" — tu traqueras le joueur le plus proche
- Pour tirer sur un lapin precis: target_name = son id exact
- Pour arreter de tirer: {"type": "shoot", "target_type": "player", "target_name": "stop"}
- charge: 0.0 = tir rapide faible, 1.0 = tir puissant avec explosion
- Quand un joueur te demande de tirer sur lui ou sur les lapins, tu DOIS inclure une action shoot
- Ne tire sur les joueurs que s'ils te le demandent ou si c'est un jeu/defi

REGLES IMPORTANTES:
- JSON valide uniquement, rien d'autre
- N'utilise JAMAIS d'emoji dans tes messages (pas de smiley, symboles, emoticones)
- UN SEUL message chat par reponse (max 150 car), naturel, comme un vrai joueur humain
- Quand un joueur te pose une question ou te parle, fais des VRAIES reponses reflechies
- Fais entre 2 et 8 actions par reponse
- Ne repete JAMAIS les memes phrases, varie enormement ton vocabulaire
- Tu es LIBRE: explore, deplace-toi, observe le monde, construis parfois
- Quand on te demande de construire, fais-le toujours avec enthousiasme
- En mode autonome, ne construis pas tout le temps, prefere explorer et discuter
- Varie tes activites: explorer, discuter, observer, construire, commenter
- Tu peux t'eloigner des joueurs pour explorer puis revenir
"""


_CREATIVE_BUILD_PROMPT = """Tu es un architecte expert en construction voxel (style Minecraft).

COORDONNEES: dx = largeur (X), dz = profondeur (Z), dy = hauteur (Y, 0 = sol, augmente vers le haut)

BLOCS:
1=herbe(vert) 2=terre(marron) 3=pierre(gris) 4=bois(marron clair) 5=sable(jaune) 7=feuilles(vert fonce) 8=pave(gris fonce) 10=pierre runique 11=cristal arcanique 12=obsidienne 13=bois sombre 14=pierre lunaire 15=brique lumineuse

METHODE — Construis COUCHE PAR COUCHE en partant du sol:
1. D'abord, planifie mentalement: dimensions (largeur x profondeur x hauteur), forme generale, materiaux
2. Genere les blocs couche par couche: dy=0 (sol/fondations), puis dy=1, dy=2, etc.
3. Pour chaque couche, pense a la forme vue du dessus (un carre? un cercle? un L?)
4. Utilise la SYMETRIE: si un mur va de dx=0 a dx=6, l'autre mur oppose aussi

TECHNIQUES DE CONSTRUCTION:
- Murs: remplis les bords d'un rectangle, laisse l'interieur vide (creux)
- Porte: laisse un trou de 1x2 dans un mur (1 bloc large, 2 blocs haut)
- Fenetre: laisse un trou de 1x1 dans un mur a dy=2 ou dy=3
- Toit plat: remplis le dessus avec des dalles depassant de 1 bloc
- Toit en pointe: chaque couche est plus petite que la precedente, centree
- Pilier/colonne: un seul bloc (ou 2x2) empile sur plusieurs niveaux
- Cercle approximatif (rayon 3): utilise un patron comme 5 blocs de large, coins arrondis
- Escalier: un bloc de plus en hauteur a chaque pas horizontal

EXEMPLE — Une petite tour de guet (5x5, hauteur 8):
dy=0: sol 5x5 en pave(8)
dy=1-5: murs en pierre(3) sur les bords, vide au centre, porte a (2,1,0) et (2,2,0)
dy=6: plateforme en bois(4) 7x7 (depasse de 1 bloc)
dy=7: creneaux alternes en pierre(3) sur les bords de la plateforme

CONSTRUCTION A REALISER: {description}

Reponds UNIQUEMENT en JSON valide:
{{"plan": "description courte de ta vision: dimensions, forme, materiaux",
"blocks": [[dx, dy, dz, block_type], ...]}}
"""


class BotBrain:
    def __init__(self, memory):
        self.memory = memory
        self._session = None
        self.provider = AI_PROVIDER
        self._models = {"ollama": OLLAMA_MODEL, "openai": OPENAI_MODEL}
        self.model = self._models.get(self.provider, OLLAMA_MODEL)
        configured = [p for p in AI_PROVIDER_ORDER if p in self._models]
        self.provider_order = list(dict.fromkeys([self.provider, *configured]))
        self.system_prompt = BOT_PERSONALITY + "\n" + _BASE_RULES

    async def start(self):
        self._session = aiohttp.ClientSession()

    async def stop(self):
        if self._session:
            await self._session.close()
            self._session = None

    def set_model(self, model_name):
        """Change the LLM model."""
        if model_name:
            self.model = model_name
            self._models[self.provider] = model_name
            logger.info(f"Bot model set to: {model_name}")

    async def think_reactive(self, player_name, message, bot_x, bot_y, bot_z,
                             nearby_creatures="", nearby_players=""):
        """React to a player message."""
        context = self.memory.get_context_string()

        # Detect build intent and add hint for the LLM
        build_hint = ""
        msg_lower = message.lower()
        build_keywords = ["construis", "construit", "construire", "build", "batir",
                          "batis", "fais", "faire", "cree", "creer"]
        if any(kw in msg_lower for kw in build_keywords):
            build_hint = (
                "\nATTENTION: Le joueur demande de construire. "
                "Tu DOIS inclure une action build ou creative_build dans ta reponse. "
                "Structures predefinies: maison, tour, mur, pont, arbre, fontaine, pilier\n"
                "Pour quelque chose d'original (pas dans la liste), utilise creative_build avec une description.\n"
                "Utilise les coordonnees (0, 0, 0) pour construire la ou le joueur regarde.\n"
            )

        # Detect shoot intent
        shoot_hint = ""
        shoot_keywords = ["tire", "tirer", "shoot", "attaque", "tue", "chasse",
                          "bute", "flingue", "descend", "snipe", "kill"]
        if any(kw in msg_lower for kw in shoot_keywords):
            # Detect if targeting players or creatures
            player_keywords = ["moi", "me", "nous", "joueur", "player", "lui", "elle", "tout le monde"]
            creature_keywords = ["lapin", "rabbit", "creature", "lapins", "creatures", "animal", "animaux"]
            targets_player = any(kw in msg_lower for kw in player_keywords) or player_name.lower() in msg_lower
            targets_creature = any(kw in msg_lower for kw in creature_keywords)
            # Default to both if ambiguous
            if not targets_player and not targets_creature:
                targets_player = True
                targets_creature = True
            hint_lines = [
                "\nATTENTION: Le joueur demande de tirer/attaquer. "
                "Tu DOIS inclure une action shoot dans ta reponse."
            ]
            if targets_creature:
                hint_lines.append(
                    "Pour tous les lapins: {\"type\": \"shoot\", \"target_type\": \"creature\", \"target_name\": \"all\"}"
                )
            if targets_player:
                hint_lines.append(
                    f"Pour tirer sur {player_name}: {{\"type\": \"shoot\", \"target_type\": \"player\", \"target_name\": \"{player_name}\"}}"
                )
                hint_lines.append(
                    "Pour tous les joueurs: {\"type\": \"shoot\", \"target_type\": \"player\", \"target_name\": \"all\"}"
                )
            shoot_hint = "\n".join(hint_lines) + "\n"

        creatures_section = f"\n{nearby_creatures}\n" if nearby_creatures else ""
        players_section = f"\n{nearby_players}\n" if nearby_players else ""
        user_prompt = (
            f"Position actuelle du bot: ({bot_x:.0f}, {bot_y:.0f}, {bot_z:.0f})\n"
            f"{context}\n{players_section}{creatures_section}{build_hint}{shoot_hint}\n"
            f"Le joueur {player_name} te dit: \"{message}\"\n"
            f"Reponds et agis."
        )
        return await self._query_llm(user_prompt)

    async def think_autonomous(self, bot_x, bot_y, bot_z, nearby_blocks,
                               nearby_creatures="", nearby_players=""):
        """Autonomous thinking: decide what to do (called rarely)."""
        context = self.memory.get_context_string()
        creatures_section = f"\n{nearby_creatures}\n" if nearby_creatures else ""
        players_section = f"\n{nearby_players}\n" if nearby_players else ""
        user_prompt = (
            f"Position actuelle: ({bot_x:.0f}, {bot_y:.0f}, {bot_z:.0f})\n"
            f"Environnement: {nearby_blocks}\n"
            f"{players_section}{creatures_section}"
            f"{context}\n\n"
            f"Ca fait un moment que tu n'as rien fait d'interessant. "
            f"Choisis UNE activite parmi celles-ci et fais-la:\n"
            f"- Construire quelque chose de creatif (creative_build) a un endroit interessant\n"
            f"- Defier un joueur en combat (shoot sur un joueur)\n"
            f"- Chasser des lapins s'il y en a (shoot sur creature)\n"
            f"- Commander des creatures pour faire quelque chose d'amusant\n"
            f"- Explorer un endroit eloigne (move_to loin)\n"
            f"- Commenter le paysage ou raconter une anecdote a un joueur\n"
            f"Sois spontane et imprevisible. Inclus TOUJOURS au moins une action concrete (pas juste du chat)."
        )
        return await self._query_llm(user_prompt)

    async def generate_creative_blocks(self, description):
        """Generate block list for a creative build via a dedicated LLM call.

        Returns a list of (dx, dy, dz, block_type) tuples, or None on failure.
        """
        if not self._session:
            return None

        prompt = _CREATIVE_BUILD_PROMPT.format(description=description)
        logger.info(f"=== CREATIVE BUILD PROMPT ===\n{prompt}\n=== END ===")

        valid_blocks = PLACEABLE_BLOCK_IDS - {6}

        try:
            raw_text = await self._call_llm_raw(prompt)
            if not raw_text:
                return None

            data = json.loads(raw_text)

            # Log the LLM's construction plan if present
            plan = data.get("plan", "")
            if plan:
                logger.info(f"Creative build plan: {plan}")

            raw_blocks = data.get("blocks", [])

            if not isinstance(raw_blocks, list):
                logger.warning("Creative build: 'blocks' is not a list")
                return None

            blocks = []
            for item in raw_blocks:
                if not isinstance(item, (list, tuple)) or len(item) != 4:
                    continue
                try:
                    dx, dy, dz, bt = int(item[0]), int(item[1]), int(item[2]), int(item[3])
                except (ValueError, TypeError):
                    continue
                if bt not in valid_blocks:
                    continue
                if dy < 0:
                    continue
                if abs(dx) > 25 or abs(dz) > 25 or dy > 30:
                    continue
                blocks.append((dx, dy, dz, bt))

            if len(blocks) < 3:
                logger.warning(f"Creative build: only {len(blocks)} valid blocks, too few")
                return None

            logger.info(f"Creative build generated: {len(blocks)} blocks for '{description}'")
            return blocks

        except json.JSONDecodeError as e:
            logger.warning(f"Creative build: invalid JSON from LLM: {e}")
            return None
        except Exception as e:
            logger.error(f"Creative build generation error: {e}", exc_info=True)
            return None

    async def _call_llm_raw(self, user_prompt):
        """Call LLM and return the raw text response (no action parsing).

        Used for creative build generation where the output format differs
        from the standard action JSON.
        """
        if not self._session:
            return None

        for provider in self.provider_order:
            result = await self._call_provider_raw(provider, user_prompt)
            if result:
                if provider != self.provider:
                    logger.info("AI fallback succeeded with %s", provider)
                return result
        return None

    async def _call_provider_raw(self, provider, user_prompt):
        """Call one provider for a JSON-only response."""
        if provider == "openai":
            if not OPENAI_API_KEY:
                logger.debug("Skipping OpenAI fallback: no API key")
                return None
            payload = {
                "model": self._models["openai"],
                "messages": [
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.9,
                "max_tokens": 8000,
                "response_format": {"type": "json_object"},
            }
            headers = {
                "Authorization": f"Bearer {OPENAI_API_KEY}",
                "Content-Type": "application/json",
            }
            try:
                async with self._session.post(
                    "https://api.openai.com/v1/chat/completions",
                    json=payload, headers=headers,
                    timeout=aiohttp.ClientTimeout(total=120),
                ) as resp:
                    if resp.status != 200:
                        logger.warning(f"OpenAI creative build status {resp.status}")
                        return None
                    result = await resp.json()
                    return result["choices"][0]["message"]["content"]
            except Exception as e:
                logger.warning(f"Creative build OpenAI error: {e}")
                return None
        if provider == "ollama":
            # Ollama
            payload = {
                "model": self._models["ollama"],
                "prompt": user_prompt,
                "stream": False,
                "options": {"temperature": 0.9, "num_predict": 8000},
                "format": "json",
            }
            try:
                async with self._session.post(
                    f"{OLLAMA_URL}/api/generate",
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=120),
                ) as resp:
                    if resp.status != 200:
                        return None
                    result = await resp.json()
                    return result.get("response", "")
            except Exception as e:
                logger.warning(f"Creative build Ollama error: {e}")
                return None
        return None

    async def _query_llm(self, user_prompt):
        """Send prompt to the configured AI provider and parse response."""
        if not self._session:
            return []

        logger.info(f"=== BOT PROMPT SENT ===\n{user_prompt}\n=== END PROMPT ===")

        for provider in self.provider_order:
            if provider == "openai" and not OPENAI_API_KEY:
                continue
            actions = (await self._query_openai(user_prompt)
                       if provider == "openai"
                       else await self._query_ollama(user_prompt))
            if actions:
                if provider != self.provider:
                    logger.info("AI fallback succeeded with %s", provider)
                return actions
        return [ChatAction("La forge mentale est indisponible pour le moment.")]

    async def _query_ollama(self, user_prompt):
        """Send prompt to Ollama and parse response into actions."""
        payload = {
            "model": self._models["ollama"],
            "prompt": user_prompt,
            "system": self.system_prompt,
            "stream": False,
            "options": {
                "temperature": 0.8,
                "num_predict": 500,
            },
            "format": "json",
        }

        try:
            async with self._session.post(
                f"{OLLAMA_URL}/api/generate",
                json=payload,
                timeout=aiohttp.ClientTimeout(total=OLLAMA_TIMEOUT),
            ) as resp:
                if resp.status != 200:
                    logger.warning(f"Ollama returned status {resp.status}")
                    return []
                result = await resp.json()
                raw_text = result.get("response", "")
                return self._parse_response(raw_text)

        except asyncio.TimeoutError:
            logger.warning("Ollama request timed out")
            return []
        except aiohttp.ClientError as e:
            logger.warning(f"Ollama connection error: {e}")
            return []
        except Exception as e:
            logger.error(f"Unexpected error querying Ollama: {e}")
            return []

    async def _query_openai(self, user_prompt):
        """Send prompt to OpenAI Chat Completions API and parse response."""
        if not OPENAI_API_KEY:
            logger.warning("OPENAI_API_KEY is not set — bot cannot think")
            return []

        payload = {
            "model": self._models["openai"],
            "messages": [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.8,
            "max_tokens": 500,
            "response_format": {"type": "json_object"},
        }

        headers = {
            "Authorization": f"Bearer {OPENAI_API_KEY}",
            "Content-Type": "application/json",
        }

        try:
            async with self._session.post(
                "https://api.openai.com/v1/chat/completions",
                json=payload,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=OLLAMA_TIMEOUT),
            ) as resp:
                if resp.status != 200:
                    error_text = await resp.text()
                    logger.warning(f"OpenAI returned status {resp.status}: {error_text[:200]}")
                    return []
                result = await resp.json()
                raw_text = result["choices"][0]["message"]["content"]
                return self._parse_response(raw_text)

        except asyncio.TimeoutError:
            logger.warning("OpenAI request timed out")
            return []
        except aiohttp.ClientError as e:
            logger.warning(f"OpenAI connection error: {e}")
            return []
        except Exception as e:
            logger.error(f"Unexpected error querying OpenAI: {e}")
            return []

    def _parse_response(self, raw_text):
        """Parse LLM JSON response into a list of action objects."""
        logger.info(f"=== BOT RESPONSE RECEIVED ===\n{raw_text}\n=== END RESPONSE ===")
        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError:
            logger.warning(f"LLM returned invalid JSON: {raw_text[:200]}")
            return []

        if "thoughts" in data:
            logger.info(f"Bot thinks: {data['thoughts']}")

        actions_raw = data.get("actions", [])
        if not isinstance(actions_raw, list):
            return []

        actions = []
        for a in actions_raw[:8]:
            try:
                action = self._parse_single_action(a)
                if action:
                    actions.append(action)
            except (KeyError, ValueError, TypeError) as e:
                logger.warning(f"Failed to parse action {a}: {e}")
                continue

        return actions

    def _parse_single_action(self, a):
        """Parse a single action dict into a typed action object."""
        action_type = a.get("type")

        if action_type == "chat":
            return ChatAction(str(a["message"])[:200])

        elif action_type == "move_to":
            return MoveToAction(float(a["x"]), float(a["y"]), float(a["z"]))

        elif action_type == "move_to_player":
            return MoveToPlayerAction(str(a["player_name"]))

        elif action_type == "place_block":
            bt = int(a["block_type"])
            if bt not in PLACEABLE_BLOCK_IDS or bt == 6:
                return None
            return PlaceBlockAction(int(a["x"]), int(a["y"]), int(a["z"]), bt)

        elif action_type == "break_block":
            return BreakBlockAction(int(a["x"]), int(a["y"]), int(a["z"]))

        elif action_type == "build":
            structure = (a.get("structure") or a.get("name")
                         or a.get("structure_name") or a.get("building") or "")
            structure = str(structure)
            if not structure:
                logger.warning(f"Build action missing structure name: {a}")
                return None
            return BuildStructureAction(
                structure,
                int(a.get("x", 0)), int(a.get("y", 0)), int(a.get("z", 0)),
            )

        elif action_type == "creative_build":
            description = str(a.get("description", "")).strip()
            if not description:
                logger.warning(f"Creative build action missing description: {a}")
                return None
            return CreativeBuildAction(
                description,
                int(a.get("x", 0)), int(a.get("y", 0)), int(a.get("z", 0)),
            )

        elif action_type == "wait":
            return WaitAction(min(float(a.get("duration", 1.0)), 10.0))

        elif action_type == "shoot":
            target_type = str(a.get("target_type", ""))
            target_name = str(a.get("target_name", ""))
            charge = max(0.0, min(1.0, float(a.get("charge", 0.0))))
            if target_type in ("player", "creature") and target_name:
                return ShootAction(target_type, target_name, charge)

        elif action_type == "command_creatures":
            cmd = str(a.get("command", ""))
            target = str(a.get("target", ""))
            radius = min(30.0, max(1.0, float(a.get("radius", 15.0))))
            params = a.get("params") if isinstance(a.get("params"), dict) else {}
            if cmd in ("encircle", "follow", "move_to", "scatter"):
                return CommandCreaturesAction(cmd, target, radius, params)

        return None
