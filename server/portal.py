"""Portal system: server-side portal management, validation, and teleportation."""

import math
import time
import logging
import uuid

from server.config import (
    BLOCK_AIR, BLOCK_WATER, CHUNK_HEIGHT,
    PORTAL_COOLDOWN, PORTAL_WIDTH, PORTAL_HEIGHT,
)

logger = logging.getLogger("portal")


class Portal:
    """A single portal attached to a surface."""

    def __init__(self, portal_id, owner_id, color, x, y, z, normal, right_axis, up_axis, blocks):
        self.id = portal_id
        self.owner_id = owner_id
        self.color = color  # 'blue' or 'orange'
        # Center of the portal (world coordinates, center of the 2x3 rectangle)
        self.x = x
        self.y = y
        self.z = z
        # Orientation axes (unit vectors as tuples)
        self.normal = normal      # (nx, ny, nz) — points outward from surface
        self.right_axis = right_axis  # (rx, ry, rz) — local right (width direction)
        self.up_axis = up_axis    # (ux, uy, uz) — local up (height direction)
        # List of (bx, by, bz) block positions the portal is attached to
        self.blocks = blocks
        self.created_at = time.monotonic()

    def to_dict(self):
        return {
            "id": self.id,
            "owner_id": self.owner_id,
            "color": self.color,
            "x": self.x, "y": self.y, "z": self.z,
            "normal": list(self.normal),
            "right_axis": list(self.right_axis),
            "up_axis": list(self.up_axis),
            "blocks": self.blocks,
        }


