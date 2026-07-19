"""Bot companion: virtual player with LLM-driven behavior."""

import asyncio
import math
import random
import time
import logging
from server.build_library import architectural_brief, create_build_design
from server.config import (
    BOT_ENABLED, BOT_NAME, BOT_ID,
    BOT_TICK_RATE, BOT_THINK_INTERVAL, BOT_CHAT_RESPONSE_DELAY,
    BOT_FOLLOW_DISTANCE, BOT_MAX_FOLLOW_DISTANCE, BOT_MIN_DISTANCE,
    BOT_BUILD_INTERVAL, BLOCK_AIR, BLOCK_NAMES,
    BOT_VOICE_ENABLED, BOT_VOICE_NAME,
)
from server.player import Player
from server.bot_brain import BotBrain
from server.bot_memory import BotMemory
from server.bot_movement import BotMovement
from server.bot_actions import (
    ChatAction, MoveToAction, MoveToPlayerAction,
    PlaceBlockAction, BreakBlockAction, BuildStructureAction, WaitAction,
    ShootAction, CommandCreaturesAction, CreativeBuildAction,
)
from server.bot_building import BuildPlanner
from server.bot_voice import synthesize_speech

logger = logging.getLogger("bot")


class BotPlayer(Player):
    """A virtual player with no WebSocket."""

    def __init__(self):
        super().__init__(BOT_ID, BOT_NAME, ws=None)
        self.is_bot = True


