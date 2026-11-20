// Pulse Settings & AI Configuration Module

        // Token mentah hasil paste ditahan di sini sampai lolos verifikasi server.
        // Dengan begitu loadSettings() tidak bisa menimpa input saat user mengetik.
        let pendingStockbitToken = '';

        function togglePasswordVisibility(inputId) {
            const input = document.getElementById(inputId);
            if (input.type === 'password') {
                input.type = 'text';
            } else {
                input.type = 'password';
            }
        }

        function setAIProvider(provider) {
            if (activeProvider !== provider) {
                activeProvider = provider;
                // Reset currentModel to default model of new provider to prevent provider-model mismatch
                const models = providerModels[provider] || [];
                if (models.length > 0) {
                    currentModel = models[0].id;
                } else {
                    currentModel = '';
                }
            }

            // Toggle active classes on options
            document.getElementById('prov-google').classList.toggle('active', provider === 'google');
            document.getElementById('prov-deepseek').classList.toggle('active', provider === 'deepseek');
            document.getElementById('prov-sumopod').classList.toggle('active', provider === 'sumopod');

            // Toggle key group visibility
            document.getElementById('gemini-key-group').style.display = provider === 'google' ? 'flex' : 'none';
            document.getElementById('deepseek-key-group').style.display = provider === 'deepseek' ? 'flex' : 'none';
            document.getElementById('sumopod-key-group').style.display = provider === 'sumopod' ? 'flex' : 'none';

            if (provider === 'sumopod' && sumopodModelsList.length === 0) {
                fetchSumopodModels(true);
            }

            // Update models list
            updateModelOptions();
        }

        async function fetchSumopodModels(silent = false) {
            const typedKey = document.getElementById('sumopod-key-input').value.trim();
            const btn = document.getElementById('detect-sumopod-btn');
            if (btn) {
                btn.disabled = true;
                btn.textContent = '⏳ Detecting...';
            }

            try {
                let url = '/api/sumopod-models';
                if (typedKey && typedKey !== '********' && !typedKey.includes('...')) {
                    url += `?api_key=${encodeURIComponent(typedKey)}`;
                }

                // Timeout klien: jika request menggantung (server sibuk / koneksi
                // di-reset), tombol tetap pulih lewat blok finally di bawah.
                const controller = new AbortController();
                const timer = setTimeout(() => controller.abort(), 15000);
                let response;
                try {
                    response = await fetch(url, { signal: controller.signal });
                } finally {
                    clearTimeout(timer);
                }
                const data = await response.json();

                if (!response.ok || data.error) {
                    if (!silent) {
                        showToast(data.error || 'Failed to detect Sumopod models', true);
                    }
                    return;
                }

                if (data.models && data.models.length > 0) {
                    sumopodModelsList = data.models;
                    providerModels.sumopod = data.models;
                    updateModelOptions();
                    if (!silent) {
                        showToast(`Successfully detected ${data.models.length} Sumopod agent(s)!`);
                    }
                }
            } catch (err) {
                if (!silent) {
                    showToast('Error detecting Sumopod models: ' + err.message, true);
                }
            } finally {
                if (btn) {
                    btn.disabled = false;
                    btn.textContent = '⚡ Detect Agents';
                }
            }
        }

        function updateActiveAgentStatus() {
            const activeDot = document.getElementById('active-agent-dot');
            const activeText = document.getElementById('active-agent-text');
            const modelSelect = document.getElementById('model-select');

            const selectedVal = modelSelect ? modelSelect.value : currentModel;
            let selectedText = selectedVal;
            if (modelSelect && modelSelect.selectedIndex >= 0 && modelSelect.options[modelSelect.selectedIndex]) {
                selectedText = modelSelect.options[modelSelect.selectedIndex].text;
            }

            const providerNames = {
                google: 'Google AI',
                deepseek: 'DeepSeek',
                sumopod: 'Sumopod AI'
            };
            const pName = providerNames[activeProvider] || activeProvider;

            if (activeDot && activeText) {
                if (selectedVal) {
                    activeDot.className = 'status-dot active';
                    activeText.textContent = `Active Agent: ${selectedText} (${pName})`;
                } else {
                    activeDot.className = 'status-dot expired';
                    activeText.textContent = 'Active Agent: None selected';
                }
            }
        }

        function updateModelOptions() {
            const modelSelect = document.getElementById('model-select');
            const modelWarning = document.getElementById('model-warning');

            // Save currently selected option in dropdown or currentModel
            const userSelectedVal = modelSelect ? modelSelect.value : '';
            const targetModel = userSelectedVal || currentModel;

            // Clear existing options
            modelSelect.innerHTML = '';

            // Check if key is entered (either saved on server or currently typed in)
            const typedGeminiKey = document.getElementById('gemini-key-input').value;
            const typedDeepseekKey = document.getElementById('deepseek-key-input').value;
            const typedSumopodKey = document.getElementById('sumopod-key-input').value;

            const geminiKeyAvailable = hasGeminiKey || (typedGeminiKey && typedGeminiKey !== '********' && typedGeminiKey.trim() !== '');
            const deepseekKeyAvailable = hasDeepseekKey || (typedDeepseekKey && typedDeepseekKey !== '********' && typedDeepseekKey.trim() !== '');
            const sumopodKeyAvailable = hasSumopodKey || (typedSumopodKey && typedSumopodKey !== '********' && typedSumopodKey.trim() !== '');

            let models = providerModels[activeProvider] ? [...providerModels[activeProvider]] : [];
            if (activeProvider === 'sumopod' && sumopodModelsList.length > 0) {
                models = [...sumopodModelsList];
            }

            // Lock targetModel if not present in list
            if (targetModel && !models.some(m => m.id === targetModel)) {
                models.unshift({ id: targetModel, name: `${targetModel} (Sumopod)` });
            }

            const isKeyAvailable = (activeProvider === 'google' && geminiKeyAvailable) ||
                (activeProvider === 'deepseek' && deepseekKeyAvailable) ||
                (activeProvider === 'sumopod' && sumopodKeyAvailable);

            models.forEach(model => {
                const opt = document.createElement('option');
                opt.value = model.id;
                opt.textContent = model.name;

                // Disable options if token is not available
                if (!isKeyAvailable) {
                    opt.disabled = true;
                }

                modelSelect.appendChild(opt);
            });

            if (!isKeyAvailable) {
                modelSelect.style.borderColor = 'var(--danger)';
                modelWarning.style.display = 'block';
            } else {
                modelSelect.style.borderColor = 'var(--border-color)';
                modelWarning.style.display = 'none';
            }

            // Lock the selected model
            if (targetModel && models.some(m => m.id === targetModel)) {
                modelSelect.value = targetModel;
                currentModel = targetModel;
            } else if (models.length > 0) {
                modelSelect.value = models[0].id;
                currentModel = models[0].id;
            }

            updateActiveAgentStatus();
        }

        function showToast(message, isError = false) {
            const toast = document.getElementById('toast');
            const toastMsg = document.getElementById('toast-message');
            const toastIcon = document.getElementById('toast-icon');

            toastMsg.textContent = message;

            if (isError) {
                toast.classList.add('error');
                toastIcon.innerHTML = `
                    <circle cx="12" cy="12" r="10"></circle>
                    <line x1="12" y1="8" x2="12" y2="12"></line>
                    <line x1="12" y1="16" x2="12.01" y2="16"></line>
                `;
            } else {
                toast.classList.remove('error');
                toastIcon.innerHTML = `
                    <polyline points="20 6 9 17 4 12"></polyline>
                `;
            }

            toast.classList.add('active');

            setTimeout(() => {
                toast.classList.remove('active');
            }, 3000);
        }

        async function loadSettings() {
            try {
                const response = await fetch('/api/settings');
                const data = await response.json();

                if (data.error) {
                    throw new Error(data.error);
                }

                // Update Stockbit token status
                const sbStatusDot = document.getElementById('sb-status-dot');
                const sbStatusText = document.getElementById('sb-status-text');
                const sbTokenInput = document.getElementById('sb-token-input');

                if (data.stockbit.has_token) {
                    // Jangan pernah menimpa token yang sedang diketik user.
                    if (!window.fiosJwtPromptActive && !pendingStockbitToken) {
                        sbTokenInput.value = data.stockbit.masked_token;
                    }

                    if (data.stockbit.is_valid) {
                        sbStatusDot.className = 'status-dot active';
                        const hours = data.stockbit.hours_remaining;
                        const expiryText = hours !== null ? ` (~${hours.toFixed(1)} hours remaining)` : '';
                        sbStatusText.textContent = `Status: Active${expiryText}`;
                    } else {
                        sbStatusDot.className = 'status-dot expired';
                        sbStatusText.textContent = 'Status: Expired / Invalid';
                    }
                } else {
                    if (!pendingStockbitToken) sbTokenInput.value = '';
                    sbStatusDot.className = 'status-dot expired';
                    sbStatusText.textContent = 'Status: Token Missing';
                }
                renderLockStatus(data.stockbit);

                // Update AI configurations
                hasDeepseekKey = data.ai.has_deepseek_key;
                hasGeminiKey = data.ai.has_gemini_key;
                hasSumopodKey = data.ai.has_sumopod_key;

                document.getElementById('gemini-key-input').value = data.ai.masked_gemini_key || '';
                document.getElementById('deepseek-key-input').value = data.ai.masked_deepseek_key || '';
                document.getElementById('sumopod-key-input').value = data.ai.masked_sumopod_key || '';

                const geminiDot = document.getElementById('gemini-status-dot');
                const geminiText = document.getElementById('gemini-status-text');
                if (hasGeminiKey) {
                    if (geminiDot) geminiDot.className = 'status-dot active';
                    if (geminiText) geminiText.textContent = 'Status: Active (.env)';
                } else {
                    if (geminiDot) geminiDot.className = 'status-dot expired';
                    if (geminiText) geminiText.textContent = 'Status: Key Missing';
                }

                const deepseekDot = document.getElementById('deepseek-status-dot');
                const deepseekText = document.getElementById('deepseek-status-text');
                if (hasDeepseekKey) {
                    if (deepseekDot) deepseekDot.className = 'status-dot active';
                    if (deepseekText) deepseekText.textContent = 'Status: Active (.env)';
                } else {
                    if (deepseekDot) deepseekDot.className = 'status-dot expired';
                    if (deepseekText) deepseekText.textContent = 'Status: Key Missing';
                }

                const sumopodDot = document.getElementById('sumopod-status-dot');
                const sumopodText = document.getElementById('sumopod-status-text');
                if (hasSumopodKey) {
                    if (sumopodDot) sumopodDot.className = 'status-dot active';
                    if (sumopodText) sumopodText.textContent = 'Status: Active (.env)';
                    fetchSumopodModels(true);
                } else {
                    if (sumopodDot) sumopodDot.className = 'status-dot expired';
                    if (sumopodText) sumopodText.textContent = 'Status: Key Missing';
                }

                currentModel = data.ai.model;
                setAIProvider(data.ai.provider);

            } catch (err) {
                console.error('Failed to load settings:', err);
                showToast('Failed to load settings: ' + err.message, true);
            }
        }

        async function saveSettings() {
            const saveBtn = document.getElementById('save-settings-btn');
            saveBtn.disabled = true;
            saveBtn.textContent = 'Saving...';

            const geminiKey = document.getElementById('gemini-key-input').value.trim();
            const deepseekKey = document.getElementById('deepseek-key-input').value.trim();
            const sumopodKey = document.getElementById('sumopod-key-input').value.trim();
            const modelSelect = document.getElementById('model-select').value;

            const payload = {
                deepseek_key: deepseekKey,
                gemini_key: geminiKey,
                sumopod_key: sumopodKey,
                provider: activeProvider,
                model: modelSelect
            };

            try {
                const response = await fetch('/api/settings', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json'
                    },
                    body: JSON.stringify(payload)
                });

                const data = await response.json();

                if (!response.ok || data.error) {
                    throw new Error(data.error || 'Failed to save settings');
                }

                showToast('Settings saved successfully!');

                // Token baru sudah tersimpan: kembali tampilkan nilai tersamar
                window.fiosJwtPromptActive = false;

                // Re-load settings to refresh indicators and masked values
                await loadSettings();

                // Auto-rescan active ticker broker flow immediately
                const activeTicker = document.getElementById('broker-symbol-display')?.innerText || document.getElementById('symbol-display')?.innerText || 'BRMS';
                if (typeof loadBrokerSummary === 'function' && activeTicker) {
                    loadBrokerSummary(activeTicker);
                }
                if (typeof loadOverview === 'function') {
                    loadOverview();
                }

                // Close drawer after short delay
                setTimeout(() => {
                    toggleDrawer(false);
                }, 1000);

            } catch (err) {
                console.error('Error saving settings:', err);
                showToast(err.message, true);
            } finally {
                saveBtn.disabled = false;
                saveBtn.textContent = 'Save Configurations';
            }
        }

        // ---------------------------------------------------------------------------
        // FIOS: badge LOCK. Muncul HANYA jika backend sudah memverifikasi token
        // secara live ke Stockbit DAN sisa masa berlaku >= 3 jam.
        // ---------------------------------------------------------------------------
        function renderLockStatus(sb) {
            const badge = document.getElementById('sb-lock-badge');
            const icon = document.getElementById('sb-lock-icon');
            const text = document.getElementById('sb-lock-text');
            const btn = document.getElementById('sb-verify-btn');
            if (!badge || !icon || !text) return;

            if (pendingStockbitToken) {
                badge.className = 'token-lock-badge unlocked';
                icon.textContent = '🔓';
                text.textContent = 'Token baru siap diverifikasi — klik "Verifikasi & Kunci".';
                if (btn) btn.disabled = false;
                return;
            }

            const messages = {
                NO_TOKEN: 'belum ada token tersimpan.',
                NOT_LOCKED: 'token belum diverifikasi & dikunci.',
                TOKEN_TOO_SHORT: 'token tinggal kurang dari 3 jam (minimum 3 jam).',
                VERIFY_STALE: 'verifikasi kedaluwarsa — verifikasi ulang.',
                TOKEN_REJECTED: 'Stockbit menolak token (401).',
                RATE_LIMITED: 'Stockbit membatasi permintaan, coba lagi.',
                VERIFY_FAILED: 'tidak bisa menghubungi Stockbit.',
                EXPIRY_UNKNOWN: 'masa berlaku token tidak terbaca.',
            };

            if (sb && sb.locked) {
                badge.className = 'token-lock-badge locked';
                icon.textContent = '🔒';
                const hours = typeof sb.hours_remaining === 'number'
                    ? `${sb.hours_remaining.toFixed(1)} jam` : '-';
                text.textContent = `LOCKED · fp ${sb.fingerprint || '-'} · sisa ${hours}`;
                if (btn) btn.disabled = true;
            } else {
                badge.className = 'token-lock-badge unlocked';
                icon.textContent = '🔓';
                const reason = sb && sb.lock_reason;
                text.textContent = `Belum terkunci — ${messages[reason] || 'verifikasi token terlebih dahulu.'}`;
                if (btn) btn.disabled = false;
            }
        }

        async function verifyStockbitToken() {
            const input = document.getElementById('sb-token-input');
            const btn = document.getElementById('sb-verify-btn');
            const raw = (pendingStockbitToken || (input && input.value) || '').trim();

            if (!raw || raw.includes('...') || raw.includes('********') || /^bearer\s/i.test(raw)) {
                showToast('Tempel token JWT baru yang lengkap (tanpa "Bearer ").', true);
                return;
            }
            if (btn) {
                btn.disabled = true;
                btn.textContent = '⏳ Memverifikasi...';
            }

            try {
                const response = await fetch('/api/stockbit-token/verify', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ stockbit_token: raw }),
                });
                const data = await response.json();

                if (!response.ok || !data.locked) {
                    renderLockStatus({ locked: false, lock_reason: data.reason });
                    showToast(data.message || data.error || 'Verifikasi gagal.', true);
                    return;
                }

                pendingStockbitToken = '';
                window.fiosJwtPromptActive = false;
                try { sessionStorage.removeItem('fios_jwt_prompted'); } catch (err) { /* abaikan */ }

                const hours = Number(data.hours_remaining || 0).toFixed(1);
                showToast(`🔒 LOCKED · fp ${data.fingerprint} · sisa ${hours} jam`);
                await loadSettings();

                const activeTicker = document.getElementById('broker-symbol-display')?.innerText
                    || document.getElementById('symbol-display')?.innerText || 'BRMS';
                if (typeof loadBrokerSummary === 'function' && activeTicker) {
                    loadBrokerSummary(activeTicker);
                }
            } catch (err) {
                showToast('Gagal menghubungi server verifikasi: ' + err.message, true);
            } finally {
                if (btn) {
                    btn.textContent = '🔍 Verifikasi & Kunci Token';
                    btn.disabled = false;
                }
            }
        }

        const sbTokenInputEl = document.getElementById('sb-token-input');
        if (sbTokenInputEl) {
            sbTokenInputEl.addEventListener('input', () => {
                pendingStockbitToken = sbTokenInputEl.value.trim();
                renderLockStatus({ locked: false, lock_reason: 'NOT_LOCKED' });
            });
        }
        const sbVerifyBtn = document.getElementById('sb-verify-btn');
        if (sbVerifyBtn) sbVerifyBtn.addEventListener('click', verifyStockbitToken);

        function toggleDrawer(open, refresh = true) {
            const drawer = document.getElementById('settings-drawer');
            const backdrop = document.getElementById('settings-backdrop');

            if (open) {
                drawer.classList.add('active');
                backdrop.classList.add('active');
                if (refresh) loadSettings(); // refresh status when opening
            } else {
                drawer.classList.remove('active');
                backdrop.classList.remove('active');
            }
        }

        // Add event listeners to input fields to dynamically update models as user types keys
        const geminiInput = document.getElementById('gemini-key-input');
        if (geminiInput) geminiInput.addEventListener('input', updateModelOptions);
        const deepseekInput = document.getElementById('deepseek-key-input');
        if (deepseekInput) deepseekInput.addEventListener('input', updateModelOptions);

        // ---------------------------------------------------------------------------
