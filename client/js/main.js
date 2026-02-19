/**
 * Main entry point: initializes Three.js, connects modules, runs game loop.
 * Integrates particles, audio, screen shake, shooting, HP, and juicy effects.
 */

import * as THREE from 'three';
import { network } from './network.js';
import { clientWorld } from './world.js';
import { buildChunkMesh, enableTextures, updateWaterTime } from './chunk_mesh.js';
import { PlayerController } from './player_controller.js';
import { BlockInteraction } from './block_interaction.js';
import { PlayerManager } from './players.js';
import { chat } from './chat.js';
import { ParticleSystem } from './particles.js';
import { audio } from './audio.js';
import { ShootingSystem } from './shooting.js';
import { SkyManager } from './sky.js';
import { CreatureManager } from './creatures.js';
import { PortalSystem } from './portal.js';
import { chunkKey, worldToChunk, parseChunkKey } from './utils.js';
import { voiceRecognition } from './voice_recognition.js';
import {
    CHUNK_WIDTH, CHUNK_DEPTH, BLOCK_AIR, BLOCK_WATER,
    PLACEABLE_BLOCKS, BLOCK_COLORS, BLOCK_NAMES,
} from './constants.js';

// ---- Three.js setup ----

const scene = new THREE.Scene();

const DAY_SKY = new THREE.Color(0x78b9e8);

scene.background = DAY_SKY.clone();
scene.fog = new THREE.FogExp2(DAY_SKY.clone(), 0.008);

const camera = new THREE.PerspectiveCamera(70, window.innerWidth / window.innerHeight, 0.1, 600);
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.1;
document.body.appendChild(renderer.domElement);

// ---- Lighting ----

const hemiLight = new THREE.HemisphereLight(0x87ceeb, 0x556b2f, 0.7);
scene.add(hemiLight);

const sunLight = new THREE.DirectionalLight(0xfff4e0, 1.0);
sunLight.position.set(60, 120, 40);
sunLight.castShadow = true;
sunLight.shadow.mapSize.set(1024, 1024);
sunLight.shadow.camera.near = 10;
sunLight.shadow.camera.far = 400;
sunLight.shadow.camera.left = -100;
sunLight.shadow.camera.right = 100;
sunLight.shadow.camera.top = 100;
sunLight.shadow.camera.bottom = -100;
scene.add(sunLight);

const fillLight = new THREE.DirectionalLight(0xb0c4de, 0.3);
fillLight.position.set(-40, 60, -30);
scene.add(fillLight);

const ambientLight = new THREE.AmbientLight(0x404060, 0.0);
scene.add(ambientLight);

// ---- Sky Manager (day/night cycle) ----

const skyManager = new SkyManager(scene, sunLight, hemiLight, fillLight, ambientLight);

// ---- Modules (initialized after join) ----

let controller, blockInteraction, playerManager, particles, shooting, creatureManager, portalSystem;
const chunkMeshes = new Map();
const chunkMeshCache = new Map(); // cached meshes for quick re-attach

// ---- Game mode state ----

let gameMode = 'creation'; // 'creation' or 'portal'

// ---- HP state ----

let myPlayerId = null;
let myHp = 100;
let myMaxHp = 100;
let isDead = false;
let rabbitKills = 0;
let botVoiceEnabled = localStorage.getItem('botVoiceEnabled') !== 'false'; // default on

// Voice toggle button setup
{
    const voiceBtn = document.getElementById('voice-toggle');
    if (voiceBtn) {
        voiceBtn.style.display = 'block';
        voiceBtn.textContent = botVoiceEnabled ? '\u{1F50A}' : '\u{1F507}';
        if (!botVoiceEnabled) voiceBtn.classList.add('muted');
        voiceBtn.addEventListener('click', () => {
            botVoiceEnabled = !botVoiceEnabled;
            localStorage.setItem('botVoiceEnabled', botVoiceEnabled);
            voiceBtn.textContent = botVoiceEnabled ? '\u{1F50A}' : '\u{1F507}';
            voiceBtn.classList.toggle('muted', !botVoiceEnabled);
        });
    }
}

