/**
 * Client-side chunk storage.
 */

import { CHUNK_WIDTH, CHUNK_DEPTH, CHUNK_HEIGHT, BLOCK_AIR, META_DIAMOND_DAMAGE_SHIFT, META_DIAMOND_DAMAGE_MASK } from './constants.js';
import { chunkKey, blockIndex } from './utils.js';

// 289 chunks are required by the optional 8-chunk "epic" view. Keep enough
// headroom for one movement ring without retaining an entire travelled world.
const MAX_CHUNK_CACHE = 384;

class ClientWorld {
    constructor() {
        this.chunks = new Map(); // "cx,cz" -> { cx, cz, blocks: Uint8Array, metadata: Uint8Array, lastAccess: number }
    }

    loadChunk(cx, cz, blocksBase64, metadataBase64) {
        const binary = atob(blocksBase64);
        const blocks = new Uint8Array(binary.length);
        for (let i = 0; i < binary.length; i++) {
            blocks[i] = binary.charCodeAt(i);
        }
        let metadata;
        if (metadataBase64) {
            const metaBin = atob(metadataBase64);
            metadata = new Uint8Array(metaBin.length);
            for (let i = 0; i < metaBin.length; i++) {
                metadata[i] = metaBin.charCodeAt(i);
            }
        } else {
            metadata = new Uint8Array(blocks.length);
        }
        this.chunks.set(chunkKey(cx, cz), {
            cx, cz, blocks, metadata,
            biomes: new Uint8Array(CHUNK_WIDTH * CHUNK_DEPTH),
            lastAccess: performance.now(),
        });
        this._evictOldest();
    }

    loadChunkBytes(cx, cz, blocks, metadata, biomes = null) {
        this.chunks.set(chunkKey(cx, cz), {
            cx,
            cz,
            blocks: new Uint8Array(blocks),
            metadata: new Uint8Array(metadata),
            biomes: biomes ? new Uint8Array(biomes) : new Uint8Array(CHUNK_WIDTH * CHUNK_DEPTH),
            lastAccess: performance.now(),
        });
        this._evictOldest();
    }

    getBiome(wx, wz) {
        const cx = Math.floor(wx / CHUNK_WIDTH);
        const cz = Math.floor(wz / CHUNK_DEPTH);
        const chunk = this.chunks.get(chunkKey(cx, cz));
        if (!chunk?.biomes) return 0;
        const lx = wx - cx * CHUNK_WIDTH;
        const lz = wz - cz * CHUNK_DEPTH;
        if (lx < 0 || lx >= CHUNK_WIDTH || lz < 0 || lz >= CHUNK_DEPTH) return 0;
        return chunk.biomes[lx + lz * CHUNK_WIDTH];
    }

    unloadChunk(cx, cz) {
        // Keep chunk data in cache — don't delete
        // Data stays for fast reload when player returns
    }

    _evictOldest() {
        if (this.chunks.size <= MAX_CHUNK_CACHE) return;
        let oldestKey = null;
        let oldestTime = Infinity;
        for (const [k, chunk] of this.chunks.entries()) {
            if (chunk.lastAccess < oldestTime) {
                oldestTime = chunk.lastAccess;
                oldestKey = k;
            }
        }
        if (oldestKey) this.chunks.delete(oldestKey);
    }

    touchChunk(cx, cz) {
        const chunk = this.chunks.get(chunkKey(cx, cz));
        if (chunk) chunk.lastAccess = performance.now();
    }

    getBlock(wx, wy, wz) {
        if (wy < 0 || wy >= CHUNK_HEIGHT) return BLOCK_AIR;
        const cx = Math.floor(wx / CHUNK_WIDTH);
        const cz = Math.floor(wz / CHUNK_DEPTH);
        const chunk = this.chunks.get(chunkKey(cx, cz));
        if (!chunk) return BLOCK_AIR;
        const lx = wx - cx * CHUNK_WIDTH;
        const lz = wz - cz * CHUNK_DEPTH;
        if (lx < 0 || lx >= CHUNK_WIDTH || lz < 0 || lz >= CHUNK_DEPTH) return BLOCK_AIR;
        return chunk.blocks[blockIndex(lx, wy, lz)];
    }

    setBlock(wx, wy, wz, blockType) {
        if (wy < 0 || wy >= CHUNK_HEIGHT) return;
        const cx = Math.floor(wx / CHUNK_WIDTH);
        const cz = Math.floor(wz / CHUNK_DEPTH);
        const chunk = this.chunks.get(chunkKey(cx, cz));
        if (!chunk) return;
        const lx = wx - cx * CHUNK_WIDTH;
        const lz = wz - cz * CHUNK_DEPTH;
        if (lx >= 0 && lx < CHUNK_WIDTH && lz >= 0 && lz < CHUNK_DEPTH) {
            chunk.blocks[blockIndex(lx, wy, lz)] = blockType;
        }
    }

