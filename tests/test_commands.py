"""Tests for command parser and dispatcher."""

import pytest

from usb_fw.core.commands import CommandDispatcher, CommandError


def test_command_dispatcher_init() -> None:
    """Test command dispatcher initialization."""
    dispatcher = CommandDispatcher()
    assert dispatcher.current_case_id is None
    assert dispatcher.selected_device_id is None


def test_unknown_command() -> None:
    """Test unknown command handling."""
    dispatcher = CommandDispatcher()
    result = dispatcher.dispatch("unknown_command")
    assert "Unknown command" in result


def test_new_case_command() -> None:
    """Test new case command."""
    dispatcher = CommandDispatcher()
    result = dispatcher.dispatch("new case TestCase1")
    assert "created" in result.lower()

    # Try to create duplicate
    result2 = dispatcher.dispatch("new case TestCase1")
    assert "already exists" in result2.lower() or "error" in result2.lower()


def test_list_cases_command() -> None:
    """Test list cases command."""
    dispatcher = CommandDispatcher()
    # Create a case first
    dispatcher.dispatch("new case TestCase2")
    result = dispatcher.dispatch("list cases")
    assert "Cases:" in result or "TestCase2" in result


def test_empty_command() -> None:
    """Test empty command."""
    dispatcher = CommandDispatcher()
    result = dispatcher.dispatch("")
    assert result == ""


def test_agent_command() -> None:
    """Test agent command (will use NoneLLMProvider by default)."""
    dispatcher = CommandDispatcher()
    # Should not crash even with no LLM
    result = dispatcher.dispatch("agent: create a case")
    # Result may be empty or error message
    assert isinstance(result, str)

