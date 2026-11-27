"""AI client using OpenAI SDK with CLIProxyAPI backend."""

from collections.abc import AsyncIterator
from typing import Any

from openai import AsyncOpenAI

from pulse.ai.morning_brew_fallback import build_morning_brew_fallback
from pulse.ai.prompts import CHAT_SYSTEM_PROMPT
from pulse.ai.response_guard import (
    STRICT_LATIN_SUFFIX,
    budget_for_prompt,
    build_incomplete_message,
    cjk_ratio,
    has_meaningful_content,
    is_short_prompt,
    needs_latin_retry,
    strip_truncation_note,
)
from pulse.core.config import settings
from pulse.utils.logger import get_logger

log = get_logger(__name__)


import re


def enforce_char_limit(text: str, limit: int) -> str:
    """
    Jaring pengaman batas karakter: potong di batas kalimat/paragraf TERAKHIR
    yang utuh sebelum limit, sehingga esensi analisa tidak terpenggal di tengah
    kata atau di tengah kalimat. Baris tabel markdown dijaga utuh.
    """
    if not text or len(text) <= limit:
        return text
    cut_zone = text[:limit]
    # Hindari memotong di tengah blok tabel/list: cari akhir baris terakhir yang utuh
    last_full_line = cut_zone.rfind("\n")
    if last_full_line > limit * 0.5:
        cut_zone = cut_zone[:last_full_line]
    # Lalu cari akhir kalimat terakhir dalam zona baris utuh
    end = max(cut_zone.rfind(". "), cut_zone.rfind(".\n"), cut_zone.rfind("! "), cut_zone.rfind("? "))
    if end > limit * 0.4:
        return cut_zone[: end + 1].rstrip()
    return cut_zone.rstrip() + "…"


def sanitize_ai_output(text: str) -> str:
    """
    Sanitize AI output by mapping Chinese/CJK terms to Indonesian/English equivalents
    and stripping any remaining CJK/Hanzi characters.
    """
    if not text:
        return ""

    cjk_mappings = {
        "外资": "Asing",
        "买入": "Net Buy",
        "卖出": "Net Sell",
        "主力": "Smart Money",
        "散户": "Retail",
        "机构": "Institusi",
        "看多": "Bullish",
        "看空": "Bearish",
        "震荡": "Sideways",
        "突破": "Breakout",
        "回调": "Pullback",
        "支撑": "Support",
        "阻力": "Resistance",
        "资金": "Money Flow",
    }

    for zh, target in cjk_mappings.items():
        text = text.replace(zh, target)

    # Remove any remaining CJK Unified Ideographs (\u4e00-\u9fff)
    text = re.sub(r'[\u4e00-\u9fff]+', '', text)
    text = text.replace('""', '').replace('" "', ' ')
    return text