// ---- Bot kill counter ----
function updateBotKillCounter(count) {
    const el = document.getElementById('bot-kill-counter');
    if (el) {
        el.textContent = `\u{1F43A}\u{1F407} ${count}`;
        el.style.display = 'block';
        el.classList.remove('bump');
        void el.offsetWidth;
        el.classList.add('bump');
        setTimeout(() => el.classList.remove('bump'), 200);
    }
}

// ---- Diamond counter ----
let myDiamondCount = 0;
function updateDiamondCounter(count) {
    myDiamondCount = count;
    const el = document.getElementById('diamond-counter');
    if (el) {
        el.textContent = `\u{1F48E} ${count}`;
        el.style.display = 'block';
        el.classList.remove('bump');
        void el.offsetWidth;
        el.classList.add('bump');
        setTimeout(() => el.classList.remove('bump'), 200);
    }
}

// ---- Bot voice playback ----
function playBotVoice(base64Mp3) {
    try {
        const binary = atob(base64Mp3);
        const bytes = new Uint8Array(binary.length);
        for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
        const blob = new Blob([bytes], { type: 'audio/mpeg' });
        const url = URL.createObjectURL(blob);
        const audioEl = new Audio(url);
        audioEl.volume = 0.7;
        audioEl.play().catch(() => {});
        audioEl.onended = () => URL.revokeObjectURL(url);
    } catch (e) {
        console.warn('Bot voice playback failed:', e);
    }
}

// ---- Screen shake ----

let shakeIntensity = 0;
function addShake(amount) {
    shakeIntensity = Math.max(shakeIntensity, amount);
}

// ---- Block name display ----

const blockNameEl = document.getElementById('block-name');

function showBlockName(blockType) {
    const name = BLOCK_NAMES[blockType];
    if (!name) return;
    blockNameEl.textContent = name;
    blockNameEl.className = '';
    void blockNameEl.offsetWidth;
    blockNameEl.classList.add('visible');
}

// ---- Helper: get block top color ----

function getBlockTopColor(blockType) {
    const c = BLOCK_COLORS[blockType];
    return c ? c.top : 0x888888;
}

// ---- HP display ----

function updateHealthBar(hp, maxHp) {
    myHp = hp;
    myMaxHp = maxHp;
    const pct = Math.max(0, Math.min(100, (hp / maxHp) * 100));
    const inner = document.getElementById('health-bar-inner');
    const text = document.getElementById('health-text');
    if (inner) inner.style.width = pct + '%';
    if (text) text.textContent = Math.round(hp);
}

function showDamageVignette() {
    const el = document.getElementById('damage-vignette');
    if (!el) return;
    el.classList.remove('active');
    void el.offsetWidth;
    el.classList.add('active');
}

function showDeathScreen(killer) {
    isDead = true;
    const screen = document.getElementById('death-screen');
    const msg = document.getElementById('death-message');
    if (screen) screen.classList.add('active');
    if (msg) msg.textContent = `Elimine par ${killer}`;
}

function hideDeathScreen() {
    isDead = false;
    const screen = document.getElementById('death-screen');
    if (screen) screen.classList.remove('active');
}

// ---- Join flow ----

const joinBtn = document.getElementById('join-btn');
const nameInput = document.getElementById('name-input');

nameInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') joinBtn.click();
});

joinBtn.addEventListener('click', () => {
    const name = nameInput.value.trim() || 'Joueur';
    document.getElementById('loading-screen').style.display = 'none';
    audio.init();
    startGame(name);
});

