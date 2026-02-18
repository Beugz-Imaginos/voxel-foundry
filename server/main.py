"""Server entry point: starts aiohttp app with static files + WebSocket."""

import os
import asyncio
import logging
import shutil
import subprocess
import aiohttp
from aiohttp import web
from server.config import HOST, PORT, WORLD_SEED, BOT_ENABLED, OLLAMA_URL, OLLAMA_MODEL, DAY_NIGHT_CYCLE, AI_PROVIDER, OPENAI_MODEL
from server.world import World
from server import network
from server.bot import BotCompanion
from server.projectile import ProjectileManager
from server.water import WaterSimulator
from server.creature import CreatureManager
from server.portal import PortalManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)

logger = logging.getLogger("main")

# ---- Ollama auto-start ----

_ollama_process = None


async def _is_ollama_running():
    """Check if Ollama API is reachable."""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{OLLAMA_URL}/api/tags",
                timeout=aiohttp.ClientTimeout(total=3),
            ) as resp:
                return resp.status == 200
    except Exception:
        return False


async def _ensure_ollama_running():
    """Start Ollama server if not already running, then ensure model is available."""
    global _ollama_process

    if await _is_ollama_running():
        logger.info("Ollama is already running")
        await _ensure_model_available()
        return True

    # Try to find ollama executable
    ollama_cmd = shutil.which("ollama")
    if not ollama_cmd:
        # Windows: check common install paths
        for candidate in [
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe"),
            os.path.expandvars(r"%PROGRAMFILES%\Ollama\ollama.exe"),
            r"C:\Program Files\Ollama\ollama.exe",
        ]:
            if os.path.isfile(candidate):
                ollama_cmd = candidate
                break

    if not ollama_cmd:
        logger.warning("Ollama executable not found - bot will work without LLM until Ollama is started manually")
        return False

    logger.info(f"Starting Ollama server ({ollama_cmd})...")
    try:
        _ollama_process = subprocess.Popen(
            [ollama_cmd, "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as e:
        logger.warning(f"Failed to start Ollama: {e}")
        return False

    # Wait for Ollama to be ready (up to 15 seconds)
    for i in range(30):
        await asyncio.sleep(0.5)
        if await _is_ollama_running():
            logger.info("Ollama server started successfully")
            await _ensure_model_available()
            return True

    logger.warning("Ollama server started but not responding after 15s")
    return False


async def _ensure_model_available():
    """Check if the configured model is available, pull it if not."""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{OLLAMA_URL}/api/tags",
                timeout=aiohttp.ClientTimeout(total=5),
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    models = [m["name"] for m in data.get("models", [])]
                    # Check exact match or match without tag
                    model_base = OLLAMA_MODEL.split(":")[0]
                    if any(OLLAMA_MODEL in m or model_base in m for m in models):
                        logger.info(f"Model '{OLLAMA_MODEL}' is available")
                        return

            # Model not found, pull it
            logger.info(f"Model '{OLLAMA_MODEL}' not found locally, pulling... (this may take a while)")
            async with session.post(
                f"{OLLAMA_URL}/api/pull",
                json={"name": OLLAMA_MODEL, "stream": False},
                timeout=aiohttp.ClientTimeout(total=600),
            ) as resp:
                if resp.status == 200:
                    logger.info(f"Model '{OLLAMA_MODEL}' pulled successfully")
                else:
                    text = await resp.text()
                    logger.warning(f"Failed to pull model '{OLLAMA_MODEL}': {text[:200]}")
    except Exception as e:
        logger.warning(f"Error checking/pulling model: {e}")


def _ignore_connection_reset(loop, context):
    """Suppress ConnectionResetError from Windows ProactorEventLoop."""
    exception = context.get("exception")
    if isinstance(exception, (ConnectionResetError, ConnectionAbortedError)):
        return
    loop.default_exception_handler(context)


async def portal_tick(portal_mgr, dt):
    """Check player and projectile portal traversals."""
    players = network.players
    proj_mgr = network.projectile_manager

    # Check players
    for pid, player in list(players.items()):
        if getattr(player, 'is_dead', False):
            player.prev_x = player.x
            player.prev_y = player.y
            player.prev_z = player.z
            continue

        prev_pos = (player.prev_x, player.prev_y, player.prev_z)
        now_pos = (player.x, player.y, player.z)
        velocity = (player.vx, player.vy, player.vz)

        teleported, new_pos, new_vel, new_yaw, new_pitch = await portal_mgr.check_teleportation(
            f"player:{pid}", prev_pos, now_pos, velocity, radius=0.3,
            yaw=player.yaw, pitch=player.pitch,
        )

        if teleported:
            player.x, player.y, player.z = new_pos
            player.vx, player.vy, player.vz = new_vel
            if new_yaw is not None:
                player.yaw = new_yaw
            if new_pitch is not None:
                player.pitch = new_pitch
            # Update prev immediately to prevent re-triggering
            player.prev_x = player.x
            player.prev_y = player.y
            player.prev_z = player.z
            # Notify the teleported player IMMEDIATELY (no blocking)
            await network.send_to(player, {
                "type": "portal_teleport",
                "x": player.x,
                "y": player.y,
                "z": player.z,
                "vx": new_vel[0],
                "vy": new_vel[1],
                "vz": new_vel[2],
                "yaw": player.yaw,
                "pitch": player.pitch,
            })
            # Broadcast updated position
            await network.broadcast({
                "type": "player_moved",
                "id": player.id,
                "x": player.x,
                "y": player.y,
                "z": player.z,
                "yaw": player.yaw,
                "pitch": player.pitch,
            }, exclude=player.id)
            # Load chunks around new position in background (non-blocking)
            asyncio.create_task(network.send_chunks_around_player(player))
            continue

        player.prev_x = player.x
        player.prev_y = player.y
        player.prev_z = player.z

    # Check projectiles
    if proj_mgr:
        for proj in list(proj_mgr.projectiles):
            if not proj.alive:
                continue
            prev_pos = (proj.x - proj.dx * proj.speed * dt,
                        proj.y - proj.dy * proj.speed * dt,
                        proj.z - proj.dz * proj.speed * dt)
            now_pos = (proj.x, proj.y, proj.z)
            velocity = (proj.dx * proj.speed,
                        proj.dy * proj.speed,
                        proj.dz * proj.speed)

            teleported, new_pos, new_vel, _, _ = await portal_mgr.check_teleportation(
                f"proj:{proj.id}", prev_pos, now_pos, velocity, radius=0.1
            )

            if teleported:
                proj.x, proj.y, proj.z = new_pos
                speed = (new_vel[0]**2 + new_vel[1]**2 + new_vel[2]**2) ** 0.5
                if speed > 0.001:
                    proj.dx = new_vel[0] / speed
                    proj.dy = new_vel[1] / speed
                    proj.dz = new_vel[2] / speed
                # Broadcast updated projectile position
                await network.broadcast({
                    "type": "projectile_teleport",
                    "id": proj.id,
                    "x": proj.x, "y": proj.y, "z": proj.z,
                    "dx": proj.dx, "dy": proj.dy, "dz": proj.dz,
                })

    # Check creatures
    creature_mgr = getattr(network, 'creature_manager', None)
    if creature_mgr:
        for cid, creature in list(creature_mgr.creatures.items()):
            if not creature.alive or creature.drowned:
                continue
            prev_x = getattr(creature, 'prev_x', creature.x)
            prev_y = getattr(creature, 'prev_y', creature.y)
            prev_z = getattr(creature, 'prev_z', creature.z)
            prev_pos = (prev_x, prev_y, prev_z)
            now_pos = (creature.x, creature.y, creature.z)
            velocity = (creature.vx, creature.vy, creature.vz)

            teleported, new_pos, new_vel, _, _ = await portal_mgr.check_teleportation(
                f"creature:{cid}", prev_pos, now_pos, velocity, radius=0.2
            )

            if teleported:
                creature.x, creature.y, creature.z = new_pos
                creature.vx, creature.vy, creature.vz = new_vel
                creature.prev_x = creature.x
                creature.prev_y = creature.y
                creature.prev_z = creature.z
            else:
                creature.prev_x = creature.x
                creature.prev_y = creature.y
                creature.prev_z = creature.z

    # Periodic cleanup
    portal_mgr.cleanup_cooldowns()


def create_app():
    app = web.Application()

    # Initialize world
    network.world = World(WORLD_SEED)

    # Initialize projectile manager
    proj_mgr = ProjectileManager(network.world, network)
    network.projectile_manager = proj_mgr

    # Initialize water simulator
    water_sim = WaterSimulator(network.world, network.broadcast)
    network.water_simulator = water_sim

    # Initialize creature manager
    creature_mgr = CreatureManager(network.world, network)
    network.creature_manager = creature_mgr

    # Initialize portal manager
    portal_mgr = PortalManager(network.world, network)
    network.portal_manager = portal_mgr

    # Initialize bot companion
    bot = None
    if BOT_ENABLED:
        bot = BotCompanion(network.world, network)
        network.bot_companion = bot

    projectile_task = None
    time_task = None
    water_task = None
    creature_task = None
    portal_task = None

    async def projectile_loop():
        """Server-side projectile simulation at 20 Hz."""
        dt = 0.05
        while True:
            try:
                await proj_mgr.tick(dt)
                await proj_mgr.tick_respawns(dt)
                await asyncio.sleep(dt)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Projectile loop error: {e}", exc_info=True)
                await asyncio.sleep(1.0)

    async def time_loop():
        """Broadcast world time at 2 Hz for day/night cycle."""
        dt = 0.5
        while True:
            try:
                world_time = network.world.update_time(dt)
                await network.broadcast({
                    "type": "time_update",
                    "time": round(world_time, 4),
                })
                await asyncio.sleep(dt)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Time loop error: {e}", exc_info=True)
                await asyncio.sleep(1.0)

    async def water_loop():
        """Water fluid simulation at 4 Hz."""
        dt = 0.25
        while True:
            try:
                await water_sim.tick()
                await asyncio.sleep(dt)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Water loop error: {e}", exc_info=True)
                await asyncio.sleep(1.0)

    async def creature_loop():
        """Creature AI and physics at 6 Hz."""
        dt = 1 / 6
        while True:
            try:
                await creature_mgr.tick(dt)
                await asyncio.sleep(dt)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Creature loop error: {e}", exc_info=True)
                await asyncio.sleep(1.0)

    async def portal_loop():
        """Portal teleportation detection at 20 Hz."""
        dt = 0.05
        while True:
            try:
                await portal_tick(portal_mgr, dt)
                await asyncio.sleep(dt)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Portal loop error: {e}", exc_info=True)
                await asyncio.sleep(1.0)

    async def on_startup(app_):
        nonlocal projectile_task, time_task, water_task, creature_task
        if BOT_ENABLED and AI_PROVIDER == "ollama":
            await _ensure_ollama_running()
        if bot:
            await bot.start()
        projectile_task = asyncio.create_task(projectile_loop())
        water_task = asyncio.create_task(water_loop())
        creature_task = asyncio.create_task(creature_loop())
        portal_task = asyncio.create_task(portal_loop())
        if DAY_NIGHT_CYCLE:
            time_task = asyncio.create_task(time_loop())

    async def on_shutdown(app_):
        nonlocal projectile_task, time_task, water_task, creature_task
        if bot:
            await bot.stop()
        if projectile_task:
            projectile_task.cancel()
        if water_task:
            water_task.cancel()
        if creature_task:
            creature_task.cancel()
        if portal_task:
            portal_task.cancel()
        if time_task:
            time_task.cancel()
        # Clean up Ollama process if we started it
        if _ollama_process and _ollama_process.poll() is None:
            logger.info("Stopping Ollama server...")
            _ollama_process.terminate()

    app.on_startup.append(on_startup)
    app.on_shutdown.append(on_shutdown)

    client_dir = os.path.join(os.path.dirname(__file__), "..", "client")
    client_dir = os.path.abspath(client_dir)

    async def index_handler(request):
        return web.FileResponse(os.path.join(client_dir, "index.html"))

    async def models_handler(request):
        """Return list of available Ollama models."""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{OLLAMA_URL}/api/tags",
                    timeout=aiohttp.ClientTimeout(total=5),
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        models = [m["name"] for m in data.get("models", [])]
                        return web.json_response({"models": models})
        except Exception as e:
            logger.warning(f"Failed to fetch Ollama models: {e}")

        # Fallback: return default model
        return web.json_response({"models": [OLLAMA_MODEL]})

    # Disable browser cache for dev (so JS/CSS changes apply immediately)
    @web.middleware
    async def no_cache_middleware(request, handler):
        response = await handler(request)
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return response
    app.middlewares.append(no_cache_middleware)

    # Routes
    app.router.add_get("/ws", network.websocket_handler)
    app.router.add_get("/api/models", models_handler)
    app.router.add_get("/", index_handler)
    app.router.add_static("/", client_dir)

    return app


if __name__ == "__main__":
    app = create_app()
    print(f"=== Voxel Foundry Server ===")
    print(f"Server starting on http://localhost:{PORT}")
    print(f"Players can connect by opening http://localhost:{PORT} in their browser")
    if BOT_ENABLED:
        if AI_PROVIDER == "openai":
            print(f"Bot companion enabled (OpenAI {OPENAI_MODEL})")
        else:
            print(f"Bot companion enabled (Ollama {OLLAMA_MODEL})")
    print()
    loop = asyncio.new_event_loop()
    loop.set_exception_handler(_ignore_connection_reset)
    web.run_app(app, host=HOST, port=PORT, print=None, loop=loop)