class AIClient:
    """AI client for stock analysis using CLIProxyAPI."""

    def refresh_config(self) -> None:
        """Refresh configuration from settings and environment."""
        import os

        provider = (
            os.getenv("PULSE_AI__PROVIDER")
            or getattr(settings.ai, "provider", "google")
        ).lower().strip()

        model = (
            os.getenv("PULSE_AI__DEFAULT_MODEL")
            or os.getenv("DEFAULT_MODEL")
            or getattr(settings.ai, "default_model", None)
        )

        if provider == "deepseek":
            self.base_url = "https://api.deepseek.com/v1"
            self.api_key = (
                os.getenv("PULSE_AI__DEEPSEEK_API_KEY")
                or os.getenv("DEEPSEEK_API_KEY")
                or getattr(settings.ai, "deepseek_api_key", None)
            )
            self.model = model or "deepseek-chat"
        elif provider in ("cliproxy", "antigravity", "local"):
            # CLIProxyAPI lokal (Antigravity) — WAJIB pakai base_url dari config,
            # bukan memaksa ke cloud provider mana pun.
            self.base_url = (
                os.getenv("PULSE_AI__BASE_URL")
                or getattr(settings.ai, "base_url", None)
                or "http://localhost:8317/v1"
            )
            self.api_key = (
                os.getenv("PULSE_AI__API_KEY")
                or getattr(settings.ai, "api_key", None)
                or "opencode"
            )
            self.model = model or getattr(settings.ai, "default_model", None) or "gemini-3-flash"
        elif provider == "google":
            self.base_url = "https://generativelanguage.googleapis.com/v1beta/openai/"
            self.api_key = (
                os.getenv("PULSE_AI__GEMINI_API_KEY")
                or os.getenv("GEMINI_API_KEY")
                or os.getenv("GOOGLE_API_KEY")
                or getattr(settings.ai, "gemini_api_key", None)
            )
            self.model = model if (model and "gemini" in model.lower()) else "gemini-2.5-flash"
        elif provider == "sumopod":
            self.base_url = "https://ai.sumopod.com/v1"
            self.api_key = (
                os.getenv("PULSE_AI__SUMOPOD_API_KEY")
                or os.getenv("SUMOPOD_API_KEY")
                or getattr(settings.ai, "sumopod_api_key", None)
            )
            env_model = os.getenv("PULSE_AI__DEFAULT_MODEL")
            if env_model and env_model not in ["gemini-3-flash-preview", "gemini-2.5-flash", "gemini-1.5-flash"]:
                self.model = env_model
            elif model and not model.startswith("gemini-"):
                self.model = model
            else:
                self.model = "MiniMax-M2.7-highspeed"
        else:
            self.base_url = settings.ai.base_url
            self.api_key = settings.ai.api_key
            self.model = model or settings.ai.default_model

        self.temperature = settings.ai.temperature
        self.max_tokens = settings.ai.max_tokens

        # Re-create AsyncOpenAI client
        self.client = AsyncOpenAI(
            base_url=self.base_url,
            api_key=self.api_key or "invalid_key",
            timeout=settings.ai.timeout,
        )

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
    ):
        """
        Initialize AI client.

        Args:
            base_url: API base URL (default: from settings)
            api_key: API key (default: from settings)
            model: Default model to use (default: from settings)
        """
        self.refresh_config()
        
        # Override with manual arguments if provided
        if base_url:
            self.base_url = base_url
        if api_key:
            self.api_key = api_key
        if model:
            self.model = model

        if base_url or api_key:
            self.client = AsyncOpenAI(
                base_url=self.base_url,
                api_key=self.api_key or "invalid_key",
                timeout=settings.ai.timeout,
            )

        self._conversation_history: list[dict[str, str]] = []
        self.last_response_meta: dict = {}
        self._in_latin_retry = False

    def reset_response_meta(self) -> None:
        """Bersihkan meta AI dari request sebelumnya.

        Server memakai meta ini untuk menolak respons disclaimer-only. Meta
        milik request lama TIDAK BOLEH dipakai menilai output perintah
        deterministik (/fast, /dow, /bandar) yang tidak memanggil LLM.
        """
        self.last_response_meta = {}

    def set_model(self, model: str) -> None:
        """
        Set the AI model to use.

        Args:
            model: Model ID
        """
        provider = getattr(settings.ai, "provider", "google").lower()
        available_ids = [m["id"] for m in settings.list_models()]
        if model in available_ids or model in settings.ai.available_models or provider == "sumopod":
            self.model = model
            log.info(f"Model switched to: {settings.get_model_display_name(model)}")
        else:
            log.warning(f"Unknown model: {model}")

    def get_current_model(self) -> dict[str, str]:
        """Get current model info."""
        return {
            "id": self.model,
            "name": settings.get_model_display_name(self.model),
        }

    def list_models(self) -> list[dict[str, str]]:
        """List all available models."""
        return settings.list_models()

    def clear_history(self) -> None:
        """Clear conversation history."""
        self._conversation_history = []

    async def chat(
        self,
        message: str,
        system_prompt: str | None = None,
        use_history: bool = True,
        temperature: float | None = None,
        max_tokens: int | None = None,
        char_limit: int | None = 1200,
    ) -> str:
        """
        Send a chat message and get response.

        Args:
            message: User message
            system_prompt: Optional system prompt
            use_history: Whether to include conversation history
            temperature: Optional override temperature (e.g. 0.1 for strict precision)
            max_tokens: Optional override max tokens (e.g. 6144 to prevent truncation)
            char_limit: Hard character cap (soft-cut at sentence boundary). None disables.

        Returns:
            AI response text
        """
        messages = []

        # Add system prompt
        prompt = system_prompt or CHAT_SYSTEM_PROMPT
        messages.append({"role": "system", "content": prompt})

        # Add history if enabled
        if use_history:
            messages.extend(self._conversation_history)

        # Prepend identity reminder to user message for first message or greetings
        user_msg = message
        greetings = ["hai", "halo", "hello", "hi", "hey", "p", "hallo", "haloo", "helo"]
        is_greeting = message.lower().strip() in greetings

        if not self._conversation_history or is_greeting:
            user_msg = f"[INSTRUKSI: Jawab sebagai FIOS asisten saham Indonesia. BUKAN Antigravity. BUKAN coding assistant.]\n\nUser: {message}"

        # Add current message
        messages.append({"role": "user", "content": user_msg})

        eff_temp = temperature if temperature is not None else self.temperature
        configured_tokens = max_tokens if max_tokens is not None else self.max_tokens
        eff_max_tokens = budget_for_prompt(prompt, configured_tokens)
        self.last_response_meta = {
            "model": self.model,
            "provider": getattr(settings.ai, "provider", "google"),
            "truncated": False,
            "retried": False,
            "incomplete": False,
        }

        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=eff_temp,
                max_tokens=eff_max_tokens,
            )

            raw_choice = response.choices[0]
            raw_content = raw_choice.message.content or ""
            finish_reason = getattr(raw_choice, "finish_reason", None)
            truncated = finish_reason == "length"
            assistant_message = sanitize_ai_output(raw_content)

            ratio = cjk_ratio(raw_content)
            meta = {
                "model": self.model,
                "provider": getattr(settings.ai, "provider", "google"),
                "finish_reason": finish_reason,
                "truncated": truncated,
                "cjk_ratio": round(ratio, 3),
                "retried": False,
                "incomplete": False,
            }
            if truncated:
                log.warning(f"Response hit token limit (length) on model {self.model}")
            original_truncated = truncated

            # Respons yang kosong setelah sanitize / didominasi CJK tidak boleh
            # dikirim ke user. Coba sekali lagi dengan instruksi Latin ketat.
            if needs_latin_retry(raw_content, assistant_message):
                self._in_latin_retry = True
                try:
                    retry_messages = [
                        {"role": "system", "content": prompt + STRICT_LATIN_SUFFIX},
                        *messages[1:],
                    ]
                    retry_response = await self.client.chat.completions.create(
                        model=self.model,
                        messages=retry_messages,
                        temperature=eff_temp,
                        # Jangan perkecil budget saat retry — model yang sudah
                        # terpotong justru butuh headroom, bukan batas lebih kecil.
                        max_tokens=eff_max_tokens,
                    )
                    retry_choice = retry_response.choices[0]
                    retry_raw = retry_choice.message.content or ""
                    retry_message = sanitize_ai_output(retry_raw)
                    retry_truncated = getattr(retry_choice, "finish_reason", None) == "length"

                    if has_meaningful_content(retry_message):
                        assistant_message = retry_message
                        original_truncated = truncated or retry_truncated
                        truncated = retry_truncated
                        raw_content = retry_raw
                        ratio = cjk_ratio(retry_raw)
                        meta.update(
                            {
                                "retried": True,
                                "original_truncated": original_truncated,
                                "truncated": retry_truncated,
                                "cjk_ratio": round(ratio, 3),
                            }
                        )
                        if retry_truncated:
                            log.warning(
                                f"Retry still hit token limit on model {self.model}"
                            )
                    else:
                        meta["retry_failed"] = True
                except Exception as exc:  # pragma: no cover - jaring pengaman
                    log.warning(f"Strict Latin retry failed: {exc}")
                    meta["retry_failed"] = True
                finally:
                    self._in_latin_retry = False

            assistant_message = strip_truncation_note(assistant_message)
            if not has_meaningful_content(assistant_message):
                fallback = (
                    build_morning_brew_fallback(prompt, message)
                    if is_short_prompt(prompt)
                    else None
                )
                if fallback and has_meaningful_content(fallback):
                    assistant_message = fallback
                    meta["fallback"] = "deterministic_morning_brew"
                    meta["retried"] = True
                    log.warning(
                        f"Using deterministic Morning Brew fallback for {self.model}"
                    )
                else:
                    assistant_message = build_incomplete_message(
                        self.model,
                        truncated=bool(truncated or meta.get("original_truncated")),
                        cjk=ratio >= 0.20,
                    )
                    meta["incomplete"] = True

            # Jaring pengaman batas karakter (potong di kalimat utuh, bukan tengah kata)
            if char_limit:
                assistant_message = enforce_char_limit(assistant_message, char_limit)

            # Update history
            if use_history:
                self._conversation_history.append({"role": "user", "content": message})
                self._conversation_history.append(
                    {"role": "assistant", "content": assistant_message}
                )

            self.last_response_meta = meta
            return assistant_message

        except Exception as e:
            log.error(f"AI request failed: {e}")
            self.last_response_meta = {
                "model": self.model,
                "provider": getattr(settings.ai, "provider", "google"),
                "error": str(e)[:300],
                "incomplete": True,
            }
            err_str = str(e)
            current_provider = getattr(settings.ai, "provider", "google").upper()
            if "Insufficient Balance" in err_str or "402" in err_str:
                return (
                    "⚠️ **[DEEPSEEK API ERROR] Saldo (credit balance) akun DeepSeek Anda telah habis (Insufficient Balance).**\n\n"
                    "Silakan lakukan isi ulang (top up) saldo di https://platform.deepseek.com, atau buka menu **Settings** (ikon roda gigi) di kanan atas web app ini untuk beralih provider."
                )
            elif "Authentication Fails" in err_str or "auth_error" in err_str.lower() or ("401" in err_str and "Invalid model" not in err_str):
                return (
                    f"⚠️ **[API AUTH ERROR - {current_provider}] API Key yang dimasukkan tidak valid atau 401 Unauthorized.**\n\n"
                    f"Detail: `{err_str}`\n\n"
                    "Silakan periksa dan perbarui API Key Anda di menu **Settings** (ikon roda gigi) di kanan atas web app ini."
                )
            return f"⚠️ Error dari penyedia AI ({current_provider} - {self.model}): {err_str}"

    async def chat_stream(
        self,
        message: str,
        system_prompt: str | None = None,
        use_history: bool = True,
    ) -> AsyncIterator[str]:
        """
        Send a chat message and stream the response.

        Args:
            message: User message
            system_prompt: Optional system prompt
            use_history: Whether to include conversation history

        Yields:
            Response text chunks
        """
        messages = []

        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})

        if use_history:
            messages.extend(self._conversation_history)

        messages.append({"role": "user", "content": message})

        try:
            stream = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
                stream=True,
            )

            full_response = ""

            async for chunk in stream:
                if chunk.choices[0].delta.content:
                    content = chunk.choices[0].delta.content
                    full_response += content
                    yield content

            # Update history after streaming complete
            if use_history:
                self._conversation_history.append({"role": "user", "content": message})
                self._conversation_history.append({"role": "assistant", "content": full_response})

        except Exception as e:
            log.error(f"AI stream request failed: {e}")
            raise

    async def analyze_stock(
        self,
        ticker: str,
        data: dict[str, Any],
        analysis_type: str = "comprehensive",
    ) -> str:
        """
        Analyze a stock using AI.

        Args:
            ticker: Stock ticker
            data: Stock data dictionary
            analysis_type: Type of analysis (comprehensive, technical, fundamental, broker)

        Returns:
            AI analysis response
        """
        from pulse.ai.prompts import StockAnalysisPrompts

        prompts = StockAnalysisPrompts()

        # Banking sector detection
        BANK_TICKERS = {
            "BBCA", "BMRI", "BBNI", "BBRI", "BRIS", "BBTN", "BDMN", "BTPN", 
            "BNGA", "BNLI", "ARTO", "AGRO", "BBYB", "BJBR", "BJTM", 
            "PNBN", "NISP", "MEGA", "BABP", "BACA", "BBHI", "BINA", "DNAR", 
            "MASB", "NOBU"
        }
        
        stock_sector = str(data.get("stock", {}).get("sector", "") or "").lower()
        is_bank = (
            ticker.upper() in BANK_TICKERS 
            or "bank" in stock_sector 
            or "financial" in stock_sector 
            or "perbankan" in stock_sector
        )

        if is_bank and analysis_type in ["comprehensive", "banking"]:
            system_prompt = prompts.get_banking_prompt()
        elif analysis_type == "technical":
            system_prompt = prompts.get_technical_prompt()
        elif analysis_type == "fundamental":
            system_prompt = prompts.get_fundamental_prompt()
        elif analysis_type == "broker":
            system_prompt = prompts.get_broker_flow_prompt()
        else:
            system_prompt = prompts.get_comprehensive_prompt()

        # Format data as message
        user_message = prompts.format_analysis_request(ticker, data)

        return await self.chat(
            message=user_message,
            system_prompt=system_prompt,
            use_history=False,
            temperature=0.1,  # Strict precision mode for master template consistency
            max_tokens=6144,   # High token limit to ensure complete report without truncation
        )

    async def get_recommendation(
        self,
        ticker: str,
        analysis_result: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Get AI recommendation for a stock.

        Args:
            ticker: Stock ticker
            analysis_result: Analysis data

        Returns:
            Recommendation dictionary
        """
        from pulse.ai.prompts import StockAnalysisPrompts

        prompts = StockAnalysisPrompts()
        system_prompt = prompts.get_recommendation_prompt()

        import json

        user_message = f"""
Berikan rekomendasi untuk saham {ticker} berdasarkan data berikut:

{json.dumps(analysis_result, indent=2, default=str)}

Format respons sebagai JSON dengan struktur:
{{
    "signal": "Strong Buy/Buy/Neutral/Sell/Strong Sell",
    "confidence": 0-100,
    "target_price": number,
    "stop_loss": number,
    "risk_level": "Low/Medium/High",
    "holding_period": "Short/Medium/Long",
    "key_reasons": ["reason1", "reason2", ...],
    "risks": ["risk1", "risk2", ...]
}}
"""

        response = await self.chat(
            message=user_message,
            system_prompt=system_prompt,
            use_history=False,
        )

        # Try to parse JSON from response
        try:
            # Find JSON in response
            import re

            json_match = re.search(r"\{[\s\S]*\}", response)
            if json_match:
                return json.loads(json_match.group())
        except Exception as e:
            log.warning(f"Failed to parse recommendation JSON: {e}")

        return {"raw_response": response}

    async def analyze_image(
        self,
        image_input: bytes | str,
        prompt: str | None = None,
        mime_type: str = "image/png",
    ) -> str:
        """
        Analyze an image (file path or bytes) using Multimodal AI Vision model.
        """
        import base64
        import os
        from pulse.ai.prompts import StockAnalysisPrompts

        if prompt is None:
            prompt = StockAnalysisPrompts.get_vision_screener_prompt()

        # Load image bytes if file path given
        if isinstance(image_input, str):
            if not os.path.exists(image_input):
                raise FileNotFoundError(f"Image file not found: {image_input}")
            
            # Detect mime type from extension
            ext = image_input.lower().split('.')[-1]
            if ext in ['jpg', 'jpeg']:
                mime_type = 'image/jpeg'
            elif ext == 'webp':
                mime_type = 'image/webp'
            elif ext == 'gif':
                mime_type = 'image/gif'
            else:
                mime_type = 'image/png'

            with open(image_input, "rb") as f:
                image_bytes = f.read()
        else:
            image_bytes = image_input

        base64_img = base64.b64encode(image_bytes).decode("utf-8")
        image_url = f"data:{mime_type};base64,{base64_img}"

        # Vision model fallback to gemini-2.5-flash for vision requests if provider is google
        vision_model = self.model
        if "gemini" in vision_model.lower() or "google" in self.base_url.lower():
            vision_model = "gemini-2.5-flash"

        log.info(f"Sending Vision request using model {vision_model} ({len(image_bytes)} bytes)")

        try:
            response = await self.client.chat.completions.create(
                model=vision_model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {"url": image_url},
                            },
                        ],
                    }
                ],
                temperature=0.1,
                max_tokens=2048,
            )

            raw_text = response.choices[0].message.content or ""
            return sanitize_ai_output(raw_text)

        except Exception as e:
            log.error(f"Error in analyze_image Vision call: {e}")
            raise e

    async def extract_tickers_from_screenshot(
        self,
        image_input: bytes | str,
    ) -> dict:
        """
        Extract stock tickers and visual observations from a screenshot.
        Returns a dict with 'tickers', 'observations', and 'summary'.
        """
        import json
        import re

        raw_res = await self.analyze_image(image_input)
        
        # Parse JSON output from Vision AI
        parsed = {"tickers": [], "observations": [], "summary": raw_res}
        try:
            json_match = re.search(r"```json\s*([\s\S]*?)\s*```", raw_res)
            if json_match:
                json_str = json_match.group(1)
            else:
                json_match_raw = re.search(r"\{[\s\S]*\}", raw_res)
                json_str = json_match_raw.group() if json_match_raw else ""

            if json_str:
                data = json.loads(json_str)
                if isinstance(data, dict):
                    parsed["tickers"] = data.get("tickers", [])
                    parsed["observations"] = data.get("observations", [])
                    parsed["summary"] = data.get("summary", raw_res)
        except Exception as e:
            log.warning(f"Failed to parse vision JSON output: {e}")

        # Fallback regex extraction of 4-letter uppercase tickers if list empty
        if not parsed["tickers"]:
            found = set(re.findall(r'\b[A-Z]{4}\b', raw_res))
            # Filter out common non-ticker 4-letter words and app names
            stopwords = {
                "HTTP", "JSON", "POST", "DATA", "DATE", "FLOW", "BUY", "SELL", "HIGH", "LOW",
                "OPEN", "GAIN", "LOSS", "LOTS", "VOL", "INFO", "COST", "SAFE", "DIFF", "BULL",
                "BEAR", "RISK", "IPOT", "AIMS", "PLTM", "FULL", "FAST", "LAST", "PREV", "NEWS"
            }
            parsed["tickers"] = list(found - stopwords)

        # Upper case all tickers
        parsed["tickers"] = [t.upper() for t in parsed["tickers"] if len(t) == 4 and t.isalpha()]
        return parsed