function startGame(playerName) {
    // Show HUD
    document.getElementById('crosshair').style.display = 'block';
    document.getElementById('coordinates').style.display = 'block';
    document.getElementById('player-list').style.display = 'block';
    document.getElementById('chat-container').style.display = 'block';
    document.getElementById('bot-status').style.display = 'block';
    document.getElementById('health-bar').style.display = 'block';
    document.getElementById('mode-indicator').style.display = 'block';

    // Init modules
    controller = new PlayerController(camera);
    blockInteraction = new BlockInteraction(camera, scene, controller);
    playerManager = new PlayerManager(scene);
    particles = new ParticleSystem(scene);
    shooting = new ShootingSystem(scene, camera, network, particles, audio);
    creatureManager = new CreatureManager(scene);
    portalSystem = new PortalSystem(scene);

    // Local player torch light (modulated by day/night cycle)
    const playerLight = new THREE.PointLight(0xffaa55, 0, 24);
    scene.add(playerLight);

    // Flashlight / headlamp (spotlight pointing where player looks)
    const flashlight = new THREE.SpotLight(0xffeedd, 0, 45, Math.PI / 5, 0.5, 1.5);
    scene.add(flashlight);
    scene.add(flashlight.target);

    buildBlockSelector();

    // ---- Voice recognition (mic) setup (conditional on server config) ----
    let micEnabled = false;
    {
        const micBtn = document.getElementById('mic-toggle');
        if (micBtn) {
            // Hidden by default, shown only when server sends mic_enabled=true
            micBtn.style.display = 'none';
            voiceRecognition.init(micBtn);
            micBtn.addEventListener('click', () => {
                voiceRecognition.toggle();
                micBtn.classList.toggle('active', voiceRecognition.enabled);
                localStorage.setItem('micEnabled', voiceRecognition.enabled);
            });
        }
    }

    // ---- Player controller callbacks ----

    controller.onStep = () => audio.footstep();
    controller.onJump = () => audio.jump();
    controller.onLand = () => {
        audio.land();
        addShake(0.03);
    };

    controller.onShoot = (charge) => {
        if (isDead) return;
        if (gameMode === 'portal') return; // No shooting in portal mode
        if (shooting.shoot(charge)) {
            audio.shoot(charge);
            addShake(0.03 + charge * 0.08);
        }
    };

    // ---- Block interaction callbacks ----

    blockInteraction.onBreak = (x, y, z, blockType) => {
        particles.spawnBreak(x, y, z, getBlockTopColor(blockType));
        audio.blockBreak();
        addShake(0.05);
    };

    blockInteraction.onPlace = (x, y, z, blockType) => {
        particles.spawnPlace(x, y, z, getBlockTopColor(blockType));
        audio.blockPlace();
        addShake(0.02);
    };

    blockInteraction.onSelect = () => {
        audio.selectBlock();
        showBlockName(blockInteraction.selectedBlock);
    };

    // Portal shoot callback
    blockInteraction.onPortalShoot = (color) => {
        if (isDead) return;
        network.sendPortalShoot(color);
        audio.portalShoot(color);
        addShake(0.02);
    };

    // Mode toggle callback (TAB)
    controller.onModeToggle = () => {
        gameMode = gameMode === 'creation' ? 'portal' : 'creation';
        blockInteraction.gameMode = gameMode;
        network.sendModeSwitch(gameMode);
        updateModeIndicator();
        audio.modeSwitch();
    };

    // T key for chat
    document.addEventListener('keydown', (e) => {
        if (e.target.tagName === 'INPUT') return;
        if (e.code === 'KeyT' && !chat.isOpen) {
            e.preventDefault();
            chat.open();
        }
    });

    // ---- Network handlers ----

    network.on('welcome', (msg) => {
        myPlayerId = msg.id;
        controller.position.set(msg.x, msg.y, msg.z);
        if (msg.hp !== undefined) updateHealthBar(msg.hp, msg.max_hp);

        // Day/night cycle
        if (msg.day_night_cycle) {
            skyManager.setEnabled(true);
            skyManager.setTime(msg.world_time || 0.5);
        }

        // Textures
        if (msg.textures_enabled) {
            enableTextures();
        }

        // Bot kill counter
        if (msg.bot_kill_count !== undefined) {
            updateBotKillCounter(msg.bot_kill_count);
        }

        // Diamond counter
        if (msg.diamond_count !== undefined) {
            updateDiamondCounter(msg.diamond_count);
        }

        // Voice recognition: set bot name for wake-word detection
        if (msg.bot_name) {
            voiceRecognition.setBotName(msg.bot_name);
        }

        // Show mic button only if server has mic enabled
        if (msg.mic_enabled) {
            const micBtn = document.getElementById('mic-toggle');
            if (micBtn) {
                micBtn.style.display = 'block';
                // Restore previous state
                if (localStorage.getItem('micEnabled') === 'true') {
                    voiceRecognition.start();
                    micBtn.classList.add('active');
                }
            }
        }
    });

    network.on('time_update', (msg) => {
        skyManager.setTime(msg.time);
    });

    network.on('chunk_data', (msg) => {
        clientWorld.loadChunk(msg.cx, msg.cz, msg.blocks, msg.metadata);
        rebuildChunkMesh(msg.cx, msg.cz);
        rebuildChunkMesh(msg.cx - 1, msg.cz);
        rebuildChunkMesh(msg.cx + 1, msg.cz);
        rebuildChunkMesh(msg.cx, msg.cz - 1);
        rebuildChunkMesh(msg.cx, msg.cz + 1);
    });

    network.on('chunk_unload', (msg) => {
        // Keep chunk data in cache, only detach mesh from scene
        clientWorld.unloadChunk(msg.cx, msg.cz);
        cacheChunkMesh(msg.cx, msg.cz);
    });

    network.on('block_update', (msg) => {
        if (msg.water_level !== undefined) {
            clientWorld.setWaterData(msg.x, msg.y, msg.z, msg.block_type, msg.water_level);
        } else {
            clientWorld.setBlock(msg.x, msg.y, msg.z, msg.block_type);
        }

        const { cx, cz, lx, lz } = worldToChunk(msg.x, msg.z);
        rebuildChunkMesh(cx, cz);
        if (lx === 0) rebuildChunkMesh(cx - 1, cz);
        if (lx === CHUNK_WIDTH - 1) rebuildChunkMesh(cx + 1, cz);
        if (lz === 0) rebuildChunkMesh(cx, cz - 1);
        if (lz === CHUNK_DEPTH - 1) rebuildChunkMesh(cx, cz + 1);
    });

    // Batched block updates (explosions) — rebuild affected chunks once
    network.on('block_updates_batch', (msg) => {
        const chunksToRebuild = new Set();
        for (const u of msg.updates) {
            if (u.water_level !== undefined) {
                clientWorld.setWaterData(u.x, u.y, u.z, u.block_type, u.water_level);
            } else {
                clientWorld.setBlock(u.x, u.y, u.z, u.block_type);
            }
            const { cx, cz, lx, lz } = worldToChunk(u.x, u.z);
            chunksToRebuild.add(chunkKey(cx, cz));
            if (lx === 0) chunksToRebuild.add(chunkKey(cx - 1, cz));
            if (lx === CHUNK_WIDTH - 1) chunksToRebuild.add(chunkKey(cx + 1, cz));
            if (lz === 0) chunksToRebuild.add(chunkKey(cx, cz - 1));
            if (lz === CHUNK_DEPTH - 1) chunksToRebuild.add(chunkKey(cx, cz + 1));
        }
        for (const key of chunksToRebuild) {
            const { cx, cz } = parseChunkKey(key);
            rebuildChunkMesh(cx, cz);
        }
    });

    // Blood stain metadata updates — mark blocks and rebuild affected chunks
    network.on('blood_stain', (msg) => {
        const chunksToRebuild = new Set();
        for (const b of msg.blocks) {
            clientWorld.setBloodStain(b.x, b.y, b.z);
            const { cx, cz, lx, lz } = worldToChunk(b.x, b.z);
            chunksToRebuild.add(chunkKey(cx, cz));
            if (lx === 0) chunksToRebuild.add(chunkKey(cx - 1, cz));
            if (lx === CHUNK_WIDTH - 1) chunksToRebuild.add(chunkKey(cx + 1, cz));
            if (lz === 0) chunksToRebuild.add(chunkKey(cx, cz - 1));
            if (lz === CHUNK_DEPTH - 1) chunksToRebuild.add(chunkKey(cx, cz + 1));
        }
        for (const key of chunksToRebuild) {
            const { cx, cz } = parseChunkKey(key);
            rebuildChunkMesh(cx, cz);
        }
    });

    network.on('water_updates', (msg) => {
        const chunksToRebuild = new Set();
        for (const u of msg.updates) {
            clientWorld.setWaterData(u.x, u.y, u.z, u.block, u.level);
            const { cx, cz, lx, lz } = worldToChunk(u.x, u.z);
            chunksToRebuild.add(chunkKey(cx, cz));
            if (lx === 0) chunksToRebuild.add(chunkKey(cx - 1, cz));
            if (lx === CHUNK_WIDTH - 1) chunksToRebuild.add(chunkKey(cx + 1, cz));
            if (lz === 0) chunksToRebuild.add(chunkKey(cx, cz - 1));
            if (lz === CHUNK_DEPTH - 1) chunksToRebuild.add(chunkKey(cx, cz + 1));
        }
        for (const key of chunksToRebuild) {
            const { cx, cz } = parseChunkKey(key);
            rebuildChunkMesh(cx, cz);
        }
    });

    network.on('player_joined', (msg) => {
        playerManager.addPlayer(msg.id, msg.name, msg.x, msg.y, msg.z);
        chat.addMessage(null, `${msg.name} a rejoint la partie`, true);
    });

    network.on('player_left', (msg) => {
        playerManager.removePlayer(msg.id);
        chat.addMessage(null, `${msg.name} a quitte la partie`, true);
    });

    network.on('player_moved', (msg) => {
        playerManager.updatePlayer(msg.id, msg.x, msg.y, msg.z, msg.yaw, msg.pitch);
    });

    network.on('chat_message', (msg) => {
        chat.addMessage(msg.name, msg.message);
    });

    network.on('player_list', (msg) => {
        for (const p of msg.players) {
            playerManager.addPlayer(p.id, p.name, p.x, p.y, p.z);
        }
    });

    network.on('bot_status', (msg) => {
        addBotStatus(msg.action, msg.description);
    });

    // ---- Projectile handlers ----

    network.on('projectile_spawn', (msg) => {
        shooting.onProjectileSpawn(msg);
    });

    network.on('projectile_hit', (msg) => {
        shooting.onProjectileHit(msg);
    });

    // ---- HP handlers ----

    network.on('player_hp', (msg) => {
        if (msg.id !== myPlayerId) return;
        updateHealthBar(msg.hp, msg.max_hp);
        if (msg.hp < myMaxHp) {
            showDamageVignette();
            addShake(0.06);
        }
    });

    network.on('player_death', (msg) => {
        chat.addMessage(null, `${msg.name} a ete elimine par ${msg.killer}`, true);
        if (msg.id === myPlayerId) {
            showDeathScreen(msg.killer);
        }
    });

    network.on('player_respawn', (msg) => {
        if (msg.id !== myPlayerId) return;
        hideDeathScreen();
        controller.position.set(msg.x, msg.y, msg.z);
        controller.velocity.set(0, 0, 0);
        updateHealthBar(msg.hp, myMaxHp);
    });

    network.on('teleport', (msg) => {
        controller.position.set(msg.x, msg.y, msg.z);
        controller.velocity.set(0, 0, 0);
    });

    // ---- Creature handlers ----

    network.on('creature_spawn', (msg) => {
        creatureManager.addCreature(msg.id, msg.type, msg.x, msg.y, msg.z, msg.yaw, msg.color_variant);
    });

    network.on('creature_updates', (msg) => {
        for (const c of msg.creatures) {
            if (!creatureManager.creatures.has(c.id)) {
                creatureManager.addCreature(c.id, c.type, c.x, c.y, c.z, c.yaw, c.color_variant);
            } else {
                creatureManager.updateCreature(c.id, c.x, c.y, c.z, c.yaw, c.drowned, c.state);
            }
        }
    });

    network.on('creature_despawn', (msg) => {
        creatureManager.removeCreature(msg.id);
    });

    network.on('creature_death', (msg) => {
        const pos = creatureManager.getCreaturePosition(msg.id);
        if (pos) {
            particles.spawnBlood(pos.x, pos.y, pos.z);
            audio.blockBreak();
        }
        creatureManager.removeCreature(msg.id);

        // Increment kill counter if we killed it
        if (msg.killer_id === myPlayerId) {
            rabbitKills++;
            const el = document.getElementById('kill-counter');
            if (el) {
                el.textContent = `\u{1F407} ${rabbitKills}`;
                el.style.display = 'block';
                el.classList.remove('bump');
                void el.offsetWidth;
                el.classList.add('bump');
                setTimeout(() => el.classList.remove('bump'), 200);
            }
        }
    });

    network.on('error', (msg) => {
        alert(msg.message);
    });

    // ---- Bot kill counter handler ----
    network.on('bot_kill_count', (msg) => {
        updateBotKillCounter(msg.count);
    });

    // ---- Diamond handlers ----
    network.on('diamond_collected', (msg) => {
        updateDiamondCounter(msg.count);
    });

    network.on('block_damage', (msg) => {
        // Update metadata locally for progressive damage visual, then rebuild chunk
        clientWorld.setDiamondDamage(msg.x, msg.y, msg.z, msg.damage);
        const { cx, cz } = worldToChunk(msg.x, msg.z);
        rebuildChunkMesh(cx, cz);
        // Spawn small cyan particles at the hit position
        particles.spawnBreak(msg.x + 0.5, msg.y + 0.5, msg.z + 0.5, 0x44EEFF);
        audio.blockBreak();
    });

    // ---- Bot voice handler ----
    network.on('bot_voice', (msg) => {
        if (msg.audio && botVoiceEnabled) {
            playBotVoice(msg.audio);
        }
    });

    // ---- Portal handlers ----

    network.on('portal_created', (msg) => {
        portalSystem.addPortal(msg);
        audio.portalOpen();
    });

    network.on('portal_removed', (msg) => {
        portalSystem.removePortal(msg.id);
    });

    network.on('portal_fizzle', (msg) => {
        audio.portalFizzle();
        addShake(0.03);
    });

    network.on('portal_teleport', (msg) => {
        controller.position.set(msg.x, msg.y, msg.z);
        controller.velocity.set(msg.vx || 0, msg.vy || 0, msg.vz || 0);
        if (msg.yaw !== undefined) controller.yaw = msg.yaw;
        if (msg.pitch !== undefined) controller.pitch = msg.pitch;
        // Send updated position immediately to prevent stale position on server
        network.sendMove(msg.x, msg.y, msg.z,
            controller.yaw, controller.pitch,
            msg.vx || 0, msg.vy || 0, msg.vz || 0);
        audio.portalTraverse();
        addShake(0.06);
    });

    network.on('projectile_teleport', (msg) => {
        shooting.onProjectileTeleport(msg);
    });

    network.on('player_mode', (msg) => {
        // Could display mode for other players (optional)
    });

    // Connect to server
    network.connect(playerName);

    // ---- Game loop ----

    let lastTime = performance.now();
    let moveTimer = 0;

    function animate(now) {
        requestAnimationFrame(animate);
        const dt = Math.min((now - lastTime) / 1000, 0.1);
        lastTime = now;

        // Update game systems
        if (!chat.isOpen && !isDead) {
            controller.update(dt);
        }
        blockInteraction.update();
        playerManager.animate(dt);
        creatureManager.animate(dt);
        particles.update(dt);
        shooting.update(dt);
        portalSystem.update(dt);

        // Shooting recoil (applied after controller sets camera)
        const recoil = shooting.getRecoilOffset();
        if (recoil > 0.001) {
            camera.position.z += Math.cos(controller.yaw) * recoil;
            camera.position.x -= Math.sin(controller.yaw) * recoil;
        }

        // Screen shake (applied AFTER controller sets camera)
        if (shakeIntensity > 0.001) {
            camera.position.x += (Math.random() - 0.5) * shakeIntensity * 2;
            camera.position.y += (Math.random() - 0.5) * shakeIntensity * 2;
            shakeIntensity *= Math.exp(-15 * dt);
        }

        // Player torch light follows camera, modulated by day/night
        playerLight.position.copy(camera.position);
        const nf = skyManager.nightFactor;
        playerLight.intensity = nf * 2.5;
        playerLight.distance = 8 + nf * 20;

        // Flashlight: spotlight pointing in look direction
        flashlight.position.copy(camera.position);
        flashlight.intensity = nf * 4.0;
        flashlight.distance = 10 + nf * 40;
        const flashDir = new THREE.Vector3(0, 0, -1).applyQuaternion(camera.quaternion);
        flashlight.target.position.copy(camera.position).add(flashDir.multiplyScalar(10));
        flashlight.target.updateMatrixWorld();

        // Modulate other players' torch lights
        if (playerManager) {
            for (const [, p] of playerManager.players) {
                if (p.torchLight) {
                    p.torchLight.intensity = nf * 2.0;
                    p.torchLight.distance = 6 + nf * 16;
                }
            }
        }

        // Charge indicator on crosshair
        const crosshair = document.getElementById('crosshair');
        if (crosshair) {
            if (gameMode === 'portal') {
                // Portal mode crosshair: show portal colors
                crosshair.style.transform = 'translate(-50%, -50%) scale(1.3)';
                crosshair.style.color = '#ff8822';
                crosshair.style.textShadow = '0 0 8px #3388ff, 0 0 12px #ff8822';
            } else if (controller.shootCharge > 0.01) {
                const s = 1 + controller.shootCharge * 2;
                crosshair.style.transform = `translate(-50%, -50%) scale(${s})`;
                const g = Math.floor(255 * (1 - controller.shootCharge * 0.8));
                const b = Math.floor(68 * (1 - controller.shootCharge));
                crosshair.style.color = `rgb(255,${g},${b})`;
            } else {
                crosshair.style.transform = 'translate(-50%, -50%)';
                crosshair.style.color = '';
                crosshair.style.textShadow = '';
            }
        }

        // Send position at ~10Hz
        moveTimer += dt;
        if (moveTimer > 0.1) {
            moveTimer = 0;
            network.sendMove(
                controller.position.x, controller.position.y, controller.position.z,
                controller.yaw, controller.pitch,
                controller.velocity.x, controller.velocity.y, controller.velocity.z,
            );
        }

        // Update coordinates display
        const pos = controller.position;
        document.getElementById('coordinates').textContent =
            `X: ${pos.x.toFixed(1)}  Y: ${pos.y.toFixed(1)}  Z: ${pos.z.toFixed(1)}`;

        // Fly mode indicator
        const flyEl = document.getElementById('fly-indicator');
        if (flyEl) {
            flyEl.style.display = controller.flyMode ? 'block' : 'none';
            flyEl.textContent = 'VOL [ALT]';
        }

        // Mode indicator
        updateModeIndicator();

        // Underwater detection
        const camBlockX = Math.floor(camera.position.x);
        const camBlockY = Math.floor(camera.position.y);
        const camBlockZ = Math.floor(camera.position.z);
        const isUnderwater = clientWorld.getBlock(camBlockX, camBlockY, camBlockZ) === BLOCK_WATER;

        if (isUnderwater) {
            skyManager.suppressFogUpdate = true;
            scene.fog.color.set(0x1a4a7a);
            scene.fog.density = 0.08;
            scene.background.set(0x1a4a7a);
        } else {
            skyManager.suppressFogUpdate = false;
            if (!skyManager.enabled) {
                scene.fog.color.copy(DAY_SKY);
                scene.fog.density = 0.008;
                scene.background.copy(DAY_SKY);
            }
        }

        // Update day/night sky
        skyManager.update(dt);

        updateWaterTime(now / 1000);
        renderer.render(scene, camera);
    }

    requestAnimationFrame(animate);
}

