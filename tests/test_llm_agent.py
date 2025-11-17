"""Tests for LLM agent functionality."""

from unittest.mock import MagicMock

import pytest

from usb_fw.core.agent import AgentContext, PlannedAction, plan_actions
from usb_fw.core.llm import NoneLLMProvider


def test_agent_context() -> None:
    """Test AgentContext creation."""
    ctx = AgentContext(
        current_case_id="case1",
        selected_device_id="dev1",
        macros=["macro1", "macro2"],
    )
    assert ctx.current_case_id == "case1"
    assert ctx.selected_device_id == "dev1"
    assert len(ctx.macros) == 2


def test_planned_action() -> None:
    """Test PlannedAction model."""
    action = PlannedAction(type="command", command="test command")
    assert action.type == "command"
    assert action.command == "test command"

    action2 = PlannedAction(type="macro", macro_name="test_macro", macro_args={"key": "value"})
    assert action2.type == "macro"
    assert action2.macro_name == "test_macro"


def test_plan_actions_with_none_provider() -> None:
    """Test plan_actions with NoneLLMProvider."""
    provider = NoneLLMProvider()
    ctx = AgentContext()
    # Should return empty list or error action
    actions = plan_actions("test command", ctx, provider)
    # Result may be empty or contain error action
    assert isinstance(actions, list)


def test_plan_actions_with_mock_provider() -> None:
    """Test plan_actions with mocked LLM provider."""
    mock_provider = MagicMock()
    mock_provider.generate.return_value = '[{"type": "command", "command": "new case TestCase"}]'

    ctx = AgentContext()
    actions = plan_actions("create a test case", ctx, mock_provider)
    assert len(actions) > 0
    assert actions[0].type == "command"


def test_plan_actions_invalid_json() -> None:
    """Test plan_actions with invalid JSON response."""
    mock_provider = MagicMock()
    mock_provider.generate.return_value = "invalid json"

    ctx = AgentContext()
    actions = plan_actions("test", ctx, mock_provider)
    # Should return error action or empty list
    assert isinstance(actions, list)

