/**
 * Continuous voice recognition with wake-word detection.
 * Uses Web Speech API (webkitSpeechRecognition) — Chrome/Edge only.
 * Listens continuously; when the bot's name is detected, sends the
 * full transcript as a chat message via the existing network layer.
 */

import { network } from './network.js';
import { chat } from './chat.js';

class VoiceRecognition {
    constructor() {
        this.recognition = null;
        this.enabled = false;
        this.listening = false;
        this.botName = null;
        this.wakeWords = [];
        this.statusEl = null;
        this.supported = !!(window.SpeechRecognition || window.webkitSpeechRecognition);
    }

    /**
     * Set the bot name (received from server welcome message).
     * Extracts simplified wake words for matching.
     */
    setBotName(fullName) {
        this.botName = fullName;
        // "[BOT] Compagnon" -> ["compagnon", "bot"]
        const cleaned = fullName.replace(/[\[\]]/g, '').toLowerCase();
        const parts = cleaned.split(/\s+/).filter(w => w.length > 2);
        this.wakeWords = [...new Set([...parts, 'bot', 'companion', 'compagnon'])];
    }

    /**
     * Initialize the speech recognition engine.
     * @param {HTMLElement} statusEl - Element used for visual feedback
     */
    init(statusEl) {
        if (!this.supported) return;

        this.statusEl = statusEl;

        const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
        this.recognition = new SpeechRecognition();
        this.recognition.continuous = true;
        this.recognition.interimResults = true;
        this.recognition.lang = 'fr-FR';
        this.recognition.maxAlternatives = 1;

        this.recognition.onresult = (event) => this._onResult(event);
        this.recognition.onend = () => this._onEnd();
        this.recognition.onerror = (event) => this._onError(event);
        this.recognition.onstart = () => {
            this.listening = true;
            this._updateUI('listening');
        };
    }

    toggle() {
        if (!this.supported || !this.recognition) return;
        if (this.enabled) {
            this.stop();
        } else {
            this.start();
        }
    }

    start() {
        if (!this.recognition || this.enabled) return;
        this.enabled = true;
        try {
            this.recognition.start();
        } catch (e) {
            // Already started
        }
        localStorage.setItem('micEnabled', 'true');
    }

    stop() {
        if (!this.recognition) return;
        this.enabled = false;
        this.listening = false;
        try {
            this.recognition.stop();
        } catch (e) { /* ignore */ }
        this._updateUI('off');
        localStorage.setItem('micEnabled', 'false');
    }

    _onResult(event) {
        for (let i = event.resultIndex; i < event.results.length; i++) {
            const result = event.results[i];
            const transcript = result[0].transcript.toLowerCase().trim();

            if (result.isFinal) {
                // Check if any wake word is in the transcript
                const hasWakeWord = this.wakeWords.some(w => transcript.includes(w));
                if (hasWakeWord) {
                    const message = result[0].transcript.trim();
                    if (message.length > 0) {
                        network.sendChat(message);
                        chat.addMessage(null, `\u{1F3A4} ${message}`, true);
                        this._updateUI('sent');
                        setTimeout(() => {
                            if (this.enabled) this._updateUI('listening');
                        }, 1500);
                    }
                }
            } else {
                // Interim: visual feedback that speech is being heard
                this._updateUI('hearing');
            }
        }
    }

    _onEnd() {
        this.listening = false;
        // Auto-restart: Chrome stops after silence periods
        if (this.enabled) {
            setTimeout(() => {
                if (this.enabled) {
                    try {
                        this.recognition.start();
                    } catch (e) { /* ignore */ }
                }
            }, 300);
        } else {
            this._updateUI('off');
        }
    }

    _onError(event) {
        // 'no-speech' and 'aborted' are expected in continuous mode
        if (event.error === 'no-speech' || event.error === 'aborted') {
            return;
        }
        console.warn('Speech recognition error:', event.error);
        if (event.error === 'not-allowed') {
            this.enabled = false;
            this._updateUI('off');
        }
    }

    _updateUI(state) {
        if (!this.statusEl) return;
        // Remove all mic- classes
        this.statusEl.classList.remove('mic-listening', 'mic-hearing', 'mic-sent', 'mic-off');
        this.statusEl.classList.add('mic-' + state);
    }
}

export const voiceRecognition = new VoiceRecognition();