class PortalManager:
    """Manages all portals, handles placement validation and teleportation."""

    def __init__(self, world, network_module):
        self.world = world
        self.network = network_module
        # owner_id -> { 'blue': Portal, 'orange': Portal }
        self.player_portals = {}
        # Teleportation cooldowns: entity_key -> timestamp
        self._tp_cooldowns = {}

    def get_all_portals(self):
        """Return list of all active portals."""
        result = []
        for owner_id, portals in self.player_portals.items():
            for color, portal in portals.items():
                if portal is not None:
                    result.append(portal)
        return result

    def get_portal_pair(self, owner_id):
        """Return (blue, orange) portal pair for a player, or (None, None)."""
        portals = self.player_portals.get(owner_id, {})
        return portals.get('blue'), portals.get('orange')

    def remove_player_portals(self, owner_id):
        """Remove all portals belonging to a player."""
        removed = []
        portals = self.player_portals.pop(owner_id, {})
        for color, portal in portals.items():
            if portal is not None:
                removed.append(portal.id)
        return removed

    async def try_place_portal(self, owner_id, color, hit_x, hit_y, hit_z,
                                normal, yaw, pitch):
        """
        Attempt to place a portal at the given hit position + normal.
        Tries multiple offsets along the up axis to find a valid placement.
        Returns (success, portal_or_None, error_msg).
        """
        nx, ny, nz = normal

        # Only allow wall (upright) or floor (flat) portals — no ceiling
        if ny < -0.5:
            return False, None, "ceiling not allowed"

        # Derive right and up axes from the normal
        right_axis, up_axis = self._derive_axes(normal, yaw)

        # Shift order depends on portal orientation:
        # - Wall portals (vertical): prefer starting from hit block upward
        #   shift=1 puts bottom row at hit_y, extending up into air
        # - Floor: prefer centered on hit point
        is_wall = abs(ny) < 0.9
        if is_wall:
            shifts = [1, 0, 2, -1, 3, -2]
        else:
            shifts = [0, 1, -1, 2, -2]

        blocks = None
        for shift in shifts:
            candidate = self._compute_portal_blocks(
                hit_x, hit_y, hit_z, right_axis, up_axis, shift
            )
            if candidate and len(candidate) == PORTAL_WIDTH * PORTAL_HEIGHT:
                if self._validate_portal_blocks(candidate, normal):
                    blocks = candidate
                    break

        if blocks is None:
            return False, None, "blocked"

        # Compute portal center in world space
        cx = sum(b[0] for b in blocks) / len(blocks) + 0.5
        cy = sum(b[1] for b in blocks) / len(blocks) + 0.5
        cz = sum(b[2] for b in blocks) / len(blocks) + 0.5

        # Offset center to be on the surface (half a block toward the normal)
        cx += nx * 0.5
        cy += ny * 0.5
        cz += nz * 0.5

        # Remove previous portal of same color for this player
        if owner_id not in self.player_portals:
            self.player_portals[owner_id] = {}

        old_portal = self.player_portals[owner_id].get(color)
        if old_portal is not None:
            # Broadcast removal
            await self.network.broadcast({
                "type": "portal_removed",
                "id": old_portal.id,
                "owner_id": owner_id,
                "color": color,
            })

        # Create new portal
        portal_id = str(uuid.uuid4())[:8]
        portal = Portal(
            portal_id, owner_id, color,
            cx, cy, cz,
            tuple(normal), tuple(right_axis), tuple(up_axis),
            blocks,
        )
        self.player_portals[owner_id][color] = portal

        # Broadcast creation
        await self.network.broadcast({
            "type": "portal_created",
            **portal.to_dict(),
        })

        # Clear blocks in front and behind portal (2 rows each direction)
        # to allow free movement through the portal
        nx_i = int(round(nx))
        ny_i = int(round(ny))
        nz_i = int(round(nz))
        cleared_blocks = []
        for bx, by, bz in blocks:
            for d in range(-2, 3):  # -2, -1, 0, 1, 2
                cx2 = bx + nx_i * d
                cy2 = by + ny_i * d
                cz2 = bz + nz_i * d
                if cy2 < 1 or cy2 >= CHUNK_HEIGHT:
                    continue
                block = self.world.get_block(cx2, cy2, cz2)
                if block != BLOCK_AIR and block != BLOCK_WATER:
                    self.world.set_block(cx2, cy2, cz2, BLOCK_AIR)
                    self.world.set_metadata(cx2, cy2, cz2, 0)
                    cleared_blocks.append((cx2, cy2, cz2))

        if cleared_blocks:
            await self.network.broadcast({
                "type": "block_updates_batch",
                "updates": [{"x": x, "y": y, "z": z,
                             "block_type": BLOCK_AIR, "water_level": 0}
                            for x, y, z in cleared_blocks],
            })
            water_sim = getattr(self.network, 'water_simulator', None)
            if water_sim:
                for x, y, z in cleared_blocks:
                    water_sim.mark_dirty(x, y, z)

        logger.info(f"Portal {color} placed by {owner_id} at ({cx:.1f}, {cy:.1f}, {cz:.1f})")
        return True, portal, None

    def _derive_axes(self, normal, yaw):
        """Derive right and up axes from a surface normal."""
        nx, ny, nz = normal

        if abs(ny) > 0.9:
            # Horizontal surface (floor/ceiling): use yaw for orientation
            forward_x = -math.sin(yaw)
            forward_z = -math.cos(yaw)
            # Right axis
            right = (forward_z, 0, -forward_x)  # cross(forward, up)
            # For floor (ny=1): up is along forward direction
            if ny > 0:
                up = (forward_x, 0, forward_z)
            else:
                up = (-forward_x, 0, -forward_z)
        else:
            # Vertical surface: right is perpendicular to normal in XZ plane
            # up is always world Y
            up = (0, 1, 0)
            # right = cross(up, normal)
            right = (nz, 0, -nx)
            length = math.sqrt(right[0] ** 2 + right[2] ** 2)
            if length > 0.001:
                right = (right[0] / length, 0, right[2] / length)
            else:
                right = (1, 0, 0)

        return right, up

    def _compute_portal_blocks(self, hit_x, hit_y, hit_z, right_axis, up_axis, shift=0):
        """Compute the PORTAL_WIDTH x PORTAL_HEIGHT block positions.
        
        shift: offset along the up axis (integer). 0 = centered on hit block,
               negative = shift toward negative up direction.
        """
        rx, ry, rz = right_axis
        ux, uy, uz = up_axis
        blocks = []

        for u in range(PORTAL_HEIGHT):
            for r in range(PORTAL_WIDTH):
                # Offset from hit: center the rectangle, plus shift
                ro = r - (PORTAL_WIDTH - 1) / 2.0
                uo = u - (PORTAL_HEIGHT - 1) / 2.0 + shift
                bx = int(math.floor(hit_x + rx * ro + ux * uo))
                by = int(math.floor(hit_y + ry * ro + uy * uo))
                bz = int(math.floor(hit_z + rz * ro + uz * uo))
                blocks.append((bx, by, bz))

        return blocks

    def _validate_portal_blocks(self, blocks, normal):
        """Validate portal placement.
        
        Rules (relaxed for natural terrain):
        - All blocks must be within world height
        - No water blocks behind portal
        - At least PORTAL_WIDTH blocks behind must be solid (portal attaches to surface)
        - At least PORTAL_WIDTH blocks in front must be clear (portal is accessible)
        """
        nx, ny, nz = normal
        solid_behind = 0
        clear_front = 0

        for bx, by, bz in blocks:
            # Must be within world height
            if by < 0 or by >= CHUNK_HEIGHT:
                return False

            block_type = self.world.get_block(bx, by, bz)

            # No water behind portal
            if block_type == BLOCK_WATER:
                return False

            # Count solid backing blocks
            if block_type != BLOCK_AIR:
                solid_behind += 1

            # Check space in front
            front_x = bx + int(round(nx))
            front_y = by + int(round(ny))
            front_z = bz + int(round(nz))
            if front_y < 0 or front_y >= CHUNK_HEIGHT:
                # Above/below world = considered clear
                clear_front += 1
                continue
            front_block = self.world.get_block(front_x, front_y, front_z)
            if front_block == BLOCK_AIR or front_block == BLOCK_WATER:
                clear_front += 1

        # Need enough solid blocks behind AND enough clear space in front
        return solid_behind >= PORTAL_WIDTH and clear_front >= PORTAL_WIDTH

    async def check_teleportation(self, entity_key, prev_pos, now_pos, velocity,
                                    radius=0.3, yaw=None, pitch=None):
        """
        Check if an entity has crossed any portal.
        Returns (teleported, new_pos, new_vel, new_yaw, new_pitch)
        or (False, None, None, None, None).
        
        entity_key: unique key for cooldown (e.g., 'player:id' or 'proj:id')
        prev_pos: (x, y, z) previous position
        now_pos: (x, y, z) current position
        velocity: (vx, vy, vz) current velocity
        radius: entity radius for offset
        yaw: optional entity yaw (for view direction rotation)
        pitch: optional entity pitch
        """
        now = time.monotonic()

        # Cooldown check
        last_tp = self._tp_cooldowns.get(entity_key, 0)
        if now - last_tp < PORTAL_COOLDOWN:
            return False, None, None, None, None

        for owner_id, portals in self.player_portals.items():
            blue = portals.get('blue')
            orange = portals.get('orange')
            if blue is None or orange is None:
                continue

            # Check both portals
            for entry_portal, exit_portal in [(blue, orange), (orange, blue)]:
                hit = self._check_portal_crossing(
                    entry_portal, prev_pos, now_pos, radius
                )
                if hit:
                    new_pos, new_vel = self._transform_through_portal(
                        entry_portal, exit_portal, now_pos, velocity, radius
                    )
                    new_yaw, new_pitch = self._transform_view_direction(
                        entry_portal, exit_portal, yaw, pitch
                    )
                    self._tp_cooldowns[entity_key] = now
                    return True, new_pos, new_vel, new_yaw, new_pitch

        return False, None, None, None, None

    def _check_portal_crossing(self, portal, prev_pos, now_pos, radius):
        """Check if movement from prev_pos to now_pos crosses the portal plane within its bounds."""
        nx, ny, nz = portal.normal
        cx, cy, cz = portal.x, portal.y, portal.z

        # Signed distances from portal plane
        d_prev = ((prev_pos[0] - cx) * nx +
                   (prev_pos[1] - cy) * ny +
                   (prev_pos[2] - cz) * nz)
        d_now = ((now_pos[0] - cx) * nx +
                  (now_pos[1] - cy) * ny +
                  (now_pos[2] - cz) * nz)

        # Must cross from front (positive) toward/through the portal plane
        # d_prev > 0: was in front of the portal
        # d_now < d_prev: actually moved toward the portal
        # d_now <= 0.2: reached within 0.2 of the plane or crossed it
        if not (d_prev > 0 and d_now < d_prev and d_now <= 0.2):
            return False

        # Interpolate position at plane crossing
        total = d_prev - d_now
        if abs(total) < 0.001:
            t = 0.5
        else:
            t = d_prev / total
        t = max(0, min(1, t))

        cross_x = prev_pos[0] + (now_pos[0] - prev_pos[0]) * t
        cross_y = prev_pos[1] + (now_pos[1] - prev_pos[1]) * t
        cross_z = prev_pos[2] + (now_pos[2] - prev_pos[2]) * t

        # Project onto local 2D coordinates
        dx = cross_x - cx
        dy = cross_y - cy
        dz = cross_z - cz

        rx, ry, rz = portal.right_axis
        ux, uy, uz = portal.up_axis

        local_r = dx * rx + dy * ry + dz * rz
        local_u = dx * ux + dy * uy + dz * uz

        # Check if within portal rectangle bounds (generous margin for player body)
        half_w = PORTAL_WIDTH / 2.0 + 0.4
        half_h = PORTAL_HEIGHT / 2.0 + 0.3

        return abs(local_r) <= half_w and abs(local_u) <= half_h

    def _transform_through_portal(self, entry, exit_p, pos, velocity, radius):
        """
        Transform position and velocity from entry portal frame to exit portal frame.
        The entity exits from the front of the exit portal.
        """
        # Entry portal local frame
        e_nx, e_ny, e_nz = entry.normal
        e_rx, e_ry, e_rz = entry.right_axis
        e_ux, e_uy, e_uz = entry.up_axis

        # Exit portal local frame
        x_nx, x_ny, x_nz = exit_p.normal
        x_rx, x_ry, x_rz = exit_p.right_axis
        x_ux, x_uy, x_uz = exit_p.up_axis

        # Position relative to entry center
        dx = pos[0] - entry.x
        dy = pos[1] - entry.y
        dz = pos[2] - entry.z

        # Project onto entry local frame
        local_r = dx * e_rx + dy * e_ry + dz * e_rz
        local_u = dx * e_ux + dy * e_uy + dz * e_uz
        local_n = dx * e_nx + dy * e_ny + dz * e_nz

        # Invert normal component (come out the front of exit portal)
        local_n = -local_n

        # Reconstruct in exit frame
        new_x = exit_p.x + local_r * x_rx + local_u * x_ux + local_n * x_nx
        new_y = exit_p.y + local_r * x_ry + local_u * x_uy + local_n * x_ny
        new_z = exit_p.z + local_r * x_rz + local_u * x_uz + local_n * x_nz

        # Offset by radius along exit normal to prevent clipping
        offset = radius + 0.3
        new_x += x_nx * offset
        new_y += x_ny * offset
        new_z += x_nz * offset

        # Transform velocity
        vx, vy, vz = velocity
        v_local_r = vx * e_rx + vy * e_ry + vz * e_rz
        v_local_u = vx * e_ux + vy * e_uy + vz * e_uz
        v_local_n = vx * e_nx + vy * e_ny + vz * e_nz

        # Invert normal component
        v_local_n = -v_local_n

        # Reconstruct velocity in exit frame
        new_vx = v_local_r * x_rx + v_local_u * x_ux + v_local_n * x_nx
        new_vy = v_local_r * x_ry + v_local_u * x_uy + v_local_n * x_ny
        new_vz = v_local_r * x_rz + v_local_u * x_uz + v_local_n * x_nz

        return (new_x, new_y, new_z), (new_vx, new_vy, new_vz)

    def _transform_view_direction(self, entry, exit_p, yaw, pitch):
        """Transform player view direction (yaw/pitch) through portal.
        Returns (new_yaw, new_pitch). If yaw is None, returns (None, None)."""
        if yaw is None:
            return None, None
        if pitch is None:
            pitch = 0.0

        # Build forward vector from yaw/pitch
        fwd_x = -math.sin(yaw) * math.cos(pitch)
        fwd_y = math.sin(pitch)
        fwd_z = -math.cos(yaw) * math.cos(pitch)

        # Entry frame
        e_nx, e_ny, e_nz = entry.normal
        e_rx, e_ry, e_rz = entry.right_axis
        e_ux, e_uy, e_uz = entry.up_axis

        # Exit frame
        x_nx, x_ny, x_nz = exit_p.normal
        x_rx, x_ry, x_rz = exit_p.right_axis
        x_ux, x_uy, x_uz = exit_p.up_axis

        # Decompose into entry local frame
        local_r = fwd_x * e_rx + fwd_y * e_ry + fwd_z * e_rz
        local_u = fwd_x * e_ux + fwd_y * e_uy + fwd_z * e_uz
        local_n = fwd_x * e_nx + fwd_y * e_ny + fwd_z * e_nz

        # Flip normal (exit from front)
        local_n = -local_n

        # Reconstruct in exit frame
        new_fwd_x = local_r * x_rx + local_u * x_ux + local_n * x_nx
        new_fwd_y = local_r * x_ry + local_u * x_uy + local_n * x_ny
        new_fwd_z = local_r * x_rz + local_u * x_uz + local_n * x_nz

        # Compute new yaw and pitch
        horiz = math.sqrt(new_fwd_x * new_fwd_x + new_fwd_z * new_fwd_z)
        new_yaw = math.atan2(-new_fwd_x, -new_fwd_z)
        new_pitch = math.atan2(new_fwd_y, horiz) if horiz > 0.001 else pitch

        return new_yaw, new_pitch

    def cleanup_cooldowns(self):
        """Remove expired cooldown entries."""
        now = time.monotonic()
        expired = [k for k, t in self._tp_cooldowns.items() if now - t > 5.0]
        for k in expired:
            del self._tp_cooldowns[k]
