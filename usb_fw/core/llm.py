"""LLM integration for agentic commands."""

from __future__ import annotations

import json
import os
from typing import Protocol

from usb_fw.config import get_settings


class LLMProvider(Protocol):
    """Protocol for LLM providers."""

    def generate(self, prompt: str, system_prompt: str | None = None, **kwargs: str) -> str:
        """Generate text from prompt."""
        ...


class NoneLLMProvider:
    """No-op LLM provider when LLM is disabled."""

    def generate(self, prompt: str, system_prompt: str | None = None, **kwargs: str) -> str:
        """Return empty string."""
        return ""


class OpenAILLMProvider:
    """OpenAI LLM provider."""

    def __init__(self, model: str = "gpt-4o-mini") -> None:
        """Initialize OpenAI provider."""
        self.model = model
        self.api_key = os.getenv("OPENAI_API_KEY")
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY environment variable not set")

    def generate(self, prompt: str, system_prompt: str | None = None, **kwargs: str) -> str:
        """Generate text using OpenAI API."""
        try:
            import openai

            client = openai.OpenAI(api_key=self.api_key)
            messages = []
            if system_prompt:
                messages.append({"role": "system", "content": system_prompt})
            messages.append({"role": "user", "content": prompt})

            response = client.chat.completions.create(
                model=self.model,
                messages=messages,
                **kwargs,
            )
            return response.choices[0].message.content or ""
        except ImportError:
            raise ImportError("openai package not installed. Install with: pip install openai")
        except Exception as e:
            return f"Error: {str(e)}"


class HttpLLMProvider:
    """HTTP-based LLM provider for local or remote HTTP APIs."""

    def __init__(self, base_url: str, model: str) -> None:
        """Initialize HTTP LLM provider."""
        self.base_url = base_url.rstrip("/")
        self.model = model

    def generate(self, prompt: str, system_prompt: str | None = None, **kwargs: str) -> str:
        """Generate text using HTTP API."""
        try:
            import urllib.request
            import urllib.parse

            url = f"{self.base_url}/api/generate"
            data = {
                "prompt": prompt,
                "model": self.model,
            }
            if system_prompt:
                data["system"] = system_prompt

            # Merge kwargs
            data.update(kwargs)

            req_data = json.dumps(data).encode("utf-8")
            request = urllib.request.Request(
                url,
                data=req_data,
                headers={"Content-Type": "application/json"},
            )

            with urllib.request.urlopen(request, timeout=60) as response:
                result = json.loads(response.read().decode("utf-8"))
                # Try common response formats
                if "response" in result:
                    return result["response"]
                if "content" in result:
                    return result["content"]
                if "text" in result:
                    return result["text"]
                return str(result)
        except Exception as e:
            return f"Error: {str(e)}"


def get_llm_provider() -> LLMProvider:
    """Get appropriate LLM provider based on settings."""
    settings = get_settings()

    if not settings.llm_enabled or settings.llm_provider == "none":
        return NoneLLMProvider()

    if settings.llm_provider == "openai":
        model = settings.llm_model or "gpt-4o-mini"
        return OpenAILLMProvider(model=model)

    if settings.llm_provider == "http":
        if not settings.llm_base_url:
            raise ValueError("USB_FW_LLM_BASE_URL must be set for HTTP provider")
        if not settings.llm_model:
            raise ValueError("USB_FW_LLM_MODEL must be set for HTTP provider")
        return HttpLLMProvider(base_url=settings.llm_base_url, model=settings.llm_model)

    return NoneLLMProvider()


