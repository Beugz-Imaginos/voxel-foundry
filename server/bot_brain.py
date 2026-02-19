"""Bot brain: LLM integration via Ollama or OpenAI API."""

import json
import asyncio
import logging
import aiohttp
from server.config import (
    AI_PROVIDER, OLLAMA_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT,
    OPENAI_API_KEY, OPENAI_MODEL, BOT_PERSONALITY,
)
from server.bot_actions import (
    ChatAction, MoveToAction, MoveToPlayerAction,
    PlaceBlockAction, BreakBlockAction, BuildStructureAction, WaitAction,
    ShootAction, CommandCreaturesAction,
)

logger = logging.getLogger("bot.brain")

# ---- Base rules (appended to personality prompt from .env) ----

_BASE_RULES = """
Blocs: herbe(1), terre(2), pierre(3), bois(4), sable(5), feuilles(7), pave(8)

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
Quand un joueur demande de construire, utilise TOUJOURS une action "build" avec le nom exact de la structure.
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


class BotBrain:
    def __init__(self, memory):
        self.memory = memory
        self._session = None
        self.provider = AI_PROVIDER
        self.model = OPENAI_MODEL if self.provider == "openai" else OLLAMA_MODEL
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
                "Tu DOIS inclure une action build dans ta reponse. "
                "Noms valides: maison, tour, mur, pont, arbre, fontaine, pilier\n"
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
            f"Ca fait un moment que tu n'as rien dit. "
            f"Dis quelque chose de naturel: un commentaire sur le paysage, "
            f"une question a un joueur, une observation sur les creatures, une blague, "
            f"ou propose une activite. Un seul message suffit."
        )
        return await self._query_llm(user_prompt)

    async def _query_llm(self, user_prompt):
        """Send prompt to the configured AI provider and parse response."""
        if not self._session:
            return []

        logger.info(f"=== BOT PROMPT SENT ===\n{user_prompt}\n=== END PROMPT ===")

        if self.provider == "openai":
            return await self._query_openai(user_prompt)
        return await self._query_ollama(user_prompt)

    async def _query_ollama(self, user_prompt):
        """Send prompt to Ollama and parse response into actions."""
        payload = {
            "model": self.model,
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
            return [ChatAction("Hmm, j'ai perdu le fil de mes pensees...")]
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
            "model": self.model,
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
            return [ChatAction("Hmm, j'ai perdu le fil de mes pensees...")]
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
            if bt < 1 or bt > 8 or bt == 6:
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