// ---- Mode indicator ----

function updateModeIndicator() {
    const el = document.getElementById('mode-indicator');
    if (!el) return;
    const blockSelector = document.getElementById('block-selector');
    if (gameMode === 'portal') {
        el.style.display = 'block';
        el.textContent = '🔵 PORTAIL 🟠 [TAB]';
        el.className = 'mode-portal';
        if (blockSelector) blockSelector.style.display = 'none';
    } else {
        el.style.display = 'block';
        el.textContent = '⛏ CREATION [TAB]';
        el.className = 'mode-creation';
        if (blockSelector) blockSelector.style.display = '';
    }
}

// ---- Bot status display ----

const STATUS_ICONS = {
    think: '\u2699',
    build: '\u2692',
    move: '\u2794',
    follow: '\u2605',
    place: '\u25A0',
    break: '\u2716',
    chat: '\u2709',
    wait: '\u231B',
};

function addBotStatus(actionType, description) {
    const container = document.getElementById('bot-status');
    if (!container) return;

    if (!container.querySelector('.bot-status-header')) {
        const header = document.createElement('div');
        header.className = 'bot-status-header';
        header.textContent = '[BOT] Actions';
        container.appendChild(header);
    }

    const entry = document.createElement('div');
    entry.className = `bot-status-entry type-${actionType}`;

    const icon = STATUS_ICONS[actionType] || '\u25CF';
    entry.innerHTML = `<span class="status-icon">${icon}</span>${description}`;

    container.appendChild(entry);

    // Remove oldest entries if more than 6 (re-query each time since NodeList is static)
    let entry_el;
    while (container.querySelectorAll('.bot-status-entry').length > 6) {
        entry_el = container.querySelector('.bot-status-entry');
        if (entry_el) entry_el.remove();
        else break;
    }

    setTimeout(() => {
        if (entry.parentNode) entry.remove();
        if (!container.querySelector('.bot-status-entry')) {
            const h = container.querySelector('.bot-status-header');
            if (h) h.remove();
        }
    }, 8000);
}

