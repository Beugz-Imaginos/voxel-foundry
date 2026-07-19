/** WebSocket protocol v2: JSON events plus compressed VFC1 chunk frames. */

const PROTOCOL_VERSION = 2;
const CHUNK_VOLUME = 16 * 16 * 128;

const CRC_TABLE = (() => {
    const table = new Uint32Array(256);
    for (let n = 0; n < 256; n++) {
        let c = n;
        for (let k = 0; k < 8; k++) c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
        table[n] = c >>> 0;
    }
    return table;
})();

function crc32(bytes) {
    let crc = 0xFFFFFFFF;
    for (const byte of bytes) crc = CRC_TABLE[(crc ^ byte) & 0xFF] ^ (crc >>> 8);
    return (crc ^ 0xFFFFFFFF) >>> 0;
}

async function inflateZlib(bytes) {
    if (typeof DecompressionStream === 'undefined') {
        throw new Error('Ce navigateur ne supporte pas le streaming compressé. Utilise Chrome ou Edge à jour.');
    }
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate'));
    return new Uint8Array(await new Response(stream).arrayBuffer());
}

async function decodeChunkFrame(buffer) {
    const view = new DataView(buffer);
    if (view.byteLength < 16) throw new Error('Trame chunk incomplète');
    const magic = String.fromCharCode(...new Uint8Array(buffer, 0, 4));
    if (magic !== 'VFC1' && magic !== 'VFC2') throw new Error('Version de chunk inconnue');
    const cx = view.getInt32(4, true);
    const cz = view.getInt32(8, true);
    const expectedCrc = view.getUint32(12, true);
    const raw = await inflateZlib(new Uint8Array(buffer, 16));
    const expectedLength = magic === 'VFC2' ? CHUNK_VOLUME * 2 + 16 * 16 : CHUNK_VOLUME * 2;
    if (raw.length !== expectedLength) throw new Error('Taille de chunk invalide');
    if (crc32(raw) !== expectedCrc) throw new Error('Chunk corrompu pendant le transfert');
    return {
        cx,
        cz,
        blocks: raw.slice(0, CHUNK_VOLUME),
        metadata: raw.slice(CHUNK_VOLUME, CHUNK_VOLUME * 2),
        biomes: magic === 'VFC2'
            ? raw.slice(CHUNK_VOLUME * 2)
            : new Uint8Array(16 * 16),
    };
}

class Network {
    constructor() {
        this.ws = null;
        this.handlers = {};
        this.connected = false;
        this.intentionalClose = false;
        this.messageChain = Promise.resolve();
    }

    connect(playerName, accessCode = '', viewRadius = 6) {
        const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
        this.intentionalClose = false;
        this.ws = new WebSocket(`${protocol}//${location.host}/ws`);
        this.ws.binaryType = 'arraybuffer';

        this.ws.onopen = () => {
            this.connected = true;
            this._emit('connection_state', { state: 'connected' });
            this.send({
                type: 'join',
                name: playerName,
                access_code: accessCode,
                protocol_version: PROTOCOL_VERSION,
                view_radius: viewRadius,
            });
        };

        this.ws.onmessage = (event) => {
            // Preserve WebSocket ordering even though binary decompression is
            // asynchronous. This also prevents dozens of chunk decoders from
            // competing for the main thread at the same time.
            this.messageChain = this.messageChain.then(async () => {
                if (typeof event.data === 'string') {
                    const msg = JSON.parse(event.data);
                    this._emit(msg.type, msg);
                } else {
                    this._emit('chunk_binary', await decodeChunkFrame(event.data));
                }
            }).catch((error) => {
                console.error('Protocol error:', error);
                this._emit('protocol_error', { message: error.message });
            });
        };

        this.ws.onclose = () => {
            this.connected = false;
            this._emit('connection_state', {
                state: this.intentionalClose ? 'closed' : 'disconnected',
            });
        };

        this.ws.onerror = () => {
            this._emit('connection_state', { state: 'error' });
        };
    }

    disconnect() {
        this.intentionalClose = true;
        this.ws?.close();
    }

    on(type, callback) {
        this.handlers[type] = callback;
    }

    _emit(type, payload) {
        const handler = this.handlers[type];
        if (handler) handler(payload);
    }

    send(msg) {
        if (this.connected && this.ws?.readyState === WebSocket.OPEN) {
            this.ws.send(JSON.stringify(msg));
        }
    }

    sendMove(x, y, z, yaw, pitch, vx = 0, vy = 0, vz = 0) {
        this.send({ type: 'player_move', x, y, z, yaw, pitch, vx, vy, vz });
    }

    sendBlockBreak(x, y, z) {
        this.send({ type: 'block_break', x, y, z });
    }

    sendBlockPlace(x, y, z, blockType) {
        this.send({ type: 'block_place', x, y, z, block_type: blockType });
    }

    sendChat(message) { this.send({ type: 'chat', message }); }
    sendShoot(charge = 0) { this.send({ type: 'shoot', charge }); }
    sendPortalShoot(color) { this.send({ type: 'portal_shoot', color }); }
    sendModeSwitch(mode) { this.send({ type: 'mode_switch', mode }); }
    sendViewRadius(radius) { this.send({ type: 'view_radius', radius }); }
    sendCreatureInteract(id) { this.send({ type: 'creature_interact', id }); }
    sendRelicInspect(x, y, z) { this.send({ type: 'relic_inspect', x, y, z }); }
    sendRelicPulse() { this.send({ type: 'relic_pulse' }); }
    sendBotBuild(prompt) { this.send({ type: 'bot_build_request', prompt }); }
    sendBotDecision(jobId, action, prompt = '') {
        this.send({ type: 'bot_preview_decision', job_id: jobId, action, prompt });
    }
    sendBotCancel(jobId) { this.send({ type: 'bot_job_cancel', job_id: jobId }); }
    sendBotUndo(jobId) { this.send({ type: 'bot_undo_request', job_id: jobId }); }
}

export const network = new Network();
