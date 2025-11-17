"""Configuration screen for viewing and editing settings."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from textual import on
from textual.app import ComposeResult
from textual.containers import Container, Horizontal, ScrollableContainer, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Label, Select, Static

from usb_fw.config import AppSettings, get_settings, reset_settings_cache_for_tests
from usb_fw.core.llm import get_available_openai_models


class ConfigScreen(ModalScreen[dict[str, Any] | None]):
    """Screen for viewing and editing configuration."""
    
    # Prevent accidental dismissal with Escape
    AUTO_FOCUS = "#input_base_dir"

    def __init__(self) -> None:
        """Initialize configuration screen."""
        super().__init__()
        self.settings = get_settings()
        self._config_values: dict[str, Any] = {}

    def compose(self) -> ComposeResult:
        """Compose configuration screen."""
        with Container(classes="dialog"):
            with Vertical():
                yield Label("Configuration", classes="dialog-title")
                
                with ScrollableContainer(id="config_scroll"):
                    # Environment
                    yield Label("Environment", classes="section-title")
                    yield from self._create_select(
                        "env",
                        "Environment",
                        [("dev", "dev"), ("prod", "prod"), ("test", "test")],
                        str(self.settings.env),
                    )
                    
                    # Paths
                    yield Label("Paths", classes="section-title")
                    yield from self._create_input(
                        "base_dir",
                        "Base Directory",
                        str(self.settings.base_dir),
                        placeholder="~/.usb_forensics",
                    )
                    yield from self._create_input(
                        "cases_dir",
                        "Cases Directory (optional)",
                        str(self.settings.cases_dir) if self.settings.cases_dir else "",
                        placeholder="Leave empty for default",
                    )
                    yield from self._create_input(
                        "db_path",
                        "Database Path (optional)",
                        str(self.settings.db_path) if self.settings.db_path else "",
                        placeholder="Leave empty for default",
                    )
                    
                    # Logging
                    yield Label("Logging", classes="section-title")
                    yield from self._create_select(
                        "log_level",
                        "Log Level",
                        [
                            ("DEBUG", "DEBUG"),
                            ("INFO", "INFO"),
                            ("WARNING", "WARNING"),
                            ("ERROR", "ERROR"),
                            ("CRITICAL", "CRITICAL"),
                        ],
                        self.settings.log_level.upper(),
                    )
                    
                    # Docker / Sandbox
                    yield Label("Docker / Sandbox", classes="section-title")
                    yield from self._create_input(
                        "docker_binary",
                        "Docker Binary",
                        self.settings.docker_binary,
                    )
                    yield from self._create_input(
                        "docker_sandbox_image",
                        "Sandbox Image",
                        self.settings.docker_sandbox_image,
                    )
                    
                    # LLM
                    yield Label("LLM Integration", classes="section-title")
                    yield from self._create_checkbox(
                        "llm_enabled",
                        "Enable LLM",
                        self.settings.llm_enabled,
                    )
                    yield from self._create_select(
                        "llm_provider",
                        "LLM Provider",
                        [
                            ("none", "none"),
                            ("openai", "openai"),
                            ("http", "http"),
                        ],
                        self.settings.llm_provider,
                    )
                    # Model selection - fetch available models from OpenAI API
                    # Do this in on_mount to avoid blocking compose
                    current_model = self.settings.llm_model or "gpt-4o-mini"
                    # Start with defaults, will be updated in on_mount
                    # Textual Select expects (display, value) tuples
                    # The value parameter should be the actual value (model_id), not the display text
                    openai_models = [
                        ("GPT-4o (Latest, most capable)", "gpt-4o"),
                        ("GPT-4o Mini (Fast, cost-effective)", "gpt-4o-mini"),
                        ("GPT-4 Turbo", "gpt-4-turbo"),
                        ("GPT-4", "gpt-4"),
                        ("GPT-3.5 Turbo", "gpt-3.5-turbo"),
                    ]
                    # Ensure current model is in the list
                    model_ids = [model_id for _, model_id in openai_models]
                    if current_model not in model_ids:
                        openai_models.insert(0, (f"{current_model} (Current)", current_model))
                    yield from self._create_select(
                        "llm_model",
                        "LLM Model",
                        openai_models,
                        current_model,  # Pass the actual value (model_id), not display text
                    )
                    yield from self._create_input(
                        "llm_base_url",
                        "LLM Base URL (optional)",
                        self.settings.llm_base_url or "",
                        placeholder="http://localhost:8000/v1",
                    )
                    # OpenAI API Key (read from OPENAI_API_KEY env var, not USB_FW_ prefixed)
                    import os
                    openai_key = os.getenv("OPENAI_API_KEY", "")
                    yield from self._create_input(
                        "openai_api_key",
                        "OpenAI API Key",
                        "***" if openai_key else "",
                        placeholder="sk-..." if not openai_key else "Set in .env as OPENAI_API_KEY",
                    )
                    yield from self._create_checkbox(
                        "llm_allow_remote_evidence",
                        "Allow Remote Evidence",
                        self.settings.llm_allow_remote_evidence,
                    )
                    
                    # Computed/Read-only values
                    yield Label("Computed Values (Read-only)", classes="section-title")
                    yield Static(
                        f"Resolved Cases Dir: {self.settings.resolved_cases_dir()}",
                        classes="readonly-value",
                    )
                    yield Static(
                        f"Resolved DB Path: {self.settings.resolved_db_path()}",
                        classes="readonly-value",
                    )
                
                with Horizontal():
                    yield Button("Save", id="save", variant="primary")
                    yield Button("Reset", id="reset", variant="default")
                    yield Button("Cancel", id="cancel", variant="default")

    def _create_input(
        self, key: str, label: str, value: str, placeholder: str = ""
    ) -> ComposeResult:
        """Create an input field container."""
        container = Container(classes="config-row")
        with container:
            yield Label(f"{label}:", classes="config-label")
            input_widget = Input(
                value=value,
                placeholder=placeholder,
                id=f"input_{key}",
            )
            self._config_values[key] = input_widget
            yield input_widget

    def _create_select(
        self, key: str, label: str, options: list[tuple[str, str]] | list[str], value: str
    ) -> ComposeResult:
        """Create a select field container."""
        container = Container(classes="config-row")
        with container:
            yield Label(f"{label}:", classes="config-label")
            # Convert options to tuples if needed
            if options and isinstance(options[0], str):
                option_tuples = [(opt, opt) for opt in options]
            else:
                option_tuples = options  # type: ignore
            select_widget = Select(
                option_tuples,
                value=value,
                id=f"select_{key}",
            )
            self._config_values[key] = select_widget
            yield select_widget

    def _create_checkbox(self, key: str, label: str, value: bool) -> ComposeResult:
        """Create a checkbox field container."""
        container = Container(classes="config-row")
        with container:
            checkbox_widget = Checkbox(
                label,
                value=value,
                id=f"checkbox_{key}",
            )
            self._config_values[key] = checkbox_widget
            yield checkbox_widget

    def on_mount(self) -> None:
        """Focus first input on mount and update model list."""
        import logging
        logger = logging.getLogger(__name__)
        
        # Focus first input
        try:
            # Try to focus first editable field
            first_input = self.query_one("#input_base_dir", Input)
            if first_input:
                first_input.focus()
        except Exception:
            # If that fails, focus the scroll container
            try:
                scroll = self.query_one("#config_scroll", ScrollableContainer)
                if scroll:
                    scroll.focus()
            except Exception:
                pass
        
        # Update model list asynchronously (don't block UI)
        # Use set_timer to update after a short delay
        try:
            self.set_timer(0.1, self._update_model_list)
        except Exception as e:
            logger.debug(f"Error scheduling model list update: {e}")
    
    def _update_model_list(self) -> None:
        """Update model list from API (called asynchronously)."""
        import logging
        logger = logging.getLogger(__name__)
        
        try:
            # Check if screen is still mounted (might have been dismissed)
            if not self.is_mounted:
                logger.debug("Config screen no longer mounted, skipping model update")
                return
            
            # Fetch available models from API (will fallback to defaults if fails)
            # get_available_openai_models returns (model_id, display_name) tuples
            api_models = get_available_openai_models()
            current_model = self.settings.llm_model or "gpt-4o-mini"
            
            # Convert to (display, value) format for Textual Select
            openai_models = [(display, model_id) for model_id, display in api_models]
            
            # Find current display value
            current_display = None
            for display, model_id in openai_models:
                if model_id == current_model:
                    current_display = display
                    break
            
            # If current model not in list, add it at the top
            if current_display is None:
                openai_models.insert(0, (f"{current_model} (Current)", current_model))
                current_display = f"{current_model} (Current)"
            
            # Update the select widget if it exists
            try:
                if not self.is_mounted:
                    return
                    
                model_select = self.query_one("#select_llm_model", Select)
                if model_select:
                    # Get current display value before updating
                    try:
                        current_display_value = model_select.value if hasattr(model_select, 'value') else current_display
                    except Exception:
                        current_display_value = current_display
                    
                    # Update options - this will reset the value, so we need to set it again
                    model_select.set_options(openai_models)
                    
                    # Set value only if it exists in new options (check display values)
                    available_displays = [m[0] for m in openai_models]
                    if current_display_value in available_displays:
                        try:
                            model_select.value = current_display_value
                        except Exception as e:
                            logger.debug(f"Could not set value to {current_display_value}: {e}")
                            # Try current_display
                            if current_display and current_display in available_displays:
                                try:
                                    model_select.value = current_display
                                except Exception:
                                    if openai_models:
                                        model_select.value = openai_models[0][0]
                            elif openai_models:
                                model_select.value = openai_models[0][0]
                    elif current_display and current_display in available_displays:
                        try:
                            model_select.value = current_display
                        except Exception as e:
                            logger.debug(f"Could not set value to {current_display}: {e}")
                            # Try first option
                            if openai_models:
                                model_select.value = openai_models[0][0]
                    else:
                        # Use first option if current value not available
                        if openai_models:
                            try:
                                model_select.value = openai_models[0][0]
                            except Exception as e:
                                logger.debug(f"Could not set first option: {e}")
                    
                    logger.debug(f"Updated model select with {len(openai_models)} models")
            except Exception as e:
                logger.debug(f"Could not update model select: {e}")
                # Don't fail - defaults are already shown
        except Exception as e:
            logger.debug(f"Error fetching models: {e}")
            # Use defaults already set in compose
            # Don't let this exception propagate - it could cause app to exit

    def _get_config_values(self) -> dict[str, Any]:
        """Get current configuration values from UI."""
        values: dict[str, Any] = {}
        
        for key, widget in self._config_values.items():
            if isinstance(widget, Input):
                value = widget.value.strip()
                # Convert path strings to Path objects for path fields
                if key in ("base_dir", "cases_dir", "db_path") and value:
                    values[key] = Path(value)
                else:
                    values[key] = value if value else None
            elif isinstance(widget, Select):
                # For Select widgets, the value is the second element of the tuple (the actual value, not display)
                # For llm_model, this is the model_id (e.g., "gpt-4o-mini")
                values[key] = widget.value
            elif isinstance(widget, Checkbox):
                values[key] = widget.value
        
        return values

    def _save_to_env_file(self, values: dict[str, Any]) -> None:
        """Save configuration values to .env file."""
        env_file = Path.cwd() / ".env"
        
        # Read existing .env if it exists
        existing_vars: dict[str, str] = {}
        if env_file.exists():
            with open(env_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        key, val = line.split("=", 1)
                        existing_vars[key.strip()] = val.strip()
        
        # Update with new values
        prefix = "USB_FW_"
        for key, value in values.items():
            # Special handling for OpenAI API key (no USB_FW_ prefix)
            if key == "openai_api_key":
                env_key = "OPENAI_API_KEY"
            else:
                env_key = f"{prefix}{key.upper()}"
            
            if value is None or value == "":
                # Remove if exists
                existing_vars.pop(env_key, None)
            else:
                # Convert to string, handle Path objects
                if isinstance(value, Path):
                    str_value = str(value)
                elif isinstance(value, bool):
                    str_value = "true" if value else "false"
                else:
                    str_value = str(value)
                # Don't save masked placeholder values
                if key == "openai_api_key" and str_value == "***":
                    continue
                existing_vars[env_key] = str_value
        
        # Write back to .env
        with open(env_file, "w", encoding="utf-8") as f:
            f.write("# USB Forensics Workbench Configuration\n")
            f.write("# Auto-generated by configuration screen\n\n")
            for key, value in sorted(existing_vars.items()):
                f.write(f"{key}={value}\n")
        
        # Also set environment variables for current session
        for key, value in values.items():
            # Special handling for OpenAI API key (no USB_FW_ prefix)
            if key == "openai_api_key":
                env_key = "OPENAI_API_KEY"
                # Don't set if it's the masked placeholder
                if str(value) == "***":
                    continue
            else:
                env_key = f"{prefix}{key.upper()}"
            
            if value is None or value == "":
                os.environ.pop(env_key, None)
            else:
                if isinstance(value, Path):
                    os.environ[env_key] = str(value)
                elif isinstance(value, bool):
                    os.environ[env_key] = "true" if value else "false"
                else:
                    os.environ[env_key] = str(value)

    @on(Button.Pressed, "#save")
    def on_save(self, event: Button.Pressed) -> None:
        """Handle save button."""
        import logging
        logger = logging.getLogger(__name__)
        
        try:
            values = self._get_config_values()
            logger.info(f"Saving configuration: {list(values.keys())}")
            
            # Validate values
            try:
                # Try to create settings with new values to validate
                test_settings = AppSettings()
                for key, value in values.items():
                    if value is not None and value != "":
                        setattr(test_settings, key, value)
            except Exception as e:
                logger.exception(f"Configuration validation failed: {e}")
                self.notify(f"Invalid configuration: {e}", severity="error")
                return
            
            # Save to .env file
            self._save_to_env_file(values)
            
            # Reset settings cache so new values are loaded
            reset_settings_cache_for_tests()
            
            logger.info("Configuration saved successfully")
            self.notify("Configuration saved. Restart app for full effect.", timeout=3)
            self.dismiss(values)
        except Exception as e:
            logger.exception(f"Error saving configuration: {e}")
            import traceback
            logger.error(f"Full traceback:\n{''.join(traceback.format_exc())}")
            self.notify(f"Error saving configuration: {e}", severity="error")

    @on(Button.Pressed, "#reset")
    def on_reset(self, event: Button.Pressed) -> None:
        """Handle reset button - reload from current settings."""
        import logging
        logger = logging.getLogger(__name__)
        
        try:
            # Reload settings
            reset_settings_cache_for_tests()
            self.settings = get_settings()
            
            # Reset UI widgets
            for key, widget in self._config_values.items():
                if isinstance(widget, Input):
                    if key == "base_dir":
                        widget.value = str(self.settings.base_dir)
                    elif key == "cases_dir":
                        widget.value = str(self.settings.cases_dir) if self.settings.cases_dir else ""
                    elif key == "db_path":
                        widget.value = str(self.settings.db_path) if self.settings.db_path else ""
                    elif key == "docker_binary":
                        widget.value = self.settings.docker_binary
                    elif key == "docker_sandbox_image":
                        widget.value = self.settings.docker_sandbox_image
                    elif key == "llm_base_url":
                        widget.value = self.settings.llm_base_url or ""
                elif isinstance(widget, Select):
                    if key == "env":
                        widget.value = str(self.settings.env)
                    elif key == "log_level":
                        widget.value = self.settings.log_level.upper()
                    elif key == "llm_provider":
                        widget.value = self.settings.llm_provider
                    elif key == "llm_model":
                        # Find the display value for the current model
                        current_model = self.settings.llm_model or "gpt-4o-mini"
                        # Get the current options to find matching display
                        try:
                            # Try to get display value from current options
                            current_display = None
                            for display, model_id in widget._options if hasattr(widget, '_options') else []:
                                if model_id == current_model:
                                    current_display = display
                                    break
                            if current_display:
                                widget.value = current_display
                            else:
                                # Fallback: use model ID directly (might fail, but better than nothing)
                                widget.value = current_model
                        except Exception:
                            # If that fails, try to set the model ID directly
                            widget.value = current_model
                elif isinstance(widget, Checkbox):
                    if key == "llm_enabled":
                        widget.value = self.settings.llm_enabled
                    elif key == "llm_allow_remote_evidence":
                        widget.value = self.settings.llm_allow_remote_evidence
            
            logger.info("Configuration reset to current values")
            self.notify("Configuration reset to current values", timeout=2)
        except Exception as e:
            logger.exception(f"Error resetting configuration: {e}")
            self.notify(f"Error resetting configuration: {e}", severity="error")

    @on(Button.Pressed, "#cancel")
    def on_cancel(self, event: Button.Pressed) -> None:
        """Handle cancel button."""
        self.dismiss(None)