// ---- Chunk mesh management ----

function rebuildChunkMesh(cx, cz) {
    if (!clientWorld.hasChunk(cx, cz)) return;
    clientWorld.touchChunk(cx, cz);
    removeChunkMesh(cx, cz);
    // Discard any stale cached mesh for this chunk (data was updated)
    const key = chunkKey(cx, cz);
    const cachedMesh = chunkMeshCache.get(key);
    if (cachedMesh) {
        cachedMesh.traverse((child) => { if (child.geometry) child.geometry.dispose(); });
        chunkMeshCache.delete(key);
    }
    const mesh = buildChunkMesh(cx, cz);
    if (mesh) {
        scene.add(mesh);
        chunkMeshes.set(key, mesh);
    }
}

function removeChunkMesh(cx, cz) {
    const key = chunkKey(cx, cz);
    const existing = chunkMeshes.get(key);
    if (existing) {
        scene.remove(existing);
        existing.traverse((child) => {
            if (child.geometry) child.geometry.dispose();
        });
        chunkMeshes.delete(key);
    }
}

function cacheChunkMesh(cx, cz) {
    const key = chunkKey(cx, cz);
    const existing = chunkMeshes.get(key);
    if (existing) {
        scene.remove(existing);
        chunkMeshes.delete(key);
        chunkMeshCache.set(key, existing); // keep geometry alive in cache
        // Evict oldest cached meshes if too many
        if (chunkMeshCache.size > 800) {
            const firstKey = chunkMeshCache.keys().next().value;
            const old = chunkMeshCache.get(firstKey);
            if (old) old.traverse((child) => { if (child.geometry) child.geometry.dispose(); });
            chunkMeshCache.delete(firstKey);
        }
    }
}

