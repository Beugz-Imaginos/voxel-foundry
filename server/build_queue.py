"""Fair, shared AI construction queue with preview and conflict-safe undo."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
import zlib
from collections import deque
from dataclasses import dataclass, field

from server.build_library import (
    BuildDesign,
    architectural_brief,
    create_build_design,
    describe_design,
)
from server.config import (
    BOT_MAX_BLOCKS_PER_JOB,
    BOT_PREVIEW_TTL,
    BOT_UNDO_TTL,
    CHUNK_HEIGHT,
    WORLD_COORD_LIMIT,
    PLACEABLE_BLOCK_IDS,
)

logger = logging.getLogger("build_queue")


@dataclass
class BuildJob:
    id: str
    requester_id: str
    requester_name: str
    prompt: str
    origin: tuple[int, int, int]
    status: str = "queued"
    blocks: list[tuple[int, int, int, int]] = field(default_factory=list)
    changes: list[tuple[int, int, int, int, int, int]] = field(default_factory=list)
    decision: str | None = None
    revision_prompt: str = ""
    decision_event: asyncio.Event = field(default_factory=asyncio.Event)
    cancel_requested: bool = False
    created_at: float = field(default_factory=time.time)
    completed_at: float | None = None
    undone: bool = False
    archetype: str = "custom"
    design_title: str = "Création arcanique"
    biome: int = 0
    biome_name: str = "Prairies d'Aube"
    design_source: str = "library"

    def summary(self):
        return {
            "job_id": self.id,
            "owner_id": self.requester_id,
            "owner_name": self.requester_name,
            "prompt": self.prompt,
            "status": self.status,
            "blocks": len(self.blocks),
            "archetype": self.archetype,
            "design_title": self.design_title,
            "biome": self.biome,
            "biome_name": self.biome_name,
            "design_source": self.design_source,
        }


class BuildQueue:
    """One global worker; at most two open requests per human player."""

    def __init__(self, world, storage, network_module, bot_companion=None):
        self.world = world
        self.storage = storage
        self.network = network_module
        self.bot = bot_companion
        self.jobs: dict[str, BuildJob] = {}
        self.pending: deque[str] = deque()
        self.active_id: str | None = None
        self._wake = asyncio.Event()
        self._task = None
        self._running = False

    async def start(self):
        if self._running:
            return
        self._restore_history()
        self._running = True
        self._task = asyncio.create_task(self._worker(), name="build-queue")

    async def stop(self):
        self._running = False
        self._wake.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def request(self, player, prompt, origin):
        prompt = " ".join(str(prompt).split())[:240]
        if len(prompt) < 3:
            await self._error(player, "Décris ce que le compagnon doit construire.")
            return None
        open_jobs = sum(
            1 for job in self.jobs.values()
            if job.requester_id == player.id
            and job.status not in {"completed", "cancelled", "failed", "undone"}
        )
        if open_jobs >= 2:
            await self._error(player, "Tu as déjà une construction active et une en attente.")
            return None
        job = BuildJob(
            id=uuid.uuid4().hex[:10],
            requester_id=player.id,
            requester_name=player.name,
            prompt=prompt,
            origin=tuple(int(v) for v in origin),
        )
        self.jobs[job.id] = job
        self.pending.append(job.id)
        self._persist(job)
        self._wake.set()
        await self._broadcast_state()
        await self.network.send_to(player, {
            "type": "chat_message",
            "name": "[Compagnon]",
            "message": f"Projet ajouté à la file : {prompt}",
        })
        return job

    async def decide(self, player, job_id, action, prompt=""):
        job = self.jobs.get(str(job_id))
        if not job or job.requester_id != player.id:
            await self._error(player, "Ce projet ne t'appartient pas.")
            return
        if job.status != "preview":
            await self._error(player, "Ce projet n'attend pas de décision.")
            return
        if action not in {"confirm", "revise", "cancel"}:
            return
        if action == "revise":
            revised = " ".join(str(prompt).split())[:240]
            if len(revised) < 3:
                await self._error(player, "Indique la modification souhaitée dans le chat.")
                return
            job.revision_prompt = revised
        job.decision = action
        job.decision_event.set()

    async def cancel(self, player, job_id):
        job = self.jobs.get(str(job_id))
        if not job or job.requester_id != player.id:
            return
        if job.status == "queued":
            try:
                self.pending.remove(job.id)
            except ValueError:
                pass
            job.status = "cancelled"
            self._persist(job)
            await self._broadcast_state()
        elif job.status == "preview":
            await self.decide(player, job.id, "cancel")
        elif job.status == "building":
            job.cancel_requested = True

    async def undo(self, player, job_id=None):
        candidates = [
            job for job in self.jobs.values()
            if (job.requester_id == player.id or job.requester_name.casefold() == player.name.casefold())
            and job.status == "completed" and not job.undone
            and job.completed_at and time.time() - job.completed_at <= BOT_UNDO_TTL
        ]
        if job_id:
            candidates = [job for job in candidates if job.id == str(job_id)]
        if not candidates:
            await self._error(player, "Aucune construction récente ne peut être annulée.")
            return
        job = max(candidates, key=lambda item: item.completed_at or 0)
        job.status = "undoing"
        await self._broadcast_state()
        reverted = 0
        batch = []
        for x, y, z, old_type, old_meta, placed_type in reversed(job.changes):
            # Do not overwrite edits made after the companion's construction.
            if self.world.get_block(x, y, z) != placed_type:
                continue
            self.world.set_block(x, y, z, old_type)
            self.world.set_metadata(x, y, z, old_meta)
            batch.append({"x": x, "y": y, "z": z, "block_type": old_type})
            reverted += 1
            if len(batch) >= 96:
                await self.network.broadcast({"type": "block_updates_batch", "updates": batch})
                batch = []
                await asyncio.sleep(0)
        if batch:
            await self.network.broadcast({"type": "block_updates_batch", "updates": batch})
        job.undone = True
        job.status = "undone"
        self._persist(job)
        await self._broadcast_state()
        await self.network.broadcast({
            "type": "chat_message", "name": "[Compagnon]",
            "message": f"Annulation terminée : {reverted} blocs restaurés pour {job.requester_name}.",
        })

    async def _worker(self):
        while self._running:
            if not self.pending:
                self._wake.clear()
                await self._wake.wait()
                continue
            job = self.jobs.get(self.pending.popleft())
            if not job or job.status != "queued":
                continue
            self.active_id = job.id
            try:
                await self._process(job)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Build job %s failed", job.id)
                job.status = "failed"
                self._persist(job)
            finally:
                self.active_id = None
                await self._broadcast_state()

    async def _process(self, job):
        while True:
            job.status = "planning"
            self._persist(job)
            await self._broadcast_state()
            design = await self._generate(job.prompt, job.origin)
            job.archetype = design.archetype
            job.design_title = design.title
            job.biome = design.biome
            job.biome_name = design.biome_name
            job.design_source = design.source
            job.blocks = self._absolute_plan(design.blocks, job.origin)
            if not job.blocks:
                job.status = "failed"
                self._persist(job)
                await self.network.broadcast({
                    "type": "chat_message", "name": "[Compagnon]",
                    "message": f"Je n'ai pas réussi à préparer « {job.prompt} ». Réessaie avec plus de détails.",
                })
                return

            job.status = "preview"
            job.decision = None
            job.decision_event.clear()
            self._persist(job)
            await self._broadcast_state()
            await self.network.broadcast({
                "type": "bot_preview",
                "job_id": job.id,
                "owner_id": job.requester_id,
                "owner_name": job.requester_name,
                "prompt": job.prompt,
                "blocks": job.blocks,
                "archetype": job.archetype,
                "design_title": job.design_title,
                "biome": job.biome,
                "biome_name": job.biome_name,
                "expires_in": BOT_PREVIEW_TTL,
            })
            try:
                await asyncio.wait_for(job.decision_event.wait(), timeout=BOT_PREVIEW_TTL)
            except asyncio.TimeoutError:
                job.decision = "cancel"

            if job.decision == "revise":
                job.prompt = f"{job.prompt}. Modification demandée : {job.revision_prompt}"
                job.revision_prompt = ""
                await self.network.broadcast({
                    "type": "bot_preview_clear", "job_id": job.id, "reason": "revise",
                })
                continue
            if job.decision != "confirm":
                job.status = "cancelled"
                self._persist(job)
                await self.network.broadcast({
                    "type": "bot_preview_clear", "job_id": job.id, "reason": "cancel",
                })
                return
            break

        await self.network.broadcast({
            "type": "bot_preview_clear", "job_id": job.id, "reason": "confirm",
        })
        await self._apply(job)

    async def _apply(self, job):
        job.status = "building"
        job.changes = []
        total = len(job.blocks)
        self._persist(job)
        await self._broadcast_state()
        batch = []
        for index, (x, y, z, block_type) in enumerate(job.blocks, start=1):
            if job.cancel_requested:
                job.status = "cancelled"
                break
            old_type = self.world.get_block(x, y, z)
            old_meta = self.world.get_metadata(x, y, z)
            if old_type != block_type or old_meta != 0:
                job.changes.append((x, y, z, old_type, old_meta, block_type))
                self.world.set_block(x, y, z, block_type)
                self.world.set_metadata(x, y, z, 0)
                batch.append({"x": x, "y": y, "z": z, "block_type": block_type})
            if len(batch) >= 64 or index == total:
                if batch:
                    await self.network.broadcast({"type": "block_updates_batch", "updates": batch})
                    batch = []
                await self.network.broadcast({
                    "type": "bot_job_progress", "job_id": job.id,
                    "placed": index, "total": total,
                })
                await asyncio.sleep(0.04)
        else:
            job.status = "completed"
            job.completed_at = time.time()
        self._persist(job)
        await self._broadcast_state()
        message = (
            f"Construction terminée pour {job.requester_name} : {job.prompt}. "
            "Tu peux l'annuler pendant 10 minutes avec /undo."
            if job.status == "completed" else
            f"Construction interrompue pour {job.requester_name}."
        )
        await self.network.broadcast({"type": "chat_message", "name": "[Compagnon]", "message": message})

    async def _generate(self, prompt, origin):
        get_biome = getattr(self.world, "get_biome", None)
        biome = get_biome(origin[0], origin[2]) if callable(get_biome) else 0
        archetype, title, biome_name = describe_design(prompt, biome)
        brain = getattr(self.bot, "brain", None)
        if brain is not None:
            blocks = await brain.generate_creative_blocks(architectural_brief(prompt, biome))
            if blocks:
                return BuildDesign(
                    archetype, title, biome, biome_name,
                    blocks[:BOT_MAX_BLOCKS_PER_JOB], source="llm",
                )
        return create_build_design(prompt, biome)

    def _absolute_plan(self, relative, origin):
        ox, oy, oz = origin
        seen = {}
        for dx, dy, dz, block_type in relative[:BOT_MAX_BLOCKS_PER_JOB]:
            x, y, z = ox + int(dx), oy + int(dy), oz + int(dz)
            block_type = int(block_type)
            if not (0 <= y < CHUNK_HEIGHT):
                continue
            if max(abs(x), abs(z)) > WORLD_COORD_LIMIT:
                continue
            if block_type not in PLACEABLE_BLOCK_IDS or block_type == 6:
                continue
            seen[(x, y, z)] = block_type
        return [(x, y, z, block_type) for (x, y, z), block_type in seen.items()]

    async def _broadcast_state(self):
        active = self.jobs.get(self.active_id) if self.active_id else None
        queued = [self.jobs[job_id].summary() for job_id in self.pending if job_id in self.jobs]
        await self.network.broadcast({
            "type": "bot_queue_update",
            "active": active.summary() if active else None,
            "queued": queued,
        })

    async def send_state_to(self, player):
        active = self.jobs.get(self.active_id) if self.active_id else None
        queued = [self.jobs[job_id].summary() for job_id in self.pending if job_id in self.jobs]
        await self.network.send_to(player, {
            "type": "bot_queue_update",
            "active": active.summary() if active else None,
            "queued": queued,
        })
        if active and active.status == "preview" and active.blocks:
            await self.network.send_to(player, {
                "type": "bot_preview", "job_id": active.id,
                "owner_id": active.requester_id, "owner_name": active.requester_name,
                "prompt": active.prompt, "blocks": active.blocks,
                "archetype": active.archetype, "design_title": active.design_title,
                "biome": active.biome, "biome_name": active.biome_name,
                "expires_in": BOT_PREVIEW_TTL,
            })

    async def _error(self, player, message):
        await self.network.send_to(player, {"type": "error", "code": "build_queue", "message": message})

    def _persist(self, job):
        if not self.storage:
            return
        changes_blob = None
        if job.changes:
            changes_blob = zlib.compress(json.dumps(job.changes).encode("utf-8"), 6)
        self.storage.save_build_job({
            "id": job.id,
            "requester_session": job.requester_id,
            "requester_name": job.requester_name,
            "prompt": job.prompt,
            "status": job.status,
            "plan_json": json.dumps(job.blocks, separators=(",", ":")),
            "changes_blob": changes_blob,
            "created_at": int(job.created_at),
            "updated_at": int(time.time()),
            "undo_deadline": int(job.completed_at + BOT_UNDO_TTL) if job.completed_at else None,
        })

    def _restore_history(self):
        """Restore recent completed jobs so /undo survives a server restart."""
        if not self.storage:
            return
        for record in self.storage.load_undoable_build_jobs():
            try:
                blocks = json.loads(record.get("plan_json") or "[]")
                changes = json.loads(zlib.decompress(record["changes_blob"]).decode("utf-8"))
                completed_at = float(record["undo_deadline"] - BOT_UNDO_TTL)
                job = BuildJob(
                    id=record["id"], requester_id=record["requester_session"],
                    requester_name=record["requester_name"], prompt=record["prompt"],
                    origin=(0, 0, 0), status="completed", blocks=[tuple(item) for item in blocks],
                    changes=[tuple(item) for item in changes],
                    created_at=float(record["created_at"]), completed_at=completed_at,
                )
                self.jobs[job.id] = job
            except (TypeError, ValueError, json.JSONDecodeError, zlib.error):
                logger.warning("Could not restore build job %s", record.get("id"))