    getWaterLevel(wx, wy, wz) {
        if (wy < 0 || wy >= CHUNK_HEIGHT) return 0;
        const cx = Math.floor(wx / CHUNK_WIDTH);
        const cz = Math.floor(wz / CHUNK_DEPTH);
        const chunk = this.chunks.get(chunkKey(cx, cz));
        if (!chunk) return 0;
        const lx = wx - cx * CHUNK_WIDTH;
        const lz = wz - cz * CHUNK_DEPTH;
        if (lx < 0 || lx >= CHUNK_WIDTH || lz < 0 || lz >= CHUNK_DEPTH) return 0;
        return chunk.metadata[blockIndex(lx, wy, lz)] & 0x07;
    }

    setWaterData(wx, wy, wz, blockType, level) {
        if (wy < 0 || wy >= CHUNK_HEIGHT) return;
        const cx = Math.floor(wx / CHUNK_WIDTH);
        const cz = Math.floor(wz / CHUNK_DEPTH);
        const chunk = this.chunks.get(chunkKey(cx, cz));
        if (!chunk) return;
        const lx = wx - cx * CHUNK_WIDTH;
        const lz = wz - cz * CHUNK_DEPTH;
        if (lx >= 0 && lx < CHUNK_WIDTH && lz >= 0 && lz < CHUNK_DEPTH) {
            const idx = blockIndex(lx, wy, lz);
            chunk.blocks[idx] = blockType;
            chunk.metadata[idx] = level;
        }
    }

    isWaterSource(wx, wy, wz) {
        if (wy < 0 || wy >= CHUNK_HEIGHT) return false;
        const cx = Math.floor(wx / CHUNK_WIDTH);
        const cz = Math.floor(wz / CHUNK_DEPTH);
        const chunk = this.chunks.get(chunkKey(cx, cz));
        if (!chunk) return false;
        const lx = wx - cx * CHUNK_WIDTH;
        const lz = wz - cz * CHUNK_DEPTH;
        if (lx < 0 || lx >= CHUNK_WIDTH || lz < 0 || lz >= CHUNK_DEPTH) return false;
        return (chunk.metadata[blockIndex(lx, wy, lz)] & 0x08) !== 0;
    }

    hasBloodStain(wx, wy, wz) {
        if (wy < 0 || wy >= CHUNK_HEIGHT) return false;
        const cx = Math.floor(wx / CHUNK_WIDTH);
        const cz = Math.floor(wz / CHUNK_DEPTH);
        const chunk = this.chunks.get(chunkKey(cx, cz));
        if (!chunk) return false;
        const lx = wx - cx * CHUNK_WIDTH;
        const lz = wz - cz * CHUNK_DEPTH;
        if (lx < 0 || lx >= CHUNK_WIDTH || lz < 0 || lz >= CHUNK_DEPTH) return false;
        return (chunk.metadata[blockIndex(lx, wy, lz)] & 0x10) !== 0;
    }

    setBloodStain(wx, wy, wz) {
        if (wy < 0 || wy >= CHUNK_HEIGHT) return;
        const cx = Math.floor(wx / CHUNK_WIDTH);
        const cz = Math.floor(wz / CHUNK_DEPTH);
        const chunk = this.chunks.get(chunkKey(cx, cz));
        if (!chunk) return;
        const lx = wx - cx * CHUNK_WIDTH;
        const lz = wz - cz * CHUNK_DEPTH;
        if (lx >= 0 && lx < CHUNK_WIDTH && lz >= 0 && lz < CHUNK_DEPTH) {
            const idx = blockIndex(lx, wy, lz);
            chunk.metadata[idx] = chunk.metadata[idx] | 0x10;
        }
    }

    hasChunk(cx, cz) {
        return this.chunks.has(chunkKey(cx, cz));
    }

    getDiamondDamage(wx, wy, wz) {
        if (wy < 0 || wy >= CHUNK_HEIGHT) return 0;
        const cx = Math.floor(wx / CHUNK_WIDTH);
        const cz = Math.floor(wz / CHUNK_DEPTH);
        const chunk = this.chunks.get(chunkKey(cx, cz));
        if (!chunk) return 0;
        const lx = wx - cx * CHUNK_WIDTH;
        const lz = wz - cz * CHUNK_DEPTH;
        if (lx < 0 || lx >= CHUNK_WIDTH || lz < 0 || lz >= CHUNK_DEPTH) return 0;
        return (chunk.metadata[blockIndex(lx, wy, lz)] & META_DIAMOND_DAMAGE_MASK) >> META_DIAMOND_DAMAGE_SHIFT;
    }

    setDiamondDamage(wx, wy, wz, level) {
        if (wy < 0 || wy >= CHUNK_HEIGHT) return;
        const cx = Math.floor(wx / CHUNK_WIDTH);
        const cz = Math.floor(wz / CHUNK_DEPTH);
        const chunk = this.chunks.get(chunkKey(cx, cz));
        if (!chunk) return;
        const lx = wx - cx * CHUNK_WIDTH;
        const lz = wz - cz * CHUNK_DEPTH;
        if (lx >= 0 && lx < CHUNK_WIDTH && lz >= 0 && lz < CHUNK_DEPTH) {
            const idx = blockIndex(lx, wy, lz);
            chunk.metadata[idx] = (chunk.metadata[idx] & ~META_DIAMOND_DAMAGE_MASK) | ((level & 0x7) << META_DIAMOND_DAMAGE_SHIFT);
        }
    }
}

export const clientWorld = new ClientWorld();
