// Pulse Terminal & Bot Command Center Module

        let botThinkingId = null;
        let botThinkingTimer = null;
        let botAbortController = null;

        function showThinkingLoader(initialText = 'Sedang memproses...') {
            if (botThinkingId) {
                removeMessage(botThinkingId);
                botThinkingId = null;
            }
            if (botThinkingTimer) {
                clearInterval(botThinkingTimer);
                botThinkingTimer = null;
            }

            const container = document.getElementById('bot-messages');
            const msgEl = document.createElement('div');
            msgEl.className = 'message thinking';
            const id = 'msg-thinking-' + Date.now();
            msgEl.id = id;

            msgEl.innerHTML = `
                <span class="fios-pulse-ring"></span>
                <span id="thinking-status-text">${initialText}</span>
                <span id="thinking-timer-badge" style="font-family: monospace; font-size: 0.78rem; opacity: 0.85; background: rgba(255,255,255,0.08); padding: 2px 6px; border-radius: 4px;">0.0s</span>
            `;

            container.appendChild(msgEl);
            container.scrollTop = container.scrollHeight;
            botThinkingId = id;

            const startTime = Date.now();
            botThinkingTimer = setInterval(() => {
                const elapsed = ((Date.now() - startTime) / 1000).toFixed(1);
                const timerBadge = document.getElementById('thinking-timer-badge');
                const statusText = document.getElementById('thinking-status-text');
                if (timerBadge) {
                    timerBadge.innerText = `${elapsed}s`;
                }
                if (statusText) {
                    if (elapsed >= 3.5 && elapsed < 7.0) {
                        statusText.innerText = 'Menganalisis indikator & struktur pasar...';
                    } else if (elapsed >= 7.0) {
                        statusText.innerText = 'Mengolah kalkulasi batch bursa...';
                    }
                }
            }, 100);

            return id;
        }

        function clearThinkingLoader() {
            if (botThinkingTimer) {
                clearInterval(botThinkingTimer);
                botThinkingTimer = null;
            }
            if (botThinkingId) {
                removeMessage(botThinkingId);
                botThinkingId = null;
            }
        }

        function setBotInputBusyState(isBusy) {
            const sendBtn = document.getElementById('bot-send-btn');
            const cancelBtn = document.getElementById('bot-cancel-btn');
            const inputEl = document.getElementById('bot-input');

            if (isBusy) {
                if (sendBtn) sendBtn.style.display = 'none';
                if (cancelBtn) cancelBtn.style.display = 'inline-flex';
                if (inputEl) inputEl.disabled = true;
            } else {
                if (sendBtn) sendBtn.style.display = 'inline-block';
                if (cancelBtn) cancelBtn.style.display = 'none';
                if (inputEl) {
                    inputEl.disabled = false;
                    inputEl.focus();
                }
            }
        }

        function cancelBotMessage() {
            if (botAbortController) {
                botAbortController.abort();
                botAbortController = null;
            }
            clearThinkingLoader();
            setBotInputBusyState(false);
            appendMessage('⏹ Perintah dibatalkan oleh pengguna.', 'system');
        }

        async function sendBotMessage(customMsg = null) {
            const inputEl = document.getElementById('bot-input');
            const message = customMsg || inputEl.value.trim();
            if (!message) return;

            if (!customMsg) {
                inputEl.value = '';
            }

            // Append user message
            appendMessage(message, 'user');

            // Setup abort controller and busy UI
            if (botAbortController) {
                botAbortController.abort();
            }
            botAbortController = new AbortController();
            setBotInputBusyState(true);

            // Show dynamic thinking loader
            showThinkingLoader('Sedang memproses...');

            try {
                // Use SSE streaming endpoint for real-time word-by-word rendering
                const response = await fetch('/api/command/stream', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json'
                    },
                    body: JSON.stringify({ message: message }),
                    signal: botAbortController.signal
                });

                if (!response.ok) {
                    throw new Error(`Server status ${response.status}`);
                }

                const reader = response.body.getReader();
                const decoder = new TextDecoder('utf-8');
                let accumulatedText = '';
                let botMsgEl = null;
                let buffer = '';

                let isStreamFinished = false;
                while (!isStreamFinished) {
                    const { done, value } = await reader.read();
                    if (done) break;

                    buffer += decoder.decode(value, { stream: true });
                    const lines = buffer.split('\n');
                    buffer = lines.pop(); // keep remainder

                    for (const line of lines) {
                        const trimmed = line.trim();
                        if (!trimmed || !trimmed.startsWith('data:')) continue;
                        const dataContent = trimmed.substring(5).trim();
                        if (dataContent === '[DONE]') {
                            isStreamFinished = true;
                            break;
                        }
                        try {
                            const parsed = JSON.parse(dataContent);
                            if (parsed.error) {
                                throw new Error(parsed.error);
                            }
                            if (parsed.chunk) {
                                if (!botMsgEl) {
                                    clearThinkingLoader();
                                    botMsgEl = document.createElement('div');
                                    botMsgEl.className = 'message bot';
                                    const container = document.getElementById('bot-messages');
                                    container.appendChild(botMsgEl);
                                }
                                accumulatedText += parsed.chunk;
                                botMsgEl.innerHTML = formatMarkdownToHTML(accumulatedText);
                                const container = document.getElementById('bot-messages');
                                container.scrollTop = container.scrollHeight;
                            }
                        } catch (e) {
                            if (dataContent !== '[DONE]') {
                                console.warn('SSE parse:', e);
                            }
                        }
                    }
                    if (isStreamFinished) {
                        try { await reader.cancel(); } catch (e) {}
                        break;
                    }
                }

                if (botMsgEl && accumulatedText) {
                    const copyBtn = document.createElement('button');
                    copyBtn.className = 'copy-msg-btn';
                    copyBtn.title = 'Copy response text for WhatsApp / Telegram';
                    copyBtn.innerHTML = `
                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                            <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                        </svg>
                        <span>Copy</span>
                    `;
                    copyBtn.onclick = function () { copyBotMessageText(accumulatedText, copyBtn); };
                    botMsgEl.appendChild(copyBtn);
                } else if (!botMsgEl && accumulatedText) {
                    appendMessage(accumulatedText, 'bot');
                }

                clearThinkingLoader();
                setBotInputBusyState(false);
                botAbortController = null;

            } catch (err) {
                clearThinkingLoader();
                setBotInputBusyState(false);
                const wasAborted = (botAbortController === null || err.name === 'AbortError');
                botAbortController = null;

                if (err.name === 'AbortError' || wasAborted) {
                    return;
                }
                console.error('Error running command stream:', err);
                appendMessage('Error: ' + err.message, 'bot error');
            }
        }

        function formatMarkdownToHTML(text) {
            if (!text) return '';

            // Extract code blocks ```...``` first to preserve exact monospace indentation & formatting
            const codeBlocks = [];
            let processed = text.replace(/```(?:\w+)?\n?([\s\S]*?)```/g, function(match, code) {
                const idx = codeBlocks.length;
                codeBlocks.push(
                    '<pre style="background:rgba(15,23,42,0.85); border:1px solid rgba(51,65,85,0.7); border-left:3px solid #38bdf8; border-radius:8px; padding:10px 14px; font-family:\'JetBrains Mono\', SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size:0.83rem; line-height:1.44; overflow-x:auto; margin:6px 0 10px 0; color:#e2e8f0; white-space:pre;">' +
                    code.trim() +
                    '</pre>'
                );
                return `%%PULSECODEBLOCK${idx}%%`;
            });

            let formatted = processed
                // Clean up raw headers #, ##, ###, #### into styled blocks
                .replace(/^####\s+(.*$)/gim, '<div style="font-weight:700; margin-top:8px; font-size:0.92rem; color:#38bdf8;">$1</div>')
                .replace(/^###\s+(.*$)/gim, '<div style="font-weight:700; margin-top:10px; font-size:0.98rem; color:#ffffff; border-bottom:1px solid rgba(255,255,255,0.1); padding-bottom:4px;">$1</div>')
                .replace(/^##\s+(.*$)/gim, '<div style="font-weight:700; margin-top:12px; font-size:1.02rem; color:#ffffff;">$1</div>')
                .replace(/^#\s+(.*$)/gim, '<div style="font-weight:700; margin-top:14px; font-size:1.1rem; color:#38bdf8;">$1</div>')
                // Bold **text** or *text* (if surrounded by spaces or at boundaries)
                .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
                .replace(/\*([^\*\n]+)\*/g, '<strong>$1</strong>')
                // Italic _text_
                .replace(/_([^_]+)_/g, '<em style="opacity:0.9;">$1</em>')
                // Code `text`
                .replace(/`(.*?)`/g, '<code style="background:rgba(255,255,255,0.08); padding:2px 5px; border-radius:4px; font-family:monospace; font-size:0.85em;">$1</code>')
                // Blockquotes > text (Compact, smaller font for natural negative space)
                .replace(/^>\s+(.*$)/gim, '<blockquote style="border-left:3px solid #10b981; margin:3px 0 5px 0; padding:2px 0 2px 8px; font-size:0.86rem; line-height:1.42; color:rgba(255,255,255,0.85);">$1</blockquote>')
                // Shortcut Copy Card Button for /dow value
                .replace(/\[\s*📋\s*Salin Cepat:\s*\/dow copy\s+([A-Z0-9]+)\s+atau\s+\/dow copy\s+([0-9]+)\s*\]/gi, function(match, ticker, idx) {
                    return '<button class="copy-card-shortcut-btn" onclick="executeDowCopy(\'' + ticker + '\', this)" style="display:inline-flex; align-items:center; gap:6px; background:rgba(16,185,129,0.12); border:1px solid rgba(16,185,129,0.35); color:#10b981; padding:4px 10px; border-radius:8px; font-size:0.75rem; font-weight:600; cursor:pointer; margin:4px 0; transition:all 0.2s ease;">' +
                        '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>' +
                        '<span>📋 Salin Analisis ' + ticker + '</span>' +
                    '</button>';
                })
                // Line breaks
                .replace(/\n/g, '<br>');

            // Restore code blocks
            codeBlocks.forEach((block, idx) => {
                formatted = formatted.replace(`%%PULSECODEBLOCK${idx}%%`, block);
            });

            return formatted;
        }

        async function copyTextToClipboard(text) {
            if (!text) return false;

            const cleanText = text.replace(/\r\n/g, '\n').replace(/\r/g, '\n').trim();

            // 1. Try modern Async Clipboard API
            if (navigator.clipboard && window.isSecureContext) {
                try {
                    await navigator.clipboard.writeText(cleanText);
                    return true;
                } catch (err) {
                    console.warn('navigator.clipboard.writeText error, trying fallback...', err);
                }
            }

            // 2. Reliable Fallback via textarea for iOS Safari & insecure contexts
            let successful = false;
            let textArea = null;
            try {
                textArea = document.createElement('textarea');
                textArea.value = cleanText;
                textArea.setAttribute('readonly', '');
                textArea.style.position = 'fixed';
                textArea.style.top = '0';
                textArea.style.left = '-9999px';
                textArea.style.width = '2em';
                textArea.style.height = '2em';
                textArea.style.padding = '0';
                textArea.style.border = 'none';
                textArea.style.outline = 'none';
                textArea.style.boxShadow = 'none';
                textArea.style.background = 'transparent';
                textArea.style.opacity = '0';
                document.body.appendChild(textArea);

                textArea.focus();
                textArea.select();
                textArea.setSelectionRange(0, cleanText.length);

                successful = document.execCommand('copy');
            } catch (err) {
                console.error('execCommand fallback error:', err);
                successful = false;
            } finally {
                if (textArea && textArea.parentNode) {
                    document.body.removeChild(textArea);
                }
            }

            return successful;
        }

        async function executeDowCopy(ticker, btn) {
            if (!ticker) return;
            const originalHTML = btn ? btn.innerHTML : '';
            if (btn) {
                btn.innerHTML = '<span>⏳ Menyalin...</span>';
            }

            let cardText = '';

            // Strategy 1: Synchronous DOM search (0ms, retains user gesture)
            if (btn) {
                try {
                    let curr = btn.nextSibling;
                    let titleText = '';
                    let bodyText = '';
                    while (curr && (!titleText || !bodyText)) {
                        if (curr.nodeType === Node.ELEMENT_NODE) {
                            const txt = curr.textContent.trim();
                            if ((curr.tagName === 'STRONG' || curr.tagName === 'B') && txt.toUpperCase().includes(ticker.toUpperCase())) {
                                titleText = txt;
                            } else if (curr.tagName === 'PRE') {
                                bodyText = curr.textContent.trim();
                                break;
                            }
                        } else if (curr.nodeType === Node.TEXT_NODE) {
                            const txt = curr.textContent.trim();
                            if (txt.toUpperCase().includes(ticker.toUpperCase()) && txt.includes('·')) {
                                titleText = txt;
                            }
                        }
                        curr = curr.nextSibling;
                    }

                    if (bodyText) {
                        const formattedTitle = titleText.startsWith('*') ? titleText : `*${titleText}*`;
                        cardText = `${formattedTitle}\n\`\`\`\n${bodyText}\n\`\`\``;
                    }
                } catch (e) {
                    console.warn('DOM card extraction error:', e);
                }
            }

            // Strategy 2: Network fetch /dow copy <ticker>
            if (!cardText) {
                try {
                    const resp = await fetch('/api/command', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ message: '/dow copy ' + ticker })
                    });
                    const data = await resp.json();
                    if (data && data.response) {
                        const raw = data.response;
                        const idx = raw.indexOf('*1.');
                        if (idx !== -1) {
                            cardText = raw.substring(idx).trim();
                        } else if (raw.includes('\n\n')) {
                            cardText = raw.split('\n\n').slice(1).join('\n\n').trim();
                        } else {
                            cardText = raw.trim();
                        }
                    }
                } catch (fetchErr) {
                    console.error('Fetch /dow copy error:', fetchErr);
                }
            }

            if (!cardText) {
                showToast('Gagal menemukan data analisis ' + ticker, true);
                if (btn) btn.innerHTML = originalHTML;
                return;
            }

            const copied = await copyTextToClipboard(cardText);
            if (copied) {
                if (btn) {
                    btn.innerHTML = '<span>✅ Tersalin!</span>';
                    btn.style.borderColor = '#34d399';
                    btn.style.color = '#34d399';
                    setTimeout(() => {
                        btn.innerHTML = originalHTML;
                        btn.style.borderColor = 'rgba(16,185,129,0.35)';
                        btn.style.color = '#10b981';
                    }, 2000);
                }
                showToast('📋 Analisis ' + ticker + ' berhasil disalin! Siap di-paste ke WhatsApp/Telegram.');
            } else {
                showToast('Gagal menyalin ke clipboard perangkat.', true);
                if (btn) btn.innerHTML = originalHTML;
            }
        }

        function appendMessage(text, className) {
            const container = document.getElementById('bot-messages');
            const msgEl = document.createElement('div');
            msgEl.className = 'message ' + className;

            if (className.includes('bot') && !className.includes('thinking')) {
                // Content span
                const textSpan = document.createElement('span');
                textSpan.className = 'msg-content-text';
                textSpan.innerHTML = formatMarkdownToHTML(text);
                msgEl.appendChild(textSpan);

                // Copy Action Shortcut Button
                const copyBtn = document.createElement('button');
                copyBtn.className = 'copy-msg-btn';
                copyBtn.title = 'Copy response text for WhatsApp / Telegram';
                copyBtn.innerHTML = `
                    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                    </svg>
                    <span>Copy</span>
                `;
                copyBtn.onclick = function () { copyBotMessageText(text, copyBtn); };
                msgEl.appendChild(copyBtn);
            } else {
                msgEl.textContent = text;
            }

            // Generate unique message tracker ID
            const id = 'msg-' + Date.now() + '-' + Math.floor(Math.random() * 1000);
            msgEl.id = id;

            container.appendChild(msgEl);
            container.scrollTop = container.scrollHeight;
            return id;
        }

        async function copyBotMessageText(text, btn) {
            if (!text) return;
            // Bersihkan syntax tombol internal UI seperti [ 📋 Salin Cepat: ... ]
            let textToCopy = text
                .replace(/\[\s*📋\s*Salin Cepat:\s*\/dow copy\s+.*?\]\n?/gi, '')
                .trim();

            const copied = await copyTextToClipboard(textToCopy);
            if (copied) {
                if (btn) {
                    const originalHTML = btn.innerHTML;
                    btn.classList.add('copied');
                    btn.innerHTML = `
                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <polyline points="20 6 9 17 4 12"></polyline>
                        </svg>
                        <span>Copied!</span>
                    `;
                    setTimeout(() => {
                        btn.classList.remove('copied');
                        btn.innerHTML = originalHTML;
                    }, 2000);
                }
                showToast('Teks berhasil disalin ke clipboard! Siap di-paste.');
            } else {
                showToast('Gagal menyalin teks ke clipboard.', true);
            }
        }

        function removeMessage(id) {
            const el = document.getElementById(id);
            if (el) el.remove();
        }

        function clearBotChat() {
            const container = document.getElementById('bot-messages');
            container.innerHTML = `
                <div class="message welcome">
                    Chat cleared. Halo Aku FIOS 5.0, asisten personal Anda untuk mengarungi IHSG. Silahkan gunakan tombol cepat untuk kebutuhan akses, atau <code>/analyze IHSG</code> atau <code>/forecast BMRI</code>
                </div>
            `;
            // Clear backend session history
            fetch('/api/command', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ message: '/clear' })
            }).catch(e => console.error('Failed to clear history on backend:', e));
        }

        // Vision Screen Handler
        const visionBtn = document.getElementById('vision-btn');
        const visionFileInput = document.getElementById('vision-file-input');

        if (visionBtn && visionFileInput) {
            visionBtn.addEventListener('click', () => {
                visionFileInput.click();
            });

            visionFileInput.addEventListener('change', (e) => {
                const file = e.target.files[0];
                if (file) {
                    handleVisionUpload(file);
                }
            });
        }

        // 1. Clipboard Copy-Paste Handler (Ctrl+V / Cmd+V anywhere on screen)
        window.addEventListener('paste', (e) => {
            const clipboardData = e.clipboardData || (e.originalEvent && e.originalEvent.clipboardData);
            if (!clipboardData || !clipboardData.items) return;

            const items = clipboardData.items;
            for (let i = 0; i < items.length; i++) {
                const item = items[i];
                if (item.kind === 'file' && item.type.indexOf('image') !== -1) {
                    const blob = item.getAsFile();
                    if (blob) {
                        const pastedFile = new File([blob], `screenshot_clipboard_${Date.now()}.png`, { type: blob.type });
                        showToast('📷 Screenshot dari Clipboard terdeteksi! Menganalisis Vision Batch...');
                        handleVisionUpload(pastedFile);
                        break;
                    }
                }
            }
        });

        // 2. Drag & Drop Image Handler
        const dropOverlay = document.getElementById('drag-drop-overlay');

        window.addEventListener('dragover', (e) => {
            e.preventDefault();
            e.stopPropagation();
            if (e.dataTransfer && e.dataTransfer.types && Array.from(e.dataTransfer.types).includes('Files')) {
                if (dropOverlay) dropOverlay.style.display = 'flex';
            }
        });

        window.addEventListener('dragleave', (e) => {
            e.preventDefault();
            e.stopPropagation();
            if (e.clientX <= 0 || e.clientY <= 0 || e.clientX >= window.innerWidth || e.clientY >= window.innerHeight) {
                if (dropOverlay) dropOverlay.style.display = 'none';
            }
        });

        window.addEventListener('drop', (e) => {
            e.preventDefault();
            e.stopPropagation();
            if (dropOverlay) dropOverlay.style.display = 'none';

            const dt = e.dataTransfer;
            if (dt && dt.files && dt.files.length > 0) {
                const file = dt.files[0];
                if (file.type.startsWith('image/')) {
                    showToast(`📷 Berkas '${file.name}' diterima via Drag & Drop! Menganalisis...`);
                    handleVisionUpload(file);
                } else {
                    showToast('Harap unggah berkas gambar (.png, .jpg, .webp)', true);
                }
            }
        });

        async function handleVisionUpload(file) {
            const resultCard = document.getElementById('vision-result-card');
            const summaryTxt = document.getElementById('vision-summary-text');
            const tbody = document.getElementById('vision-table-body');
            const mobileContainer = document.getElementById('vision-cards-mobile');

            if (!resultCard || !tbody) return;

            resultCard.style.display = 'block';
            summaryTxt.innerText = `🔄 Mengompres dan menganalisis screenshot '${file.name}' via AI Vision Multimodal...`;
            tbody.innerHTML = `<tr><td colspan="10" style="padding: 24px; text-align: center; color: var(--text-muted);">⏳ AI Vision sedang mengekstrak ticker & menganalisis batch screening...</td></tr>`;
            if (mobileContainer) {
                mobileContainer.innerHTML = `<div style="padding: 16px; text-align: center; color: var(--text-muted);">⏳ AI Vision sedang mengekstrak ticker & menganalisis batch screening...</div>`;
            }

            const reader = new FileReader();
            reader.onload = async function (e) {
                const base64Data = e.target.result;
                try {
                    const res = await fetch('/api/vision-screen', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ image_base64: base64Data })
                    });
                    const data = await res.json();

                    if (!data.success) {
                        summaryTxt.innerText = `❌ Error: ${data.error || 'Gagal menganalisis gambar'}`;
                        tbody.innerHTML = '';
                        if (mobileContainer) mobileContainer.innerHTML = '';
                        return;
                    }

                    summaryTxt.innerText = data.summary || `Terdeteksi ${data.tickers.length} saham dari screenshot.`;
                    renderBatchScreenResults(data, summaryTxt, tbody, mobileContainer);

                } catch (err) {
                    console.error('Vision upload error:', err);
                    summaryTxt.innerText = `❌ Error pengunggahan gambar: ${err.message}`;
                    tbody.innerHTML = '';
                    if (mobileContainer) mobileContainer.innerHTML = '';
                }
            };
            reader.readAsDataURL(file);
        }

        function handleBotInputKeypress(e) {
            if (e.key === 'Enter') {
                sendBotMessage();
            }
        }

        function runQuickCommand(cmdType) {
            const botInput = document.getElementById('bot-input');
            if (!botInput) return;

            let cmdText = '';
            if (cmdType === 'overview') {
                cmdText = '/overview';
                botInput.value = cmdText;
                sendBotMessage();
                return;
            } else if (cmdType === 'fast') {
                cmdText = '/fast';
                botInput.value = cmdText;
                sendBotMessage();
                return;
            } else if (cmdType === 'dow') {
                cmdText = '/dow ';
            } else if (cmdType === 'bandar') {
                cmdText = '/bandar ';
            } else if (cmdType === 'analyze') {
                cmdText = '/analyze ';
            } else if (cmdType === 'technical') {
                cmdText = '/ta ';
            } else if (cmdType === 'fios') {
                cmdText = '/fios ';
            }

            botInput.value = cmdText;
            botInput.focus();
        }

        /* ─── Command Palette Modal Functions ─── */
        function toggleCommandPalette(show) {
            const modal = document.getElementById('cmd-palette-modal');
            const backdrop = document.getElementById('cmd-backdrop');
            const searchInput = document.getElementById('cmd-search-input');
            if (!modal || !backdrop) return;

            if (show) {
                backdrop.classList.add('active');
                modal.classList.add('active');
                if (searchInput) {
                    searchInput.value = '';
                    searchInput.focus();
                    filterCommands('');
                }
            } else {
                backdrop.classList.remove('active');
                modal.classList.remove('active');
            }
        }

        function filterCommandCategory(cat, btn) {
            document.querySelectorAll('.cmd-cat-btn').forEach(b => b.classList.remove('active'));
            if (btn) btn.classList.add('active');

            const cards = document.querySelectorAll('.cmd-card');
            cards.forEach(card => {
                const cardCat = card.getAttribute('data-cat');
                if (cat === 'all' || cardCat === cat) {
                    card.style.display = 'flex';
                } else {
                    card.style.display = 'none';
                }
            });
        }

        function filterCommands(query) {
            const cleanQ = (query || '').toLowerCase().trim();
            const cards = document.querySelectorAll('.cmd-card');
            cards.forEach(card => {
                const text = card.innerText.toLowerCase();
                if (!cleanQ || text.includes(cleanQ)) {
                    card.style.display = 'flex';
                } else {
                    card.style.display = 'none';
                }
            });
        }

        function insertCommandText(cmdText, autoExecute) {
            toggleCommandPalette(false);
            const botInput = document.getElementById('bot-input');
            if (!botInput) return;

            botInput.value = cmdText;
            botInput.focus();

            if (autoExecute) {
                sendBotMessage();
            }
        }

        // Global Keyboard Shortcut: Cmd+K / Ctrl+K / Escape
        document.addEventListener('keydown', function (e) {
            if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
                e.preventDefault();
                const modal = document.getElementById('cmd-palette-modal');
                const isOpen = modal && modal.classList.contains('active');
                toggleCommandPalette(!isOpen);
            } else if (e.key === 'Escape') {
                const modal = document.getElementById('cmd-palette-modal');
                if (modal && modal.classList.contains('active')) {
                    toggleCommandPalette(false);
                }
            }
        });

        function toggleAgentDropdown(e) {
            if (e) e.stopPropagation();
            const menu = document.getElementById('agent-dropdown-menu');
            if (!menu) return;
            menu.style.display = (menu.style.display === 'none' || !menu.style.display) ? 'flex' : 'none';
        }

        document.addEventListener('click', function (e) {
            const menu = document.getElementById('agent-dropdown-menu');
            const wrapper = document.querySelector('.agent-selector-wrapper');
            if (menu && wrapper && !wrapper.contains(e.target)) {
                menu.style.display = 'none';
            }
        });

        function selectAgentModel(modeKey, modelId) {
            const menu = document.getElementById('agent-dropdown-menu');
            if (menu) menu.style.display = 'none';

            document.querySelectorAll('.agent-dropdown-item').forEach(btn => btn.classList.remove('active'));

            let targetOptId = 'agent-opt-perf';
            let labelText = 'Performance';
            let toastMsg = 'Performance (DeepSeek-V4)';

            if (modeKey === 'qwen' || modeKey === 'flash') {
                targetOptId = 'agent-opt-qwen';
                labelText = 'Flash';
                toastMsg = 'Flash (Qwen-3.7)';
            } else if (modeKey === 'xmi' || modeKey === 'mimo') {
                targetOptId = 'agent-opt-xmi';
                labelText = 'XMI';
                toastMsg = 'Eco (XMI)';
            } else if (modeKey === 'mm27' || modeKey === 'minimax') {
                targetOptId = 'agent-opt-mm27';
                labelText = 'MM2.7';
                toastMsg = 'Eco (MM2.7)';
            }

            const activeOpt = document.getElementById(targetOptId);
            if (activeOpt) activeOpt.classList.add('active');

            const labelEl = document.getElementById('active-agent-label');
            if (labelEl) labelEl.innerText = labelText;

            // Dynamically update welcome greeting message
            let personaName = 'Fio!';
            if (modeKey === 'qwen' || modeKey === 'flash') {
                personaName = 'Wen!';
            } else if (modeKey === 'xmi' || modeKey === 'mimo') {
                personaName = 'Mo!';
            } else if (modeKey === 'mm27' || modeKey === 'minimax') {
                personaName = 'Mini!';
            }
            const welcomeEl = document.querySelector('.message.welcome');
            if (welcomeEl) {
                welcomeEl.innerHTML = `Halo aku <b>${personaName}</b> barista pagi ini.<br>Silahkan gunakan tombol cepat dibawah untuk kebutuhan akses,<br><code>/help</code> untuk lihat semua menu atau coba langsung<br><code>/analyze IHSG</code>`;
            }

            fetch('/api/command', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ message: `/models ${modelId}` })
            }).then(res => res.json()).then(data => {
                showToast(`⚡ AI Agent switched to ${toastMsg}`);
            }).catch(err => {
                console.error('Failed to switch agent model:', err);
                showToast(`❌ Failed to switch AI Agent model`, true);
            });
        }