function restoreChunkMesh(cx, cz) {
    const key = chunkKey(cx, cz);
    if (chunkMeshes.has(key)) return true; // already visible
    const cached = chunkMeshCache.get(key);
    if (cached) {
        scene.add(cached);
        chunkMeshes.set(key, cached);
        chunkMeshCache.delete(key);
        return true;
    }
    return false;
}

// ---- Block selector UI ----

function buildBlockSelector() {
    const container = document.getElementById('block-selector');
    container.classList.add('active');
    container.innerHTML = '';

    PLACEABLE_BLOCKS.forEach((blockType, i) => {
        const slot = document.createElement('div');
        slot.className = 'block-slot' + (i === 0 ? ' selected' : '');

        const keyLabel = document.createElement('span');
        keyLabel.className = 'block-key';
        keyLabel.textContent = i + 1;
        slot.appendChild(keyLabel);

        const preview = document.createElement('div');
        preview.className = 'block-preview';
        const color = BLOCK_COLORS[blockType];
        preview.style.backgroundColor = '#' + color.top.toString(16).padStart(6, '0');
        preview.title = BLOCK_NAMES[blockType] || '';
        slot.appendChild(preview);

        container.appendChild(slot);
    });
}

// ---- Window resize ----

window.addEventListener('resize', () => {
    camera.aspect = window.innerWidth / window.innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(window.innerWidth, window.innerHeight);
});