// FIOS: Gerbang token harian Stockbit (Daily Access Token / JWT)
// Jika token kosong atau kedaluwarsa, drawer Settings dibuka otomatis dan
// fokus langsung ke kolom JWT. Hanya dipicu sekali per sesi browser.
// ---------------------------------------------------------------------------
        async function fiosStockbitTokenGate() {
            try {
                const response = await fetch('/api/settings');
                if (!response.ok) return;
                const data = await response.json();
                const sb = (data && data.stockbit) || {};
                if (sb.has_token && sb.is_valid && sb.locked) return;

                window.fiosJwtPromptActive = true;
                toggleDrawer(true, false);
                await loadSettings();

                const jwtInput = document.getElementById('sb-token-input');
                if (jwtInput) {
                    jwtInput.value = '';
                    jwtInput.placeholder = 'Tempel token JWT harian (eyJ...)';
                    jwtInput.focus();
                }
                pendingStockbitToken = '';
                renderLockStatus({ locked: false, lock_reason: 'TOKEN_TOO_SHORT' });

                const hours = sb.hours_remaining;
                let reason = 'belum diisi';
                if (sb.has_token) {
                    if (sb.lock_reason === 'TOKEN_TOO_SHORT') {
                        reason = `tinggal ${typeof hours === 'number' ? hours.toFixed(1) : '?'} jam (minimum 3 jam)`;
                    } else {
                        reason = (typeof hours === 'number' && hours < 0)
                            ? `kedaluwarsa ${Math.abs(hours).toFixed(0)} jam lalu`
                            : 'belum diverifikasi & dikunci';
                    }
                }
                showToast(`Token Stockbit ${reason}. Perbarui Daily Access Token (JWT).`, true);
            } catch (err) {
                console.warn('[FIOS] Gagal memeriksa token Stockbit:', err);
            }
        }

        function fiosInitTokenGate() {
            let prompted = false;
            try {
                prompted = sessionStorage.getItem('fios_jwt_prompted') === '1';
            } catch (err) {
                prompted = false;
            }
            if (prompted) return;
            try {
                sessionStorage.setItem('fios_jwt_prompted', '1');
            } catch (err) {
                /* sessionStorage bisa diblokir; abaikan */
            }
            fiosStockbitTokenGate();
        }

        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', fiosInitTokenGate);
        } else {
            fiosInitTokenGate();
        }
