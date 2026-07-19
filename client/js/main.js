/**
 * Main entry point: initializes Three.js, connects modules, runs game loop.
 * Integrates particles, audio, screen shake, shooting, HP, and juicy effects.
 */

import * as THREE from 'three';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { network } from './network.js';
import { clientWorld } from './world.js';
import {
    buildChunkMesh, enableTextures, updateWaterTime, updateMagicGlow,
    updateVegetationDynamics, triggerVegetationPulse,
} from './chunk_mesh.js';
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
import { BuildPreview } from './build_preview.js';
import { FantasyWeather } from './weather.js';
import { ArcaneAtmosphere } from './atmosphere.js';
import { DiscoverySystem } from './discovery.js';
import { BiomeAmbience } from './biome_ambience.js';
import { FirstPersonTool } from './first_person_tool.js';
import { EnvironmentFx } from './environment_fx.js';
import { WorldEventSystem } from './world_events.js';
import {
    CHUNK_WIDTH, CHUNK_DEPTH, BLOCK_AIR, BLOCK_WATER,
    BLOCK_GRASS, BLOCK_DIRT, BLOCK_STONE, BLOCK_WOOD, BLOCK_SAND, BLOCK_LEAVES,
    BLOCK_COBBLESTONE, BLOCK_DIAMOND, BLOCK_OBSIDIAN, BLOCK_DARK_WOOD,
    BLOCK_RUNE_STONE, BLOCK_ARCANE_CRYSTAL, BLOCK_MOONSTONE, BLOCK_LUMINOUS_BRICK,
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
renderer.outputColorSpace = THREE.SRGBColorSpace;
document.body.appendChild(renderer.domElement);

const composer = new EffectComposer(renderer);
composer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
composer.addPass(new RenderPass(scene, camera));
const bloomPass = new UnrealBloomPass(
    new THREE.Vector2(window.innerWidth, window.innerHeight),
    0.42,
    0.38,
    0.76,
);
composer.addPass(bloomPass);
composer.addPass(new OutputPass());

function requestGamePointerLock() {
    try {
        const request = renderer.domElement.requestPointerLock?.();
        request?.catch?.(() => {});
    } catch (_) {
        // Pointer lock can be unavailable in embedded previews and automation.
    }
}

// ---- Lighting ----

const hemiLight = new THREE.HemisphereLight(0x87ceeb, 0x556b2f, 0.7);
scene.add(hemiLight);

const sunLight = new THREE.DirectionalLight(0xfff4e0, 1.0);
sunLight.position.set(60, 120, 40);
sunLight.castShadow = true;
sunLight.shadow.mapSize.set(2048, 2048);
sunLight.shadow.bias = -0.0004;
sunLight.shadow.normalBias = 0.035;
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

// ---- Scalable rendering ----

const QUALITY_PROFILES = Object.freeze({
    eco: {
        label: 'Économie', pixelRatio: 0.9, bloom: false, shadows: false,
        shadowMapSize: 512, viewRadius: 4, meshBudgetMs: 3.0,
        vegetationDistance: 40, propDistance: 50, magicDistance: 58, shadowDistance: 36, creatureVoices: 2,
        eventDetail: 0, eventDistance: 70,
    },
    balanced: {
        label: 'Équilibrée', pixelRatio: 1.25, bloom: true, shadows: true,
        shadowMapSize: 1024, viewRadius: 6, meshBudgetMs: 4.5,
        vegetationDistance: 64, propDistance: 78, magicDistance: 92, shadowDistance: 52, creatureVoices: 3,
        eventDetail: 1, eventDistance: 100,
    },
    adaptive: {
        label: 'Adaptative', pixelRatio: 1.5, bloom: true, shadows: true,
        shadowMapSize: 1024, viewRadius: 6, meshBudgetMs: 4.0,
        vegetationDistance: 64, propDistance: 78, magicDistance: 92, shadowDistance: 52, creatureVoices: 3,
        eventDetail: 1, eventDistance: 100,
    },
    epic: {
        label: 'Épique', pixelRatio: 2, bloom: true, shadows: true,
        shadowMapSize: 2048, viewRadius: 8, meshBudgetMs: 6.5,
        vegetationDistance: 96, propDistance: 112, magicDistance: 132, shadowDistance: 72, creatureVoices: 4,
        eventDetail: 2, eventDistance: 132,
    },
});

let qualityMode = localStorage.getItem('voxelQuality') || 'adaptive';
if (!QUALITY_PROFILES[qualityMode]) qualityMode = 'adaptive';
let qualityProfile = QUALITY_PROFILES[qualityMode];
let worldEvents = null;
let adaptiveRenderScale = 1;
let adaptiveFrameMs = 16.7;
let lastAdaptiveTune = 0;
let chunkLodDirty = true;

function updateQualitySummary() {
    const summary = document.getElementById('quality-summary');
    if (!summary) return;
    const ratio = Math.min(window.devicePixelRatio || 1, qualityProfile.pixelRatio) * adaptiveRenderScale;
    summary.textContent = `${qualityProfile.label} · vue ${qualityProfile.viewRadius} chunks · rendu ${ratio.toFixed(2)}×`;
}

function applyRenderResolution() {
    const deviceRatio = window.devicePixelRatio || 1;
    const ratio = Math.max(0.65, Math.min(deviceRatio, qualityProfile.pixelRatio) * adaptiveRenderScale);
    renderer.setPixelRatio(ratio);
    composer.setPixelRatio(ratio);
    renderer.setSize(window.innerWidth, window.innerHeight);
    composer.setSize(window.innerWidth, window.innerHeight);
    updateQualitySummary();
}

function applyQualityProfile(mode, notifyServer = false) {
    qualityMode = QUALITY_PROFILES[mode] ? mode : 'adaptive';
    qualityProfile = QUALITY_PROFILES[qualityMode];
    adaptiveRenderScale = 1;
    adaptiveFrameMs = 16.7;
    chunkLodDirty = true;
    localStorage.setItem('voxelQuality', qualityMode);

    renderer.shadowMap.enabled = qualityProfile.shadows;
    sunLight.castShadow = qualityProfile.shadows;
    const nextShadowSize = qualityProfile.shadowMapSize;
    if (sunLight.shadow.mapSize.x !== nextShadowSize) {
        sunLight.shadow.mapSize.set(nextShadowSize, nextShadowSize);
        sunLight.shadow.map?.dispose();
        sunLight.shadow.map = null;
    }
    bloomPass.enabled = qualityProfile.bloom;
    audio.setCreatureVoiceBudget(qualityProfile.creatureVoices);
    worldEvents?.setQuality(qualityProfile.eventDetail, qualityProfile.eventDistance);
    applyRenderResolution();

    const setting = document.getElementById('quality-setting');
    if (setting && setting.value !== qualityMode) setting.value = qualityMode;
    if (notifyServer) network.sendViewRadius(qualityProfile.viewRadius);
}

function updateAdaptiveQuality(frameMs, now) {
    if (qualityMode !== 'adaptive' || document.hidden || frameMs > 150) return;
    adaptiveFrameMs += (frameMs - adaptiveFrameMs) * 0.045;
    if (now - lastAdaptiveTune < 2400) return;
    lastAdaptiveTune = now;
    let nextScale = adaptiveRenderScale;
    if (adaptiveFrameMs > 21.5) nextScale = Math.max(0.66, adaptiveRenderScale - 0.1);
    else if (adaptiveFrameMs < 15.2) nextScale = Math.min(1, adaptiveRenderScale + 0.05);
    if (Math.abs(nextScale - adaptiveRenderScale) < 0.001) return;
    adaptiveRenderScale = nextScale;
    applyRenderResolution();
}

applyQualityProfile(qualityMode);

// ---- Sky Manager (day/night cycle) ----

const skyManager = new SkyManager(scene, sunLight, hemiLight, fillLight, ambientLight);
const weather = new FantasyWeather(scene, camera);
const atmosphere = new ArcaneAtmosphere(scene, camera, renderer);
const discovery = new DiscoverySystem(scene, camera);
const biomeAmbience = new BiomeAmbience(scene, camera, hemiLight);
const INSPECTABLE_BLOCKS = new Set([
    BLOCK_RUNE_STONE, BLOCK_ARCANE_CRYSTAL, BLOCK_MOONSTONE, BLOCK_LUMINOUS_BRICK,
]);

// ---- Modules (initialized after join) ----

let controller, blockInteraction, playerManager, particles, shooting, creatureManager, portalSystem, buildPreview, firstPersonTool, environmentFx;
const chunkMeshes = new Map();
const chunkMeshCache = new Map(); // cached meshes for quick re-attach
const MAX_CHUNK_MESH_CACHE = 192;
const urgentChunkMeshQueue = new Map();
const backgroundChunkMeshQueue = new Map();
const spawnChunkKeys = new Set();
let spawnNetworkComplete = false;

// ---- Game mode state ----

let gameMode = 'creation'; // 'creation' or 'portal'

// ---- HP state ----

let myPlayerId = null;
let myHp = 100;
let myMaxHp = 100;
let isDead = false;
let rabbitKills = 0;
let botVoiceEnabled = localStorage.getItem('botVoiceEnabled') !== 'false'; // default on
let gameReady = false;
let gameStarted = false;
let spawnStreamComplete = false;
let activePreviewJobId = null;

// Voice toggle button setup
{
    const voiceBtn = document.getElementById('voice-toggle');
    if (voiceBtn) {
        voiceBtn.style.display = 'flex';
        if (!botVoiceEnabled) voiceBtn.classList.add('muted');
        voiceBtn.addEventListener('click', () => {
            botVoiceEnabled = !botVoiceEnabled;
            localStorage.setItem('botVoiceEnabled', botVoiceEnabled);
            voiceBtn.classList.toggle('muted', !botVoiceEnabled);
            voiceBtn.setAttribute('aria-pressed', String(botVoiceEnabled));
        });
    }
}

// ---- Bot kill counter ----
function revealCounterStack() {
    const stack = document.getElementById('counter-stack');
    if (stack) stack.style.display = 'block';
}

function updateBotKillCounter(count) {
    const el = document.getElementById('bot-kill-counter');
    if (el) {
        const value = el.querySelector('strong');
        if (value) value.textContent = count;
        revealCounterStack();
        el.style.display = 'flex';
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
        const value = el.querySelector('strong');
        if (value) value.textContent = count;
        revealCounterStack();
        el.style.display = 'flex';
        el.classList.remove('bump');
        void el.offsetWidth;
        el.classList.add('bump');
        setTimeout(() => el.classList.remove('bump'), 200);
    }
}

let myRelicFragmentCount = 0;
let relicPulseReadyAt = 0;
function updateRelicCounter(count, animate = false) {
    myRelicFragmentCount = count;
    const el = document.getElementById('relic-counter');
    if (!el) return;
    const value = el.querySelector('strong');
    if (value) value.textContent = count;
    revealCounterStack();
    el.style.display = 'flex';
    if (animate) {
        el.classList.remove('bump');
        void el.offsetWidth;
        el.classList.add('bump');
        setTimeout(() => el.classList.remove('bump'), 240);
    }
}

function updateSecretCounter(count, total = 5, animate = false) {
    const el = document.getElementById('secret-counter');
    if (!el) return;
    const value = el.querySelector('strong');
    if (value) value.textContent = `${count}/${total}`;
    el.style.display = count > 0 ? 'flex' : 'none';
    if (count > 0) revealCounterStack();
    if (animate) {
        el.classList.remove('bump');
        void el.offsetWidth;
        el.classList.add('bump');
        setTimeout(() => el.classList.remove('bump'), 280);
    }
}

function updateWorldEchoCounter(count, animate = false) {
    const el = document.getElementById('world-echo-counter');
    if (!el) return;
    const value = el.querySelector('strong');
    if (value) value.textContent = count;
    el.style.display = count > 0 ? 'flex' : 'none';
    if (count > 0) revealCounterStack();
    if (animate) {
        el.classList.remove('bump');
        void el.offsetWidth;
        el.classList.add('bump');
        setTimeout(() => el.classList.remove('bump'), 280);
    }
}

function updateRelicPulseStatus(nowSeconds = performance.now() / 1000) {
    const el = document.getElementById('pulse-status');
    if (!el) return;
    el.hidden = myRelicFragmentCount < 1;
    if (el.hidden) return;
    const remaining = Math.max(0, relicPulseReadyAt - nowSeconds);
    const nearbyEvent = remaining <= 0 ? worldEvents?.nearest(controller?.position, 15.5) : null;
    el.classList.toggle('ready', remaining <= 0);
    el.textContent = remaining > 0
        ? `R · Impulsion · ${Math.ceil(remaining)} s`
        : nearbyEvent ? 'R · Éveiller le phénomène' : 'R · Impulsion prête';
    el.title = nearbyEvent?.title || '';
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
const accessCodeInput = document.getElementById('access-code-input');
const joinForm = document.getElementById('join-form');
const loadingScreen = document.getElementById('loading-screen');
const loadingProgress = document.getElementById('loading-progress');
const loadingProgressBar = document.getElementById('loading-progress-bar');
const loadingDetail = document.getElementById('loading-detail');
const joinError = document.getElementById('join-error');
const readyBtn = document.getElementById('ready-btn');
let pendingPlayerName = '';

nameInput.value = localStorage.getItem('voxelPlayerName') || '';
accessCodeInput.value = sessionStorage.getItem('voxelAccessCode') || '';

async function refreshServerStatus() {
    const status = document.getElementById('server-status');
    const dot = status.querySelector('.status-dot');
    const label = status.querySelector('span:last-child');
    try {
        const response = await fetch('/health', { cache: 'no-store' });
        if (!response.ok) throw new Error('offline');
        const data = await response.json();
        dot.classList.add('online');
        dot.classList.remove('offline');
        label.textContent = `Monde en ligne · ${data.players}/${data.max_players} joueurs`;
    } catch (_) {
        dot.classList.add('offline');
        dot.classList.remove('online');
        label.textContent = 'Monde indisponible';
    }
}
refreshServerStatus();

function setJoinError(message = '') {
    joinError.textContent = message;
    joinBtn.disabled = false;
    loadingScreen.dataset.state = 'join';
    loadingProgress.hidden = true;
    readyBtn.hidden = true;
}

function setLoadingStep(step, detail, progress = 0) {
    loadingScreen.dataset.state = 'loading';
    loadingProgress.hidden = false;
    loadingDetail.textContent = detail;
    loadingProgressBar.style.width = `${Math.max(0, Math.min(100, progress))}%`;
    const order = ['connection', 'world', 'render'];
    const activeIndex = order.indexOf(step);
    document.querySelectorAll('.loading-steps span').forEach((el, index) => {
        el.classList.toggle('active', index === activeIndex);
        el.classList.toggle('complete', index < activeIndex);
    });
}

function updateSpawnReadiness() {
    if (spawnStreamComplete || !spawnNetworkComplete || spawnChunkKeys.size > 0) return;
    spawnStreamComplete = true;
    loadingScreen.dataset.state = 'ready';
    loadingProgress.hidden = false;
    loadingProgressBar.style.width = '100%';
    loadingDetail.textContent = 'Le monde est prêt.';
    document.querySelectorAll('.loading-steps span').forEach(el => {
        el.classList.remove('active');
        el.classList.add('complete');
    });
    readyBtn.hidden = false;
}

joinForm.addEventListener('submit', (event) => {
    event.preventDefault();
    const name = nameInput.value.trim() || 'Joueur';
    const accessCode = accessCodeInput.value;
    pendingPlayerName = name;
    localStorage.setItem('voxelPlayerName', name);
    sessionStorage.setItem('voxelAccessCode', accessCode);
    joinBtn.disabled = true;
    joinError.textContent = '';
    setLoadingStep('connection', 'Ouverture du passage sécurisé…', 8);
    audio.init();
    audio.setMasterVolume(localStorage.getItem('voxelVolume') || '0.7');
    if (!gameStarted) {
        gameStarted = true;
        startGame(name, accessCode);
    } else {
        network.connect(name, accessCode, qualityProfile.viewRadius);
    }
});

readyBtn.addEventListener('click', () => {
    if (!spawnStreamComplete) return;
    gameReady = true;
    loadingScreen.style.display = 'none';
    controller.syncCamera();
    requestGamePointerLock();
    if (localStorage.getItem('voxelTutorialDismissed') !== 'true') {
        document.getElementById('tutorial-panel').hidden = false;
    }
});

document.getElementById('menu-sound').addEventListener('click', (event) => {
    botVoiceEnabled = !botVoiceEnabled;
    localStorage.setItem('botVoiceEnabled', botVoiceEnabled);
    event.currentTarget.textContent = botVoiceEnabled ? 'Son activé' : 'Son coupé';
});

document.getElementById('menu-accessibility').addEventListener('click', (event) => {
    const enabled = !document.body.classList.contains('reduced-motion');
    document.body.classList.toggle('reduced-motion', enabled);
    event.currentTarget.textContent = enabled ? 'Mouvements réduits' : 'Mouvements normaux';
});

document.getElementById('preview-confirm').addEventListener('click', () => {
    if (!activePreviewJobId) return;
    document.getElementById('build-preview-controls').classList.add('is-pending');
    buildPreview?.beginBuild(activePreviewJobId);
    network.sendBotDecision(activePreviewJobId, 'confirm');
});

document.getElementById('preview-cancel').addEventListener('click', () => {
    if (!activePreviewJobId) return;
    document.getElementById('build-preview-controls').classList.add('is-pending');
    network.sendBotDecision(activePreviewJobId, 'cancel');
});

document.getElementById('preview-revise').addEventListener('click', (event) => {
    const row = document.getElementById('preview-revision-row');
    const input = document.getElementById('preview-revision-input');
    const label = document.getElementById('preview-revise-label');
    if (row.hidden) {
        row.hidden = false;
        label.textContent = 'Envoyer';
        event.currentTarget.setAttribute('aria-expanded', 'true');
        input.focus();
        document.exitPointerLock?.();
        return;
    }
    const revision = input.value.trim();
    if (!revision || !activePreviewJobId) return;
    network.sendBotDecision(activePreviewJobId, 'revise', revision);
    input.value = '';
    row.hidden = true;
    label.textContent = 'Modifier';
    event.currentTarget.setAttribute('aria-expanded', 'false');
    document.getElementById('build-preview-controls').classList.add('is-pending');
});

document.getElementById('preview-revision-input').addEventListener('keydown', (event) => {
    if (event.key !== 'Enter') return;
    event.preventDefault();
    document.getElementById('preview-revise').click();
});

function startGame(playerName, accessCode) {
    // Show HUD
    document.getElementById('hud-top-left').style.display = 'block';
    document.getElementById('hud-top-right').style.display = 'flex';
    document.getElementById('crosshair').style.display = 'block';
    document.getElementById('coordinates').style.display = 'block';
    document.getElementById('player-list').style.display = 'none';
    document.getElementById('chat-container').style.display = 'block';
    document.getElementById('bot-status').style.display = 'block';
    document.getElementById('health-bar').style.display = 'block';
    document.getElementById('mode-indicator').style.display = 'block';
    document.getElementById('bot-queue-panel').style.display = 'block';

    // Init modules
    controller = new PlayerController(camera);
    controller.setSensitivity(localStorage.getItem('voxelSensitivity') || '1');
    controller.setFOV(localStorage.getItem('voxelFov') || '70');
    blockInteraction = new BlockInteraction(camera, scene, controller);
    playerManager = new PlayerManager(scene);
    particles = new ParticleSystem(scene);
    environmentFx = new EnvironmentFx(scene, camera);
    worldEvents = new WorldEventSystem(scene);
    worldEvents.setQuality(qualityProfile.eventDetail, qualityProfile.eventDistance);
    shooting = new ShootingSystem(scene, camera, network, particles, audio);
    firstPersonTool = new FirstPersonTool(scene, camera);
    creatureManager = new CreatureManager(scene);
    portalSystem = new PortalSystem(scene);
    buildPreview = new BuildPreview(scene);

    // Local player torch light (modulated by day/night cycle)
    const playerLight = new THREE.PointLight(0xffaa55, 0, 24);
    scene.add(playerLight);
    const warmTorchColor = new THREE.Color(0xffaa55);
    const arcaneTorchColor = new THREE.Color(0x5edfff);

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

    const getFootstepSurface = () => {
        const block = clientWorld.getBlock(
            Math.floor(controller.position.x),
            Math.floor(controller.position.y - 0.05),
            Math.floor(controller.position.z),
        );
        if (block === BLOCK_SAND) return 'sand';
        if (block === BLOCK_WOOD || block === BLOCK_DARK_WOOD) return 'wood';
        if (block === BLOCK_DIAMOND || block === BLOCK_ARCANE_CRYSTAL || block === BLOCK_MOONSTONE || block === BLOCK_LUMINOUS_BRICK) return 'crystal';
        if (block === BLOCK_STONE || block === BLOCK_COBBLESTONE || block === BLOCK_OBSIDIAN || block === BLOCK_RUNE_STONE) return 'stone';
        if (block === BLOCK_GRASS || block === BLOCK_DIRT || block === BLOCK_LEAVES) return 'earth';
        return 'earth';
    };

    controller.onStep = () => {
        audio.footstep(getFootstepSurface(), controller.isSprinting);
        environmentFx?.disturb(controller.position, controller.velocity, biomeAmbience.currentBiome, controller.isSprinting ? 1.35 : 0.8);
    };
    controller.onJump = () => audio.jump();
    controller.onLand = () => {
        audio.land();
        addShake(0.03);
        environmentFx?.disturb(controller.position, controller.velocity, biomeAmbience.currentBiome, 1.7);
    };

    controller.onShoot = (charge) => {
        if (isDead) return;
        if (gameMode === 'portal') return; // No shooting in portal mode
        if (shooting.shoot(charge)) {
            firstPersonTool.kick('shoot', 1 + charge);
            audio.shoot(charge);
            addShake(0.03 + charge * 0.08);
        }
    };

    // ---- Block interaction callbacks ----

    blockInteraction.onBreak = (x, y, z, blockType) => {
        firstPersonTool.kick('break', 1);
        particles.spawnBreak(x, y, z, getBlockTopColor(blockType));
        audio.blockBreak();
        addShake(0.05);
    };

    blockInteraction.onPlace = (x, y, z, blockType) => {
        firstPersonTool.kick('place', 1);
        particles.spawnPlace(x, y, z, getBlockTopColor(blockType));
        audio.blockPlace();
        addShake(0.02);
    };

    blockInteraction.onSelect = () => {
        firstPersonTool.setAccent(getBlockTopColor(blockInteraction.selectedBlock));
        firstPersonTool.kick('select', 1);
        audio.selectBlock();
        showBlockName(blockInteraction.selectedBlock);
    };

    blockInteraction.onTargetChange = () => {};

    const getCreatureInteractionTarget = () => {
        const target = creatureManager.getLookTarget(camera, 4.8);
        if (!target || !blockInteraction.targetBlock) return target;
        const block = blockInteraction.targetBlock;
        const dx = block.x + 0.5 - camera.position.x;
        const dy = block.y + 0.5 - camera.position.y;
        const dz = block.z + 0.5 - camera.position.z;
        const blockDistance = Math.sqrt(dx * dx + dy * dy + dz * dz) - 0.9;
        return blockDistance < target.distance ? null : target;
    };

    blockInteraction.onInteract = () => {
        const target = getCreatureInteractionTarget();
        if (!target) return false;
        network.sendCreatureInteract(target.id);
        firstPersonTool.kick('inspect', 1);
        audio.selectBlock();
        return true;
    };

    blockInteraction.onInspect = (x, y, z, blockType) => {
        if (!INSPECTABLE_BLOCKS.has(blockType)) return;
        if (discovery.inspect(blockType, { x, y, z })) {
            firstPersonTool.kick('inspect', 1);
            network.sendRelicInspect(x, y, z);
            particles.spawnPlace(x, y, z, getBlockTopColor(blockType));
            particles.spawnPlace(x, y + 0.6, z, getBlockTopColor(blockType));
            audio.relicResonance();
            addShake(0.025);
        }
    };

    // Portal shoot callback
    blockInteraction.onPortalShoot = (color) => {
        if (isDead) return;
        network.sendPortalShoot(color);
        firstPersonTool.kick('portal', 1);
        audio.portalShoot(color);
        addShake(0.02);
    };

    // Mode toggle callback (TAB)
    controller.onModeToggle = () => {
        gameMode = gameMode === 'creation' ? 'portal' : 'creation';
        blockInteraction.gameMode = gameMode;
        firstPersonTool.setMode(gameMode);
        network.sendModeSwitch(gameMode);
        updateModeIndicator();
        audio.modeSwitch();
    };

    // Chat and relic pulse shortcuts
    document.addEventListener('keydown', (e) => {
        if (e.target.tagName === 'INPUT') return;
        if (e.code === 'KeyT' && !chat.isOpen) {
            e.preventDefault();
            chat.open();
        }
        if (e.code === 'KeyR' && document.pointerLockElement && !chat.isOpen && !isDead) {
            if (e.repeat) return;
            e.preventDefault();
            network.sendRelicPulse();
        }
    });

    // ---- Network handlers ----

    network.on('welcome', (msg) => {
        myPlayerId = msg.id;
        controller.position.set(msg.x, msg.y, msg.z);
        controller.syncCamera();
        setLoadingStep('world', 'Génération du cercle d’arrivée…', 18);
        if (msg.hp !== undefined) updateHealthBar(msg.hp, msg.max_hp);

        // Day/night cycle
        if (msg.day_night_cycle) {
            skyManager.setEnabled(true);
            skyManager.setTime(msg.world_time || 0.5);
            weather.setTime(msg.world_time || 0.5);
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

        if (msg.relic_fragment_count !== undefined) {
            updateRelicCounter(msg.relic_fragment_count);
        }
        if (msg.secret_echo_count !== undefined) {
            updateSecretCounter(msg.secret_echo_count);
        }
        if (msg.world_echo_count !== undefined) {
            updateWorldEchoCounter(msg.world_echo_count);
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
        weather.setTime(msg.time);
    });

    network.on('chunk_binary', (msg) => {
        clientWorld.loadChunkBytes(msg.cx, msg.cz, msg.blocks, msg.metadata, msg.biomes);
        const key = chunkKey(msg.cx, msg.cz);
        if (!spawnNetworkComplete) spawnChunkKeys.add(key);
        queueChunkMeshRebuild(msg.cx, msg.cz, true);
        queueChunkMeshRebuild(msg.cx - 1, msg.cz);
        queueChunkMeshRebuild(msg.cx + 1, msg.cz);
        queueChunkMeshRebuild(msg.cx, msg.cz - 1);
        queueChunkMeshRebuild(msg.cx, msg.cz + 1);
    });

    network.on('chunk_stream', (msg) => {
        const ratio = msg.total > 0 ? msg.loaded / msg.total : 1;
        if (msg.phase !== 'spawn') return;
        setLoadingStep(
            ratio < 0.8 ? 'world' : 'render',
            msg.complete ? 'Le passage est stabilisé.' : `Préparation du terrain · ${msg.loaded}/${msg.total}`,
            18 + ratio * 78,
        );
        if (!msg.complete) return;
        spawnNetworkComplete = true;
        spawnStreamComplete = true;
        loadingScreen.dataset.state = 'ready';
        loadingProgress.hidden = false;
        loadingProgressBar.style.width = '100%';
        loadingDetail.textContent = 'Le monde est prêt.';
        document.querySelectorAll('.loading-steps span').forEach(el => {
            el.classList.remove('active');
            el.classList.add('complete');
        });
        readyBtn.hidden = false;
        // The server has finished sending the playable ring, but the browser
        // still receives meshes through a small frame budget. Do not reveal
        // the play button until those first chunks are actually renderable.
        spawnStreamComplete = false;
        readyBtn.hidden = true;
        setLoadingStep('render', 'Assemblage des reliefs et de la végétation…', 96);
        updateSpawnReadiness();
    });

    network.on('chunk_unload', (msg) => {
        // Keep chunk data in cache, only detach mesh from scene
        clientWorld.unloadChunk(msg.cx, msg.cz);
        const key = chunkKey(msg.cx, msg.cz);
        urgentChunkMeshQueue.delete(key);
        backgroundChunkMeshQueue.delete(key);
        cacheChunkMesh(msg.cx, msg.cz);
    });

    network.on('block_update', (msg) => {
        if (msg.water_level !== undefined) {
            clientWorld.setWaterData(msg.x, msg.y, msg.z, msg.block_type, msg.water_level);
        } else {
            clientWorld.setBlock(msg.x, msg.y, msg.z, msg.block_type);
        }

        const { cx, cz, lx, lz } = worldToChunk(msg.x, msg.z);
        queueChunkMeshRebuild(cx, cz, true);
        if (lx === 0) queueChunkMeshRebuild(cx - 1, cz, true);
        if (lx === CHUNK_WIDTH - 1) queueChunkMeshRebuild(cx + 1, cz, true);
        if (lz === 0) queueChunkMeshRebuild(cx, cz - 1, true);
        if (lz === CHUNK_DEPTH - 1) queueChunkMeshRebuild(cx, cz + 1, true);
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
            queueChunkMeshRebuild(cx, cz, true);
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
            queueChunkMeshRebuild(cx, cz, true);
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
            queueChunkMeshRebuild(cx, cz, true);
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

    network.on('bot_queue_update', (msg) => {
        const panelState = document.getElementById('bot-queue-state');
        const empty = document.getElementById('bot-queue-empty');
        const active = document.getElementById('bot-active-job');
        const queued = document.getElementById('bot-queued-job');
        const activeJob = msg.active;
        panelState.textContent = activeJob ? statusLabel(activeJob.status) : 'Disponible';
        empty.hidden = Boolean(activeJob || msg.queued?.length);
        active.hidden = !activeJob;
        if (activeJob) {
            const activeTitle = document.getElementById('bot-active-title');
            activeTitle.textContent = activeJob.design_title || activeJob.prompt;
            activeTitle.title = activeJob.prompt;
            document.getElementById('bot-active-detail').textContent = [
                activeJob.owner_name,
                activeJob.biome_name,
                statusLabel(activeJob.status),
            ].filter(Boolean).join(' · ');
            const progress = document.getElementById('bot-active-progress');
            progress.style.width = activeJob.status === 'building' ? progress.style.width :
                ({ queued: '8%', planning: '24%', preview: '50%', completed: '100%' }[activeJob.status] || '12%');
        }
        const firstQueued = msg.queued?.[0];
        queued.hidden = !firstQueued;
        if (firstQueued) {
            document.getElementById('bot-queued-title').textContent = `${firstQueued.owner_name} · ${firstQueued.prompt}`;
        }
    });

    network.on('bot_job_progress', (msg) => {
        const ratio = msg.total ? msg.placed / msg.total : 0;
        document.getElementById('bot-active-progress').style.width = `${Math.round(ratio * 100)}%`;
        document.getElementById('bot-active-detail').textContent = `Construction · ${msg.placed}/${msg.total} blocs`;
        const impact = buildPreview.setProgress(msg.job_id, msg.placed, msg.total);
        if (impact) {
            particles.spawnPlace(impact.x, impact.y, impact.z, 0x63e6ff);
            particles.spawnPlace(impact.x, impact.y + 0.35, impact.z, 0xffc96b);
            audio.blockPlace();
            addShake(0.012);
        }
    });

    network.on('bot_preview', (msg) => {
        activePreviewJobId = msg.job_id;
        buildPreview.show(msg.job_id, msg.blocks);
        const controls = document.getElementById('build-preview-controls');
        controls.classList.remove('is-pending');
        controls.hidden = msg.owner_id !== myPlayerId;
        const projectLabel = document.getElementById('preview-project-label');
        projectLabel.textContent = msg.design_title || msg.prompt;
        projectLabel.title = msg.prompt;
        document.getElementById('preview-project-context').textContent = msg.biome_name || 'Projection arcanique';
        document.getElementById('preview-revision-row').hidden = true;
        document.getElementById('preview-revise-label').textContent = 'Modifier';
        document.getElementById('preview-revise').setAttribute('aria-expanded', 'false');
        chat.addMessage(null, `${msg.owner_name} examine l'aperçu de « ${msg.prompt} »`, true);
    });

    network.on('bot_preview_clear', (msg) => {
        if (msg.reason === 'confirm') {
            buildPreview.beginBuild(msg.job_id);
        } else {
            buildPreview.clear(msg.job_id);
        }
        if (activePreviewJobId === msg.job_id) activePreviewJobId = null;
        const controls = document.getElementById('build-preview-controls');
        controls.hidden = true;
        controls.classList.remove('is-pending');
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
        controller.syncCamera();
        updateHealthBar(msg.hp, myMaxHp);
    });

    network.on('teleport', (msg) => {
        controller.position.set(msg.x, msg.y, msg.z);
        controller.velocity.set(0, 0, 0);
        controller.syncCamera();
    });

    network.on('position_correction', (msg) => {
        controller.position.set(msg.x, msg.y, msg.z);
        controller.velocity.set(0, 0, 0);
        if (msg.yaw !== undefined) controller.yaw = msg.yaw;
        if (msg.pitch !== undefined) controller.pitch = msg.pitch;
        controller.syncCamera();
    });

    // ---- Creature handlers ----

    network.on('creature_spawn', (msg) => {
        creatureManager.addCreature(msg.id, msg.creature_type, msg.x, msg.y, msg.z, msg.yaw, msg.color_variant, msg.biome);
    });

    network.on('creature_updates', (msg) => {
        for (const c of msg.creatures) {
            if (!creatureManager.creatures.has(c.id)) {
                creatureManager.addCreature(c.id, c.type, c.x, c.y, c.z, c.yaw, c.color_variant, c.biome);
            } else {
                const previousState = creatureManager.creatures.get(c.id)?.state;
                creatureManager.updateCreature(c.id, c.x, c.y, c.z, c.yaw, c.drowned, c.state);
                if (c.state && c.state !== previousState && !c.drowned) {
                    const dx = c.x - camera.position.x;
                    const dz = c.z - camera.position.z;
                    const distance = Math.hypot(dx, c.y - camera.position.y, dz);
                    const horizontalDistance = Math.max(0.01, Math.hypot(dx, dz));
                    const rightX = Math.cos(controller.yaw);
                    const rightZ = -Math.sin(controller.yaw);
                    audio.creatureVoice({
                        id: c.id,
                        type: c.type,
                        state: c.state,
                        biome: c.biome,
                        distance,
                        pan: (dx * rightX + dz * rightZ) / horizontalDistance,
                    });
                }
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
                const value = el.querySelector('strong');
                if (value) value.textContent = rabbitKills;
                el.style.display = 'flex';
                el.classList.remove('bump');
                void el.offsetWidth;
                el.classList.add('bump');
                setTimeout(() => el.classList.remove('bump'), 200);
            }
        }
    });

    network.on('creature_response', (msg) => {
        creatureManager.markInteracted(msg.id, Boolean(msg.accepted));
        discovery.announce(
            msg.accepted ? 'Lien arcanique' : 'Mise en garde',
            msg.name || 'Créature arcanique',
            msg.message || '',
        );
        const position = creatureManager.getCreaturePosition(msg.id);
        if (msg.accepted && position) {
            particles.spawnPlace(position.x, position.y + 0.35, position.z, 0x64e9ff);
            audio.relicResonance();
        } else {
            audio.portalFizzle();
            addShake(0.018);
        }
    });

    network.on('error', (msg) => {
        if (!gameReady) {
            setJoinError(msg.message || 'Connexion refusée.');
            return;
        }
        chat.addMessage(null, msg.message || 'Action refusée par le serveur.', true);
    });

    network.on('protocol_error', (msg) => {
        if (!gameReady) setJoinError(msg.message);
        else chat.addMessage(null, msg.message, true);
    });

    network.on('connection_state', (msg) => {
        if (msg.state === 'connected') {
            setLoadingStep('connection', 'Passage sécurisé ouvert.', 12);
        } else if ((msg.state === 'disconnected' || msg.state === 'error') && gameReady) {
            document.getElementById('connection-overlay').hidden = false;
        } else if ((msg.state === 'disconnected' || msg.state === 'error') && !joinError.textContent) {
            setJoinError('Impossible de rejoindre le monde. Vérifie le serveur et le code.');
        }
    });

    // ---- Bot kill counter handler ----
    network.on('bot_kill_count', (msg) => {
        updateBotKillCounter(msg.count);
    });

    // ---- Diamond handlers ----
    network.on('diamond_collected', (msg) => {
        updateDiamondCounter(msg.count);
    });

    network.on('relic_reward', (msg) => {
        updateRelicCounter(msg.count, Boolean(msg.awarded));
        const secret = msg.secret;
        if (secret?.unlocked) updateSecretCounter(secret.count, secret.total, Boolean(secret.awakened));
        if (secret?.awakened) {
            updateHealthBar(msg.hp, msg.max_hp);
            const reactions = secret.reactions || {};
            const livingCount = (reactions.guardians || 0) + (reactions.passive || 0) + (reactions.predators || 0);
            discovery.announce(
                'Secret de biome éveillé',
                secret.title,
                livingCount > 0
                    ? `Écho ${secret.count}/${secret.total} · ${livingCount} être${livingCount > 1 ? 's ont' : ' a'} répondu · vitalité ${msg.max_hp}.`
                    : `Écho ${secret.count}/${secret.total} · vitalité maximale portée à ${msg.max_hp}.`,
                6200,
            );
            firstPersonTool.kick('inspect', 1.45);
            audio.secretAwakening(msg.biome);
            addShake(0.055);
            return;
        }
        if (msg.awarded) {
            const hint = secret?.eligible && !secret.unlocked ? ` ${secret.hint}` : '';
            discovery.announce(
                'Mémoire restaurée',
                'Fragment de vestige +1',
                `${msg.count} site${msg.count > 1 ? 's' : ''} arcanique${msg.count > 1 ? 's' : ''} répertorié${msg.count > 1 ? 's' : ''}.${hint}`,
                hint ? 7200 : 4400,
            );
            particles.spawnPlace(msg.x, msg.y + 0.8, msg.z, 0x77eaff);
            return;
        }
        if (secret?.eligible && !secret.unlocked) {
            discovery.announce(
                secret.ready ? 'Écho accessible' : 'Écho dormant',
                secret.title,
                secret.ready ? 'Le vestige répond. Examinez son coeur une nouvelle fois.' : secret.hint,
                5600,
            );
        }
    });

    network.on('secret_echo', (msg) => {
        const distance = Math.hypot(camera.position.x - msg.x, camera.position.y - msg.y, camera.position.z - msg.z);
        if (distance > 52) return;
        discovery.castPulse(msg, false);
        environmentFx?.pulse(msg, Number(msg.radius || 13), msg.biome);
        triggerVegetationPulse(msg, Number(msg.radius || 13), performance.now() / 1000);
        particles.spawnPlace(msg.x, msg.y + 0.25, msg.z, 0xffd477);
        particles.spawnPlace(msg.x, msg.y + 0.9, msg.z, 0xc287ff);
    });

    const worldEventSpatial = (msg) => {
        const dx = Number(msg.x) - camera.position.x;
        const dy = Number(msg.y) - camera.position.y;
        const dz = Number(msg.z) - camera.position.z;
        const horizontal = Math.max(0.01, Math.hypot(dx, dz));
        const rightX = Math.cos(controller.yaw);
        const rightZ = -Math.sin(controller.yaw);
        return {
            distance: Math.hypot(dx, dy, dz),
            pan: (dx * rightX + dz * rightZ) / horizontal,
        };
    };

    network.on('world_event_snapshot', (msg) => {
        worldEvents?.snapshot(msg.events || []);
    });

    network.on('world_event_spawn', (msg) => {
        worldEvents?.spawn(msg);
        const spatial = worldEventSpatial(msg);
        if (spatial.distance > 78) return;
        discovery.announce('Phénomène fugitif', msg.title, msg.hint, 6200);
        audio.worldWhisper(msg.biome, false, spatial.pan);
    });

    network.on('world_event_end', (msg) => {
        worldEvents?.end(msg.id);
    });

    network.on('world_event_reward', (msg) => {
        updateWorldEchoCounter(msg.count, true);
        updateHealthBar(msg.hp, msg.max_hp);
    });

    network.on('world_event_resolved', (msg) => {
        worldEvents?.resolve(msg);
        const spatial = worldEventSpatial(msg);
        if (spatial.distance > 90) return;
        const participants = Number(msg.participants) || 1;
        discovery.announce(
            'Écho sauvage éveillé',
            msg.title,
            `${msg.resolved_text} ${participants} explorateur${participants > 1 ? 's partagent' : ' partage'} cette mémoire.`,
            6800,
        );
        environmentFx?.pulse(msg, 14, msg.biome);
        triggerVegetationPulse(msg, 14, performance.now() / 1000);
        particles.spawnPlace(msg.x, msg.y + 0.3, msg.z, [0xffd36a, 0x57f6c7, 0xb47cff, 0x68eaff, 0xff713d][msg.biome] || 0x66eaff);
        audio.worldWhisper(msg.biome, true, spatial.pan);
        if (msg.resolver_id === myPlayerId) addShake(0.05);
    });

    network.on('arcane_pulse', (msg) => {
        const local = msg.player_id === myPlayerId;
        const distance = Math.hypot(camera.position.x - msg.x, camera.position.y - msg.y, camera.position.z - msg.z);
        if (!local && distance > Number(msg.radius || 28) * 1.8) return;
        discovery.castPulse(msg, local);
        environmentFx?.pulse(msg, Number(msg.radius || 28), msg.biome);
        triggerVegetationPulse(msg, Number(msg.radius || 28), performance.now() / 1000);
        if (local) {
            firstPersonTool.kick('inspect', 1.3);
            audio.relicResonance();
            addShake(0.045);
        }
        particles.spawnPlace(msg.x, msg.y + 0.25, msg.z, 0x66eaff);
        particles.spawnPlace(msg.x, msg.y + 1.1, msg.z, 0xb27cff);
    });

    network.on('relic_pulse_result', (msg) => {
        const nowSeconds = performance.now() / 1000;
        if (!msg.accepted) {
            if (msg.reason === 'locked') {
                discovery.announce(
                    'Pouvoir verrouillé',
                    'Aucun fragment accordé',
                    'Examinez d’abord le cœur runique d’un vestige.',
                );
            } else if (msg.reason === 'cooldown') {
                relicPulseReadyAt = nowSeconds + Number(msg.remaining || 0);
            }
            updateRelicPulseStatus(nowSeconds);
            return;
        }
        relicPulseReadyAt = nowSeconds + Number(msg.cooldown || 14);
        if (msg.world_event) {
            updateRelicPulseStatus(nowSeconds);
            return;
        }
        const reactions = msg.reactions || {};
        const total = (reactions.guardians || 0) + (reactions.passive || 0) + (reactions.predators || 0);
        discovery.announce(
            'Onde de résonance',
            'Le biome vous répond',
            total > 0
                ? `${total} créature${total > 1 ? 's ont' : ' a'} réagi à l’impulsion.`
                : 'Les vestiges proches sont révélés pendant quelques secondes.',
            4200,
        );
        updateRelicPulseStatus(nowSeconds);
    });

    network.on('block_damage', (msg) => {
        // Update metadata locally for progressive damage visual, then rebuild chunk
        clientWorld.setDiamondDamage(msg.x, msg.y, msg.z, msg.damage);
        const { cx, cz } = worldToChunk(msg.x, msg.z);
        queueChunkMeshRebuild(cx, cz, true);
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
    network.connect(playerName, accessCode, qualityProfile.viewRadius);

    // ---- Game loop ----

    const crosshair = document.getElementById('crosshair');
    const interactionPromptElement = document.getElementById('interaction-prompt');
    const coordinatesDisplay = document.getElementById('coordinates');
    const flyIndicator = document.getElementById('fly-indicator');
    const flashDirection = new THREE.Vector3();
    let cachedCreatureTarget = null;
    let nextInteractionScanAt = 0;
    let nextHudRefreshAt = 0;
    let nextChunkLodAt = 0;
    let lastTime = performance.now();
    let moveTimer = 0;

    function animate(now) {
        requestAnimationFrame(animate);
        const rawFrameMs = now - lastTime;
        const dt = Math.min(rawFrameMs / 1000, 0.1);
        lastTime = now;
        updateAdaptiveQuality(rawFrameMs, now);
        processChunkMeshQueue(qualityProfile.meshBudgetMs);
        if (chunkLodDirty || now >= nextChunkLodAt) {
            updateChunkLod(camera.position);
            nextChunkLodAt = now + 250;
            chunkLodDirty = false;
        }

        // Update game systems
        if (!chat.isOpen && !isDead) {
            controller.update(dt);
        }
        blockInteraction.update();
        const interactionPrompt = interactionPromptElement;
        if (interactionPrompt) {
            if (now >= nextInteractionScanAt) {
                cachedCreatureTarget = getCreatureInteractionTarget();
                nextInteractionScanAt = now + 100;
            }
            const creatureTarget = cachedCreatureTarget;
            const blockTarget = blockInteraction.targetBlock;
            const blockType = blockTarget
                ? clientWorld.getBlock(blockTarget.x, blockTarget.y, blockTarget.z)
                : BLOCK_AIR;
            const canInspectBlock = blockTarget && INSPECTABLE_BLOCKS.has(blockType);
            interactionPrompt.hidden = !document.pointerLockElement || (!creatureTarget && !canInspectBlock);
            const label = interactionPrompt.querySelector('span');
            if (label) label.textContent = creatureTarget ? `Approcher · ${creatureTarget.name}` : 'Examiner';
        }
        playerManager.animate(dt);
        creatureManager.animate(dt, skyManager.nightFactor, camera.position);
        worldEvents?.update(
            dt,
            now / 1000,
            camera.position,
            document.body.classList.contains('reduced-motion'),
        );
        particles.update(dt);
        shooting.update(dt);
        firstPersonTool.update(dt, controller, controller.shootCharge, discovery.resonanceStrength);
        updateRelicPulseStatus(now / 1000);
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
        const resonance = discovery.resonanceStrength;
        bloomPass.strength = 0.36 + skyManager.nightFactor * 0.15 + resonance * 0.22;
        bloomPass.radius = 0.34 + resonance * 0.10;
        playerLight.color.copy(warmTorchColor).lerp(arcaneTorchColor, resonance);
        playerLight.intensity = nf * 2.5 + resonance * 3.4;
        playerLight.distance = 8 + nf * 20 + resonance * 12;

        // Flashlight: spotlight pointing in look direction
        flashlight.position.copy(camera.position);
        flashlight.color.copy(warmTorchColor).lerp(arcaneTorchColor, resonance * 0.8);
        flashlight.intensity = nf * 4.0 + resonance * 2.2;
        flashlight.distance = 10 + nf * 40 + resonance * 15;
        flashDirection.set(0, 0, -1).applyQuaternion(camera.quaternion).multiplyScalar(10);
        flashlight.target.position.copy(camera.position).add(flashDirection);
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

        if (now >= nextHudRefreshAt) {
            nextHudRefreshAt = now + 100;
            const pos = controller.position;
            if (coordinatesDisplay) {
                coordinatesDisplay.textContent =
                    `X: ${pos.x.toFixed(1)}  Y: ${pos.y.toFixed(1)}  Z: ${pos.z.toFixed(1)}`;
            }
            if (flyIndicator) {
                flyIndicator.style.display = controller.flyMode ? 'block' : 'none';
                flyIndicator.textContent = 'VOL [ALT]';
            }
            updateModeIndicator();
        }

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
        biomeAmbience.update(dt, isUnderwater);
        atmosphere.setBiome(biomeAmbience.currentBiome);
        weather.setBiome(biomeAmbience.currentBiome);
        atmosphere.update(dt, now / 1000, skyManager.nightFactor, skyManager.currentTime);
        weather.update(dt, now / 1000);
        const reducedMotion = document.body.classList.contains('reduced-motion');
        const weatherState = weather.getEnvironmentState();
        audio.updateAmbience({
            biome: biomeAmbience.currentBiome,
            weather: weatherState.id,
            nightFactor: skyManager.nightFactor,
            underwater: isUnderwater,
        });
        environmentFx?.update(dt, now / 1000, {
            biome: biomeAmbience.currentBiome,
            nightFactor: skyManager.nightFactor,
            weather: weatherState,
            reducedMotion,
            underwater: isUnderwater,
        });
        updateVegetationDynamics(
            now / 1000,
            controller.position,
            controller.velocity,
            weatherState.wind,
            reducedMotion,
        );
        if (gameStarted) discovery.update(now / 1000, skyManager.nightFactor);

        updateWaterTime(now / 1000);
        updateMagicGlow(now / 1000, skyManager.nightFactor);
        buildPreview?.update(now / 1000);
        if (qualityProfile.bloom) composer.render(dt);
        else renderer.render(scene, camera);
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
    const iconEl = document.createElement('span');
    iconEl.className = 'status-icon';
    iconEl.textContent = icon;
    entry.appendChild(iconEl);
    entry.appendChild(document.createTextNode(String(description || '')));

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

function statusLabel(status) {
    return ({
        queued: 'En attente', planning: 'Imagine le projet', preview: 'Aperçu à valider',
        building: 'Construction', completed: 'Terminé', cancelled: 'Annulé',
        undoing: 'Restauration', undone: 'Restauré', failed: 'Échec',
    })[status] || status;
}

// ---- Chunk mesh management ----

function queueChunkMeshRebuild(cx, cz, urgent = false) {
    const key = chunkKey(cx, cz);
    const entry = { cx, cz };
    if (urgent) {
        backgroundChunkMeshQueue.delete(key);
        urgentChunkMeshQueue.set(key, entry);
    } else if (!urgentChunkMeshQueue.has(key)) {
        backgroundChunkMeshQueue.set(key, entry);
    }
}

function takeQueuedChunk(queue) {
    const iterator = queue.entries().next();
    if (iterator.done) return null;
    const [key, entry] = iterator.value;
    queue.delete(key);
    return { key, ...entry };
}

function processChunkMeshQueue(budgetMs = 4) {
    const startedAt = performance.now();
    let processed = 0;
    while (urgentChunkMeshQueue.size > 0 || backgroundChunkMeshQueue.size > 0) {
        const entry = takeQueuedChunk(
            urgentChunkMeshQueue.size > 0 ? urgentChunkMeshQueue : backgroundChunkMeshQueue
        );
        if (!entry) break;
        if (clientWorld.hasChunk(entry.cx, entry.cz)) rebuildChunkMesh(entry.cx, entry.cz);
        spawnChunkKeys.delete(entry.key);
        processed += 1;
        if (processed >= 1 && performance.now() - startedAt >= budgetMs) break;
    }
    updateSpawnReadiness();
}

function applyChunkLod(group, cameraPosition) {
    const centerX = group.position.x + CHUNK_WIDTH * 0.5;
    const centerZ = group.position.z + CHUNK_DEPTH * 0.5;
    const dx = centerX - cameraPosition.x;
    const dz = centerZ - cameraPosition.z;
    const distanceSq = dx * dx + dz * dz;
    const vegetationSq = qualityProfile.vegetationDistance ** 2;
    const propsSq = qualityProfile.propDistance ** 2;
    const magicSq = qualityProfile.magicDistance ** 2;
    const haloSq = (qualityProfile.magicDistance * 0.78) ** 2;
    const shadowSq = qualityProfile.shadowDistance ** 2;

    for (const child of group.children) {
        const layer = child.userData.chunkLayer;
        if (layer === 'vegetation') child.visible = distanceSq <= vegetationSq;
        else if (layer === 'props') child.visible = distanceSq <= propsSq;
        else if (layer === 'glowProps' || layer === 'magic') child.visible = distanceSq <= magicSq;
        else if (layer === 'magicHalo') child.visible = distanceSq <= haloSq;
        else child.visible = true;

        if (layer === 'solid' || layer === 'props') {
            child.castShadow = qualityProfile.shadows && distanceSq <= shadowSq;
        }
    }
}

function updateChunkLod(cameraPosition) {
    for (const group of chunkMeshes.values()) applyChunkLod(group, cameraPosition);
}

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
        applyChunkLod(mesh, camera.position);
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
        if (chunkMeshCache.size > MAX_CHUNK_MESH_CACHE) {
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
        keyLabel.textContent = i < 9 ? i + 1 : '↕';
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
    applyRenderResolution();
});

// ---- Pause, onboarding and accessibility ----

const pauseScreen = document.getElementById('pause-screen');
const sensitivitySetting = document.getElementById('sensitivity-setting');
const fovSetting = document.getElementById('fov-setting');
const qualitySetting = document.getElementById('quality-setting');
const volumeSetting = document.getElementById('volume-setting');
const reducedMotionSetting = document.getElementById('reduced-motion-setting');

sensitivitySetting.value = localStorage.getItem('voxelSensitivity') || '1';
fovSetting.value = localStorage.getItem('voxelFov') || '70';
qualitySetting.value = qualityMode;
volumeSetting.value = localStorage.getItem('voxelVolume') || '0.7';
reducedMotionSetting.checked = localStorage.getItem('voxelReducedMotion') === 'true';
document.body.classList.toggle('reduced-motion', reducedMotionSetting.checked);

sensitivitySetting.addEventListener('input', () => {
    localStorage.setItem('voxelSensitivity', sensitivitySetting.value);
    controller?.setSensitivity(sensitivitySetting.value);
});
fovSetting.addEventListener('input', () => {
    localStorage.setItem('voxelFov', fovSetting.value);
    controller?.setFOV(fovSetting.value);
});
qualitySetting.addEventListener('change', () => {
    applyQualityProfile(qualitySetting.value, true);
});
volumeSetting.addEventListener('input', () => {
    localStorage.setItem('voxelVolume', volumeSetting.value);
    audio.setMasterVolume(volumeSetting.value);
});
reducedMotionSetting.addEventListener('change', () => {
    localStorage.setItem('voxelReducedMotion', String(reducedMotionSetting.checked));
    document.body.classList.toggle('reduced-motion', reducedMotionSetting.checked);
});

document.addEventListener('pointerlockchange', () => {
    const interactionPrompt = document.getElementById('interaction-prompt');
    if (interactionPrompt && !document.pointerLockElement) interactionPrompt.hidden = true;
    if (!gameReady || document.pointerLockElement || chat.isOpen || isDead) return;
    pauseScreen.hidden = false;
});
document.getElementById('resume-btn').addEventListener('click', () => {
    pauseScreen.hidden = true;
    requestGamePointerLock();
});
document.getElementById('tutorial-close').addEventListener('click', () => {
    document.getElementById('tutorial-panel').hidden = true;
    localStorage.setItem('voxelTutorialDismissed', 'true');
});
document.getElementById('reload-btn').addEventListener('click', () => location.reload());
