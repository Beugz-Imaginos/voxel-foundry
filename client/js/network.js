/**
 * WebSocket connection manager.
 */

class Network {
    constructor() {
        this.ws = null;
        this.handlers = {};
        this.connected = false;
    }

    connect(playerName) {
        const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
        this.ws = new WebSocket(`${protocol}//${location.host}/ws`);

        this.ws.onopen = () => {
            this.connected = true;
            this.send({ type: 'join', name: playerName });
        };

        this.ws.onmessage = (event) => {
            const msg = JSON.parse(event.data);
            const handler = this.handlers[msg.type];
            if (handler) handler(msg);
        };

        this.ws.onclose = () => {
            this.connected = false;
            console.log('Disconnected from server');
        };

        this.ws.onerror = (err) => {
            console.error('WebSocket error:', err);
        };
    }

    on(type, callback) {
        this.handlers[type] = callback;
    }

    send(msg) {
        if (this.connected && this.ws.readyState === WebSocket.OPEN) {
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

    sendChat(message) {
        this.send({ type: 'chat', message });
    }

    sendShoot(charge = 0) {
        this.send({ type: 'shoot', charge });
    }

    sendPortalShoot(color) {
        this.send({ type: 'portal_shoot', color });
    }

    sendModeSwitch(mode) {
        this.send({ type: 'mode_switch', mode });
    }
}

export const network = new Network();