class BotCompanion:
    """Main bot controller. Owns the BotPlayer, brain, memory, movement, building."""

    def __init__(self, world, network_module):
        self.world = world
        self.network = network_module

        self.player = BotPlayer()
        self.memory = BotMemory()
        self.brain = BotBrain(self.memory)
        self.movement = BotMovement(world)
        self.builder = BuildPlanner()

        self.action_queue = asyncio.Queue(maxsize=20)

        self._running = False
        self._tick_task = None
        self._think_task = None
        self._pending_chat = []
        self._wait_until = 0.0
        self._build_timer = 0.0

        self._move_target = None
        self._is_following = False
        self._chat_targets = {}    # player_name -> (bx, bz) from cursor raycast
        self._last_build_player = None  # player who triggered the last build request
        self._last_shoot_time = 0.0
        # Sustained shooting state
        self._shoot_target = None      # (target_type, target_name, charge)
        self._shoot_interval = 0.6     # seconds between shots
        self._shoot_count = 0          # shots fired (for random charged shots)
        self._shoot_engage_range = 25.0  # move toward target if farther than this
        # Autonomous wandering
        self._wander_timer = 0.0
        self._wander_interval = random.uniform(8.0, 20.0)  # seconds between wanders
        # Kill tracking
        self.rabbit_kills = 0

    async def configure(self, model=None):
        """Reconfigure bot model."""
        if model:
            self.brain.set_model(model)

    async def start(self):
        """Spawn the bot into the game world."""
        if not BOT_ENABLED:
            return

        logger.info("Starting bot companion...")
        await self.brain.start()

        # Find spawn position
        spawn_x, spawn_z = 10, 10
        spawn_y = self.world.find_spawn_y(spawn_x, spawn_z)
        self.player.x = float(spawn_x)
        self.player.y = float(spawn_y)
        self.player.z = float(spawn_z)

        # Register in the players dict
        self.network.players[self.player.id] = self.player

        # Broadcast join to existing players
        await self.network.broadcast({
            "type": "player_joined",
            **self.player.to_dict(),
        }, exclude=self.player.id)

        # Start loops
        self._running = True
        self._tick_task = asyncio.create_task(self._tick_loop())
        self._think_task = asyncio.create_task(self._autonomous_think_loop())

        logger.info(f"Bot '{BOT_NAME}' spawned at ({spawn_x}, {spawn_y}, {spawn_z})")

        # Announce arrival
        await self._broadcast_chat("Salut tout le monde ! Je suis la pour vous aider a construire !", with_voice=True)

    async def stop(self):
        """Remove the bot from the game."""
        self._running = False
        if self._tick_task:
            self._tick_task.cancel()
        if self._think_task:
            self._think_task.cancel()
        await self.brain.stop()

        self.network.players.pop(self.player.id, None)
        await self.network.broadcast({
            "type": "player_left",
            "id": self.player.id,
            "name": self.player.name,
        })
        logger.info("Bot stopped.")

    async def on_player_chat(self, player_name, message, target_pos=None):
        """Called when any player sends a chat message."""
        self.memory.add_chat(player_name, message)
        if target_pos:
            self._chat_targets[player_name] = target_pos

        # Check if message is directed at the bot (by name or keywords)
        msg_lower = message.lower()
        # Dynamic triggers from bot name: "[BOT] Compagnon" -> ["bot", "compagnon"]
        name_words = [w.strip("[]").lower() for w in BOT_NAME.split() if len(w.strip("[]")) > 1]
        triggers = list(set(name_words + [
            "aide", "construis", "viens", "suis", "salut", "hello", "hey",
        ]))
        is_directed = any(t in msg_lower for t in triggers)

        # Always respond if only one human player (1-on-1 conversation)
        human_count = sum(1 for p in self.network.players.values()
                         if not getattr(p, 'is_bot', False))
        if human_count <= 1:
            is_directed = True

        # Follow/freedom triggers
        follow_words = ["viens", "suis", "follow", "ici", "vient", "reviens"]
        freedom_words = ["va", "explore", "libre", "pars", "go", "degage"]
        if any(w in msg_lower for w in follow_words):
            self._is_following = True
        elif any(w in msg_lower for w in freedom_words):
            self._is_following = False
            self._move_target = None

        if is_directed:
            self._pending_chat.append((player_name, message))

    def on_death(self):
        """Called when the bot dies. Stop all ongoing actions."""
        logger.info("Bot died — stopping all actions")
        # Stop shooting
        self._shoot_target = None
        self._shoot_count = 0
        # Cancel building
        if self.builder.is_building():
            self.builder.cancel()
        # Clear movement
        self._move_target = None
        self._is_following = False
        # Flush action queue
        while not self.action_queue.empty():
            try:
                self.action_queue.get_nowait()
            except asyncio.QueueEmpty:
                break
        # Clear pending chats
        self._pending_chat.clear()
        self._wait_until = 0.0

    async def on_player_join(self, player_name, player_id):
        """Called when a real player joins."""
        self.memory.register_player(player_id, player_name)
        self.memory.add_event(f"{player_name} a rejoint la partie")
        await asyncio.sleep(1.0)
        await self._broadcast_chat(f"Bienvenue {player_name} ! Content de te voir !", with_voice=True)

    async def on_player_leave(self, player_name, player_id):
        """Called when a real player leaves."""
        self.memory.unregister_player(player_id)
        self.memory.add_event(f"{player_name} a quitte la partie")
        await self._broadcast_chat(f"Au revoir {player_name} !", with_voice=True)

    # ---- Tick Loop (4 Hz) ----

    async def _tick_loop(self):
        tick_interval = 1.0 / BOT_TICK_RATE
        while self._running:
            try:
                tick_start = time.monotonic()

                # If dead, stop everything and skip processing
                if getattr(self.player, 'is_dead', False):
                    if self._shoot_target is not None or self.builder.is_building():
                        self.on_death()
                    await asyncio.sleep(tick_interval)
                    continue

                await self._process_pending_chats()
                await self._process_action_queue()
                await self._auto_defend_wolves()
                await self._process_shooting()
                await self._process_building(tick_interval)
                await self._process_movement(tick_interval)
                await self._broadcast_position()

                elapsed = time.monotonic() - tick_start
                sleep_time = max(0, tick_interval - elapsed)
                await asyncio.sleep(sleep_time)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Bot tick error: {e}", exc_info=True)
                await asyncio.sleep(1.0)

    async def _process_pending_chats(self):
        if not self._pending_chat:
            return
        # Don't process chats while actively building (prevents build interruption)
        if self.builder.is_building():
            return

        player_name, message = self._pending_chat.pop(0)
        await asyncio.sleep(BOT_CHAT_RESPONSE_DELAY)

        nearby_creatures = self._describe_nearby_creatures()
        nearby_players = self._describe_nearby_players()
        actions = await self.brain.think_reactive(
            player_name, message,
            self.player.x, self.player.y, self.player.z,
            nearby_creatures=nearby_creatures,
            nearby_players=nearby_players,
        )

        self._last_build_player = player_name

        # Combine all chat actions into a single message
        chat_messages = [a.message for a in actions if isinstance(a, ChatAction)]
        non_chat_actions = [a for a in actions if not isinstance(a, ChatAction)]
        if chat_messages:
            combined = " ".join(chat_messages)
            non_chat_actions.insert(0, ChatAction(combined))

        for action in non_chat_actions:
            try:
                self.action_queue.put_nowait(action)
            except asyncio.QueueFull:
                break

    async def _process_action_queue(self):
        for _ in range(5):
            if self.action_queue.empty():
                break
            action = self.action_queue.get_nowait()
            await self._execute_action(action)

    async def _execute_action(self, action):
        if isinstance(action, ChatAction):
            await self._broadcast_chat(action.message)
            self.memory.add_chat("bot", action.message)

        elif isinstance(action, MoveToAction):
            self._move_target = (action.x, action.y, action.z)
            self._is_following = False
            await self._broadcast_status("move", f"Deplacement vers ({action.x:.0f}, {action.y:.0f}, {action.z:.0f})")

        elif isinstance(action, MoveToPlayerAction):
            for p in self.network.players.values():
                if p.name.lower() == action.player_name.lower():
                    self._move_target = (p.x, p.y, p.z)
                    self._is_following = True
                    await self._broadcast_status("follow", f"Suivi de {action.player_name}")
                    break

        elif isinstance(action, PlaceBlockAction):
            current = self.world.get_block(action.x, action.y, action.z)
            if current == BLOCK_AIR:
                self.world.set_block(action.x, action.y, action.z, action.block_type)
                await self.network.broadcast({
                    "type": "block_update",
                    "x": action.x, "y": action.y, "z": action.z,
                    "block_type": action.block_type,
                })
                block_name = BLOCK_NAMES.get(action.block_type, "bloc")
                await self._broadcast_status("place", f"Place {block_name} a ({action.x}, {action.y}, {action.z})")

        elif isinstance(action, BreakBlockAction):
            current = self.world.get_block(action.x, action.y, action.z)
            if current != BLOCK_AIR and action.y > 0:
                self.world.set_block(action.x, action.y, action.z, BLOCK_AIR)
                self.world.set_metadata(action.x, action.y, action.z, 0)
                await self.network.broadcast({
                    "type": "block_update",
                    "x": action.x, "y": action.y, "z": action.z,
                    "block_type": BLOCK_AIR,
                    "water_level": 0,
                })
                if self.network.water_simulator:
                    self.network.water_simulator.mark_dirty(action.x, action.y, action.z)
                await self._broadcast_status("break", f"Casse un bloc a ({action.x}, {action.y}, {action.z})")

        elif isinstance(action, BuildStructureAction):
            if self.builder.is_building():
                logger.info("Skipping build action: already building")
                return
            # Fix Y: anchor build to actual ground level
            bx, bz = int(action.x), int(action.z)
            if bx == 0 and bz == 0:
                # Use player cursor target if available, otherwise bot position
                target = None
                if self._last_build_player:
                    target = self._chat_targets.pop(self._last_build_player, None)
                if not target:
                    # Fallback: use any available chat target
                    for pname in list(self._chat_targets):
                        target = self._chat_targets.pop(pname)
                        break
                if target:
                    bx, bz = target
                else:
                    bx, bz = int(self.player.x), int(self.player.z)
            by = self.world.find_build_y(bx, bz)
            logger.info(f"Build request: structure='{action.structure_name}' at ({bx}, {by}, {bz})")
            success = self.builder.start_build(
                action.structure_name,
                bx, by, bz,
            )
            if success:
                desc = self.builder.plan_description
                self.memory.current_task = f"Construction: {desc}"
                await self._broadcast_chat(f"Je commence a construire {desc} !", with_voice=False)
                await self._broadcast_status("build", f"Construction: {desc}")
            else:
                logger.warning(f"Build failed: unknown structure '{action.structure_name}'")
                await self._broadcast_chat(
                    f"Je ne connais pas '{action.structure_name}'. "
                    f"Je sais construire: maison, tour, mur, pont, arbre, fontaine, pilier !",
                    with_voice=False,
                )

        elif isinstance(action, CreativeBuildAction):
            if self.builder.is_building():
                logger.info("Skipping creative build action: already building")
                return
            # Resolve build position (same logic as BuildStructureAction)
            bx, bz = int(action.x), int(action.z)
            if bx == 0 and bz == 0:
                target = None
                if self._last_build_player:
                    target = self._chat_targets.pop(self._last_build_player, None)
                if not target:
                    for pname in list(self._chat_targets):
                        target = self._chat_targets.pop(pname)
                        break
                if target:
                    bx, bz = target
                else:
                    bx, bz = int(self.player.x), int(self.player.z)
            by = self.world.find_build_y(bx, bz)

            logger.info(f"Creative build request: '{action.description}' at ({bx}, {by}, {bz})")
            await self._broadcast_chat(
                f"Je vais imaginer et construire {action.description}... Laisse-moi reflechir !",
                with_voice=False,
            )
            await self._broadcast_status("think", f"Imagination: {action.description}")

            # Launch LLM call as background task (non-blocking)
            asyncio.create_task(
                self._creative_build_background(action.description, bx, by, bz)
            )

        elif isinstance(action, WaitAction):
            self._wait_until = time.monotonic() + action.duration
            await self._broadcast_status("wait", f"Attente {action.duration:.1f}s")

        elif isinstance(action, ShootAction):
            if action.target_name.lower() == "stop":
                # Stop sustained shooting
                self._shoot_target = None
                await self._broadcast_status("shoot", "Tir arrete")
            else:
                # Start sustained shooting at target
                charge = max(0.0, min(1.0, action.charge))
                self._shoot_target = (action.target_type, action.target_name, charge)
                await self._broadcast_status("shoot", f"Tir continu sur {action.target_name}")

        elif isinstance(action, CommandCreaturesAction):
            cm = getattr(self.network, 'creature_manager', None)
            if cm is None:
                return

            target_value = None
            if action.command in ("encircle", "follow"):
                for p in self.network.players.values():
                    if p.name.lower() == action.target.lower():
                        target_value = p.id
                        break
            elif action.command == "move_to" and action.target:
                parts = action.target.split(",")
                if len(parts) == 3:
                    try:
                        target_value = (float(parts[0]), float(parts[1]), float(parts[2]))
                    except ValueError:
                        pass
            # scatter needs no specific target

            count = cm.set_command_radius(
                self.player.x, self.player.z, action.radius,
                action.command, target_value, action.params or {},
            )
            logger.info(f"Creature command '{action.command}' sent to {count} creatures")
            await self._broadcast_status(
                "command", f"Commande '{action.command}' envoyee a {count} creatures"
            )

    async def _creative_build_background(self, description, bx, by, bz):
        """Generate creative blocks via LLM in background, then start the build."""
        try:
            biome = self.world.get_biome(bx, bz)
            blocks = await self.brain.generate_creative_blocks(architectural_brief(description, biome))
            display_description = description
            if not blocks:
                design = create_build_design(description, biome)
                blocks = design.blocks
                display_description = design.title

            # Check bot is still alive before starting
            if getattr(self.player, 'is_dead', False):
                return

            # Check not already building something else
            if self.builder.is_building():
                return

            success = self.builder.start_creative_build(blocks, bx, by, bz, display_description)
            if success:
                self.memory.current_task = f"Construction creative: {display_description}"
                await self._broadcast_chat(
                    f"C'est parti ! Je construis {display_description} ({len(blocks)} blocs) !",
                    with_voice=False,
                )
                await self._broadcast_status("build", f"Construction: {display_description}")
            else:
                await self._broadcast_chat(
                    f"La generation de {display_description} a echoue...",
                    with_voice=False,
                )
        except Exception as e:
            logger.error(f"Creative build background error: {e}", exc_info=True)
            await self._broadcast_chat(
                f"Erreur lors de l'imagination de {description}...",
                with_voice=False,
            )

    async def on_hit(self, attacker_name):
        """Auto-riposte quand le bot est touche par un projectile."""
        self._shoot_target = ("player", attacker_name, 0.0)
        self._shoot_count = 0
        await self._broadcast_chat(f"Aie ! {attacker_name}, tu vas le regretter !", with_voice=False)

    async def _auto_defend_wolves(self):
        """Auto-target nearest aggressive wolf (attacking a player) if no current shoot target."""
        if self._shoot_target is not None:
            return  # already shooting at something
        cm = getattr(self.network, 'creature_manager', None)
        if not cm:
            return
        best_wolf = None
        best_dist = 30.0  # auto-engage range for wolves
        for c in cm.creatures.values():
            if c.type != "wolf" or not c.alive or c.drowned:
                continue
            # Only engage wolves that are actively aggressive toward players
            if c.state != "aggressive":
                continue
            dx = c.x - self.player.x
            dz = c.z - self.player.z
            dist = math.sqrt(dx * dx + dz * dz)
            if dist < best_dist:
                best_dist = dist
                best_wolf = c
        if best_wolf:
            self._shoot_target = ("creature", best_wolf.id, 0.0)
            self._shoot_count = 0

    def _find_nearest_creature(self):
        """Find the nearest alive rabbit (not wolf) to the bot."""
        cm = getattr(self.network, 'creature_manager', None)
        if not cm:
            return None
        best_c = None
        best_dist = float('inf')
        for c in cm.creatures.values():
            if not c.alive or c.drowned:
                continue
            if c.type == "wolf":
                continue  # wolves are handled by _auto_defend_wolves
            dx = c.x - self.player.x
            dz = c.z - self.player.z
            dist = math.sqrt(dx * dx + dz * dz)
            if dist < best_dist:
                best_dist = dist
                best_c = c
        return best_c

    async def _process_shooting(self):
        """Sustained shooting: track target, move toward it, fire with occasional charged shots."""
        if self._shoot_target is None:
            return

        target_type, target_name, base_charge = self._shoot_target
        target_pos = None
        target_ground = None  # position for movement (feet level)

        if target_type == "player":
            if target_name == "all":
                # Hunt mode: target nearest alive human player
                best_dist = float('inf')
                for p in self.network.players.values():
                    if p.id == self.player.id or getattr(p, 'is_bot', False):
                        continue
                    if getattr(p, 'is_dead', False):
                        continue
                    dx = p.x - self.player.x
                    dz = p.z - self.player.z
                    dist = math.sqrt(dx * dx + dz * dz)
                    if dist < best_dist:
                        best_dist = dist
                        target_pos = (p.x, p.y + 0.9, p.z)
                        target_ground = (p.x, p.y, p.z)
            else:
                for p in self.network.players.values():
                    if p.name.lower() == target_name.lower() and not getattr(p, 'is_dead', False):
                        target_pos = (p.x, p.y + 0.9, p.z)
                        target_ground = (p.x, p.y, p.z)
                        break
        elif target_type == "creature":
            if target_name == "all":
                # Hunt mode: auto-target nearest alive creature
                c = self._find_nearest_creature()
                if c:
                    target_pos = (c.x, c.y + 0.2, c.z)
                    target_ground = (c.x, c.y, c.z)
            else:
                cm = getattr(self.network, 'creature_manager', None)
                if cm:
                    c = cm.creatures.get(target_name)
                    if c and c.alive and not c.drowned:
                        target_pos = (c.x, c.y + 0.2, c.z)
                        target_ground = (c.x, c.y, c.z)
                    else:
                        # Specific creature dead — stop (don't auto-chain)
                        self._shoot_target = None
                        self._shoot_count = 0
                        return

        if not target_pos or not self.network.projectile_manager:
            if target_type == "creature" and target_name == "all":
                # No creatures left — keep hunting mode, just wait
                return
            self._shoot_target = None
            self._shoot_count = 0
            return

        # Track the target: move toward it if too far
        dx_ground = target_ground[0] - self.player.x
        dz_ground = target_ground[2] - self.player.z
        dist_to_target = math.sqrt(dx_ground * dx_ground + dz_ground * dz_ground)
        if dist_to_target > self._shoot_engage_range:
            self._move_target = target_ground
            self._is_following = False

        # Fire at interval
        now = time.monotonic()
        if now - self._last_shoot_time < self._shoot_interval:
            return

        # Random charged shot every 15-30 shots
        self._shoot_count += 1
        if self._shoot_count % random.randint(15, 30) == 0:
            charge = random.uniform(0.6, 1.0)
        else:
            charge = base_charge

        eye_x = self.player.x
        eye_y = self.player.y + 1.6
        eye_z = self.player.z
        dx = target_pos[0] - eye_x
        dy = target_pos[1] - eye_y
        dz = target_pos[2] - eye_z
        horizontal_dist = math.sqrt(dx * dx + dz * dz)
        yaw = math.atan2(-dx, -dz)
        pitch = math.atan2(dy, horizontal_dist) if horizontal_dist > 0.01 else 0.0
        self.player.yaw = yaw
        self.player.pitch = pitch
        await self.network.projectile_manager.spawn(
            self.player.id, eye_x, eye_y, eye_z, yaw, pitch, charge,
        )
        self._last_shoot_time = now

    async def _process_building(self, dt):
        if not self.builder.is_building():
            return

        self._build_timer += dt
        if self._build_timer < BOT_BUILD_INTERVAL:
            return
        self._build_timer = 0.0

        block = self.builder.next_block()
        if block is None:
            desc = self.builder.plan_description
            ox, oy, oz = self.builder.origin
            self.memory.record_build(desc, ox, oy, oz)
            self.memory.current_task = None
            await self._broadcast_chat(f"J'ai fini de construire {desc} !", with_voice=False)
            return

        x, y, z, block_type = block
        current = self.world.get_block(x, y, z)
        if current == BLOCK_AIR:
            self.world.set_block(x, y, z, block_type)
            await self.network.broadcast({
                "type": "block_update",
                "x": x, "y": y, "z": z,
                "block_type": block_type,
            })

    async def _process_movement(self, dt):
        if time.monotonic() < self._wait_until:
            return

        # Always apply gravity
        new_y = self.movement.apply_gravity(self.player.x, self.player.y, self.player.z, dt)
        if abs(new_y - self.player.y) > 0.01:
            self.player.y = new_y

        nearest_pos = self._find_nearest_player_pos()

        # Safety teleport if way too far from any player
        if nearest_pos:
            px, py, pz = nearest_pos
            dist = math.sqrt(
                (self.player.x - px) ** 2 + (self.player.z - pz) ** 2
            )

            if dist > BOT_MAX_FOLLOW_DISTANCE:
                offset_x = px + 3.0
                offset_z = pz + 3.0
                ground_y = self.world.find_spawn_y(int(offset_x), int(offset_z))
                self.player.x = offset_x
                self.player.y = float(ground_y)
                self.player.z = offset_z
                self._move_target = None
                self._is_following = False
                return

            # Follow mode: only when explicitly called by a player
            if self._is_following:
                if dist > BOT_FOLLOW_DISTANCE:
                    self._move_target = (px, py, pz)
                else:
                    # Arrived near player, stop following
                    self._is_following = False
                    self._move_target = None
                    return

        # No target? Wander around autonomously
        if self._move_target is None:
            self._wander_timer += dt
            if self._wander_timer >= self._wander_interval:
                self._wander_timer = 0.0
                self._wander_interval = random.uniform(8.0, 20.0)
                # Pick a random nearby point to walk to (10-25 blocks away)
                angle = random.uniform(0, math.pi * 2)
                dist = random.uniform(10.0, 25.0)
                wx = self.player.x + math.cos(angle) * dist
                wz = self.player.z + math.sin(angle) * dist
                wy = float(self.world.find_spawn_y(int(wx), int(wz)))
                # Don't wander too far from players
                if nearest_pos:
                    pdx = wx - nearest_pos[0]
                    pdz = wz - nearest_pos[2]
                    if math.sqrt(pdx * pdx + pdz * pdz) < BOT_MAX_FOLLOW_DISTANCE * 0.5:
                        self._move_target = (wx, wy, wz)
            return

        tx, ty, tz = self._move_target
        new_x, new_y, new_z, arrived = self.movement.step_toward(
            self.player.x, self.player.y, self.player.z,
            tx, ty, tz, dt,
        )

        # Don't move too close to any player
        too_close = False
        for p in self.network.players.values():
            if p.id == self.player.id or getattr(p, 'is_bot', False):
                continue
            d = math.sqrt((new_x - p.x) ** 2 + (new_z - p.z) ** 2)
            if d < BOT_MIN_DISTANCE:
                too_close = True
                break

        if not too_close:
            self.player.x = new_x
            self.player.y = new_y
            self.player.z = new_z

        # Face toward target
        dx = tx - self.player.x
        dz = tz - self.player.z
        if abs(dx) > 0.01 or abs(dz) > 0.01:
            self.player.yaw = math.atan2(-dx, -dz)

        if arrived:
            self._move_target = None

    def _find_nearest_player_pos(self):
        best_dist = float("inf")
        best_pos = None
        for pid, p in self.network.players.items():
            if pid == self.player.id:
                continue
            if getattr(p, 'is_bot', False):
                continue
            dist = math.sqrt(
                (self.player.x - p.x) ** 2 + (self.player.z - p.z) ** 2
            )
            if dist < best_dist:
                best_dist = dist
                best_pos = (p.x, p.y, p.z)
        return best_pos

    async def _broadcast_position(self):
        await self.network.broadcast({
            "type": "player_moved",
            "id": self.player.id,
            "x": self.player.x,
            "y": self.player.y,
            "z": self.player.z,
            "yaw": self.player.yaw,
            "pitch": self.player.pitch,
        }, exclude=self.player.id)

    async def _broadcast_chat(self, message, with_voice=True):
        await self.network.broadcast({
            "type": "chat_message",
            "name": self.player.name,
            "message": message,
        })
        logger.info(f"[bot chat] {message}")

        # Generate and broadcast TTS voice if enabled and requested
        if with_voice and BOT_VOICE_ENABLED:
            asyncio.create_task(self._send_voice(message))

    async def _send_voice(self, message):
        """Generate TTS audio and broadcast it to all clients."""
        try:
            audio_b64 = await synthesize_speech(message, BOT_VOICE_NAME)
            if audio_b64:
                await self.network.broadcast({
                    "type": "bot_voice",
                    "audio": audio_b64,
                })
        except Exception as e:
            logger.error(f"Voice broadcast failed: {e}")

    async def _broadcast_status(self, action_type, description):
        """Broadcast bot action status to all clients for display."""
        await self.network.broadcast({
            "type": "bot_status",
            "action": action_type,
            "description": description,
            "building": self.builder.is_building(),
            "build_progress": self.builder.progress_string(),
        })

    # ---- Autonomous Think Loop ----

    async def _autonomous_think_loop(self):
        while self._running:
            try:
                await asyncio.sleep(BOT_THINK_INTERVAL)

                if not self.action_queue.empty() or self.builder.is_building():
                    continue

                human_count = sum(
                    1 for p in self.network.players.values()
                    if not getattr(p, 'is_bot', False)
                )
                if human_count == 0:
                    continue

                await self._broadcast_status("think", "Reflexion en cours...")

                nearby = self._describe_nearby_blocks()
                nearby_creatures = self._describe_nearby_creatures()
                nearby_players = self._describe_nearby_players()
                actions = await self.brain.think_autonomous(
                    self.player.x, self.player.y, self.player.z,
                    nearby,
                    nearby_creatures=nearby_creatures,
                    nearby_players=nearby_players,
                )

                # Combine all chat actions into a single message
                chat_msgs = [a.message for a in actions if isinstance(a, ChatAction)]
                non_chat = [a for a in actions if not isinstance(a, ChatAction)]
                if chat_msgs:
                    non_chat.insert(0, ChatAction(" ".join(chat_msgs)))

                for action in non_chat:
                    try:
                        self.action_queue.put_nowait(action)
                    except asyncio.QueueFull:
                        break

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Autonomous think error: {e}", exc_info=True)
                await asyncio.sleep(5.0)

    def _describe_nearby_blocks(self):
        bx, by, bz = int(self.player.x), int(self.player.y), int(self.player.z)
        counts = {}
        for dx in range(-8, 9):
            for dy in range(-3, 6):
                for dz in range(-8, 9):
                    block = self.world.get_block(bx + dx, by + dy, bz + dz)
                    if block != BLOCK_AIR:
                        name = BLOCK_NAMES.get(block, f"bloc_{block}")
                        counts[name] = counts.get(name, 0) + 1

        if not counts:
            return "principalement de l'air"

        sorted_blocks = sorted(counts.items(), key=lambda x: -x[1])[:5]
        return ", ".join(f"{name}({c})" for name, c in sorted_blocks)

    def _describe_nearby_creatures(self):
        """Describe creatures near the bot for LLM context."""
        cm = getattr(self.network, 'creature_manager', None)
        if cm is None:
            return ""

        perception_radius = 80.0
        nearby = []
        for c in cm.creatures.values():
            if not c.alive or c.drowned:
                continue
            dx = c.x - self.player.x
            dz = c.z - self.player.z
            dist = math.sqrt(dx * dx + dz * dz)
            if dist <= perception_radius:
                nearby.append((c, dist))

        if not nearby:
            return ""

        nearby.sort(key=lambda t: t[1])
        descriptions = []
        for c, dist in nearby[:10]:
            label = "loup" if c.type == "wolf" else "lapin"
            descriptions.append(
                f"{label}(id={c.id}, pos=({c.x:.0f},{c.y:.0f},{c.z:.0f}), "
                f"dist={dist:.0f}m, etat={c.state}, hp={c.hp})"
            )
        return "Creatures proches:\n  " + "\n  ".join(descriptions)

    def _describe_nearby_players(self):
        """Describe player positions for LLM context."""
        descriptions = []
        for p in self.network.players.values():
            if p.id == self.player.id or getattr(p, 'is_bot', False):
                continue
            if getattr(p, 'is_dead', False):
                continue
            dx = p.x - self.player.x
            dz = p.z - self.player.z
            dist = math.sqrt(dx * dx + dz * dz)
            descriptions.append(
                f"{p.name}(pos=({p.x:.0f},{p.y:.0f},{p.z:.0f}), dist={dist:.0f}m)"
            )
        if not descriptions:
            return ""
        return "Joueurs proches:\n  " + "\n  ".join(descriptions)