def get_available_openai_models() -> list[tuple[str, str]]:
    """Fetch available OpenAI models from API.
    
    Returns:
        List of tuples (model_id, display_name) sorted by preference.
        Falls back to default models if API call fails.
    """
    import os
    
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        # Return default models if no API key
        return [
            ("gpt-4o", "GPT-4o (Latest, most capable)"),
            ("gpt-4o-mini", "GPT-4o Mini (Fast, cost-effective)"),
            ("gpt-4-turbo", "GPT-4 Turbo"),
            ("gpt-4", "GPT-4"),
            ("gpt-3.5-turbo", "GPT-3.5 Turbo"),
        ]
    
    try:
        import openai
        
        client = openai.OpenAI(api_key=api_key)
        models_response = client.models.list()
        
        # Filter for chat completion models (gpt-*)
        # Only show standard chat models, exclude specialized and non-chat models
        excluded_patterns = [
            "instruct",
            "deprecated",
            "legacy",
            "vision",  # Vision models are separate
            "embedding",  # Embedding models
            "whisper",  # Audio models
            "audio",  # Audio-specific models
            "transcribe",  # Transcription models
            "tts",  # Text-to-speech models
            "realtime",  # Realtime models
            "search",  # Search models
            "codex",  # Codex models
            "image",  # Image models
            "diarize",  # Diarization models
        ]
        
        # Primary models to show (base models without date suffixes)
        primary_models = {
            "gpt-4o": "GPT-4o (Latest, most capable)",
            "gpt-4o-mini": "GPT-4o Mini (Fast, cost-effective)",
            "gpt-4-turbo": "GPT-4 Turbo",
            "gpt-4": "GPT-4",
            "gpt-3.5-turbo": "GPT-3.5 Turbo",
        }
        
        # Track which models we've seen
        seen_models: set[str] = set()
        chat_models = []
        
        for model in models_response.data:
            model_id_lower = model.id.lower()
            original_id = model.id
            
            # Only include GPT models that support chat completions
            if not model_id_lower.startswith("gpt-"):
                continue
            
            # Skip excluded patterns
            if any(pattern in model_id_lower for pattern in excluded_patterns):
                continue
            
            # Extract base model name (remove date suffixes like -0125, -1106, etc.)
            # Pattern: gpt-X.Y-turbo-YYYYMM or gpt-X.Y-turbo-preview
            base_model = original_id
            if "-" in original_id:
                parts = original_id.split("-")
                # Check if last part looks like a date (YYYYMM) or "preview"
                if len(parts) > 2:
                    last_part = parts[-1]
                    # If it's a date format (4-6 digits) or "preview", remove it
                    if last_part.isdigit() and len(last_part) >= 4:
                        base_model = "-".join(parts[:-1])
                    elif last_part == "preview":
                        base_model = "-".join(parts[:-1])
            
            # Only add if it's a primary model or we haven't seen this base model
            if base_model in primary_models:
                if base_model not in seen_models:
                    seen_models.add(base_model)
                    chat_models.append((base_model, primary_models[base_model]))
            elif base_model not in seen_models and not any(
                char.isdigit() for char in base_model.split("-")[-1] if len(base_model.split("-")[-1]) <= 6
            ):
                # Add other base models (not dated variants)
                seen_models.add(base_model)
                display = base_model.replace("gpt-", "GPT-").replace("-", " ").title()
                chat_models.append((base_model, display))
        
        # Sort by preference (newer/better models first)
        priority_order = {
            "gpt-4o": 1,
            "gpt-4o-mini": 2,
            "gpt-4-turbo": 3,
            "gpt-4": 4,
            "gpt-3.5-turbo": 5,
        }
        
        def sort_key(item: tuple[str, str]) -> tuple[int, str]:
            model_id = item[0]
            priority = priority_order.get(model_id, 99)
            return (priority, model_id)
        
        chat_models.sort(key=sort_key)
        
        # If we got models from API, return them
        if chat_models:
            return chat_models
        
        # Fallback to defaults if API returned no models
        return [
            ("gpt-4o", "GPT-4o (Latest, most capable)"),
            ("gpt-4o-mini", "GPT-4o Mini (Fast, cost-effective)"),
            ("gpt-4-turbo", "GPT-4 Turbo"),
            ("gpt-4", "GPT-4"),
            ("gpt-3.5-turbo", "GPT-3.5 Turbo"),
        ]
    except ImportError:
        # OpenAI package not installed
        return [
            ("gpt-4o", "GPT-4o (Latest, most capable)"),
            ("gpt-4o-mini", "GPT-4o Mini (Fast, cost-effective)"),
            ("gpt-4-turbo", "GPT-4 Turbo"),
            ("gpt-4", "GPT-4"),
            ("gpt-3.5-turbo", "GPT-3.5 Turbo"),
        ]
    except Exception as e:
        # API call failed - log and return defaults
        import logging
        logger = logging.getLogger(__name__)
        logger.debug(f"Failed to fetch OpenAI models: {e}")
        return [
            ("gpt-4o", "GPT-4o (Latest, most capable)"),
            ("gpt-4o-mini", "GPT-4o Mini (Fast, cost-effective)"),
            ("gpt-4-turbo", "GPT-4 Turbo"),
            ("gpt-4", "GPT-4"),
            ("gpt-3.5-turbo", "GPT-3.5 Turbo"),
        ]

