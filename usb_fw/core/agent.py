"""Agentic planner for natural language commands."""

from __future__ import annotations

import json
from typing import Any

from usb_fw.core.llm import LLMProvider, get_llm_provider
from usb_fw.core.macros import list_macros


class AgentContext:
    """Context for agent planning."""

    def __init__(
        self,
        current_case_id: str | None = None,
        selected_device_id: str | None = None,
        selected_image_id: str | None = None,
        macros: list[str] | None = None,
    ) -> None:
        """Initialize agent context."""
        self.current_case_id = current_case_id
        self.selected_device_id = selected_device_id
        self.selected_image_id = selected_image_id
        self.macros = macros or []


class PlannedAction:
    """Planned action from agent."""

    def __init__(
        self,
        type: str,  # "command" or "macro"
        command: str | None = None,
        macro_name: str | None = None,
        macro_args: dict[str, str] | None = None,
    ) -> None:
        """Initialize planned action."""
        self.type = type
        self.command = command
        self.macro_name = macro_name
        self.macro_args = macro_args or {}


def plan_actions(natural_command: str, ctx: AgentContext, provider: LLMProvider | None = None) -> list[PlannedAction]:
    """Plan actions from natural language command."""
    if provider is None:
        provider = get_llm_provider()

    # Build system prompt with available commands and macros
    macros = list_macros()
    macro_descriptions = [f"- {m.name}: {m.description}" for m in macros]

    system_prompt = f"""You are a DFIR (Digital Forensics and Incident Response) assistant.
Your task is to translate natural language commands into structured actions.

Available console commands:
- new case <case-id> [display_name="..."]
- use case <case-id>
- list cases
- list devices
- select dev <id>
- image dev <id> to case <case-id> [label=<name>] [hash=sha256,md5]
- sandbox create dev <id> case <case-id>
- sandbox create image <image-id|name> case <case-id>
- sandbox create last_image_for_case <case-id> case <case-id>
- sandbox list
- sandbox stop <session-id>
- sandbox exec <session-id> <command...>
- sandbox exec last_sandbox_for_case <case-id> <command...>
- macro run <name> key=value ...
- log note <text...>

Available macros:
{chr(10).join(macro_descriptions) if macro_descriptions else "- No macros available"}

Current context:
- Current case: {ctx.current_case_id or "none"}
- Selected device: {ctx.selected_device_id or "none"}
- Selected image: {ctx.selected_image_id or "none"}

Output format: Return a JSON array of action objects. Each action object should have:
- "type": either "command" or "macro"
- "command": the console command string (if type is "command")
- "macro_name": the macro name (if type is "macro")
- "macro_args": dictionary of macro arguments (if type is "macro")

Example:
[
  {{"type": "command", "command": "new case Incident2025-01"}},
  {{"type": "macro", "macro_name": "quick_triage", "macro_args": {{"dev": "dev1", "case": "Incident2025-01"}}}}
]

Return ONLY valid JSON, no other text."""

    try:
        response = provider.generate(natural_command, system_prompt=system_prompt)
        # Try to extract JSON from response
        response = response.strip()
        if response.startswith("```json"):
            response = response[7:]
        if response.startswith("```"):
            response = response[3:]
        if response.endswith("```"):
            response = response[:-3]
        response = response.strip()

        actions_data = json.loads(response)
        if not isinstance(actions_data, list):
            return []

        actions = []
        for action_data in actions_data:
            if not isinstance(action_data, dict):
                continue
            action_type = action_data.get("type")
            if action_type == "command":
                actions.append(PlannedAction(type="command", command=action_data.get("command")))
            elif action_type == "macro":
                actions.append(
                    PlannedAction(
                        type="macro",
                        macro_name=action_data.get("macro_name"),
                        macro_args=action_data.get("macro_args", {}),
                    )
                )
        return actions
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        # Return error action
        return [
            PlannedAction(
                type="command",
                command=f'log note Agent planning failed: {str(e)}. Please use explicit commands.',
            )
        ]

