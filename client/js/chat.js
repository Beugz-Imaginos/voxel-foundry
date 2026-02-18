/**
 * Chat UI: send/receive messages, toggle with T key.
 */

import { network } from './network.js';

class Chat {
    constructor() {
        this.messagesEl = document.getElementById('chat-messages');
        this.inputEl = document.getElementById('chat-input');
        this.isOpen = false;

        this.inputEl.addEventListener('keydown', (e) => {
            e.stopPropagation(); // prevent WASD while typing
            if (e.key === 'Enter') {
                const text = this.inputEl.value.trim();
                if (text) {
                    network.sendChat(text);
                }
                this.close();
            }
            if (e.key === 'Escape') {
                this.close();
            }
        });

        // Also stop keyup propagation to prevent stuck keys
        this.inputEl.addEventListener('keyup', (e) => {
            e.stopPropagation();
        });
    }

    open() {
        this.isOpen = true;
        // Exit pointer lock FIRST, then focus the input after a short delay
        document.exitPointerLock();
        this.inputEl.style.display = 'block';
        this.inputEl.value = '';
        // Small delay to let the browser process pointer lock release
        setTimeout(() => {
            this.inputEl.focus();
        }, 50);
    }

    close() {
        this.isOpen = false;
        this.inputEl.style.display = 'none';
        this.inputEl.blur();
    }

    addMessage(sender, text, isSystem = false) {
        const div = document.createElement('div');
        if (isSystem) {
            div.className = 'chat-system';
            div.textContent = text;
        } else {
            const isBot = sender && sender.startsWith('[BOT]');
            div.className = isBot ? 'chat-message chat-bot' : 'chat-message';
            const strong = document.createElement('strong');
            strong.textContent = sender + ': ';
            if (isBot) strong.style.color = '#FFD700';
            div.appendChild(strong);
            div.appendChild(document.createTextNode(text));
        }
        this.messagesEl.appendChild(div);
        this.messagesEl.scrollTop = this.messagesEl.scrollHeight;

        // Reset fade animation when chat is active
        if (this.isOpen) {
            div.style.animation = 'none';
        }

        // Keep max 50 messages
        while (this.messagesEl.children.length > 50) {
            this.messagesEl.removeChild(this.messagesEl.firstChild);
        }
    }
}

export const chat = new Chat();
