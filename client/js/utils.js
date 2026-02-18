import { CHUNK_WIDTH, CHUNK_DEPTH, CHUNK_HEIGHT } from './constants.js';

export function worldToChunk(wx, wz) {
    const cx = Math.floor(wx / CHUNK_WIDTH);
    const cz = Math.floor(wz / CHUNK_DEPTH);
    const lx = wx - cx * CHUNK_WIDTH;
    const lz = wz - cz * CHUNK_DEPTH;
    return { cx, cz, lx, lz };
}

export function chunkKey(cx, cz) {
    return `${cx},${cz}`;
}

export function parseChunkKey(key) {
    const [cx, cz] = key.split(',').map(Number);
    return { cx, cz };
}

export function blockIndex(x, y, z) {
    return x + z * CHUNK_WIDTH + y * CHUNK_WIDTH * CHUNK_DEPTH;
}
