"""Tests for macro system."""

import pytest

from usb_fw.core.macros import Macro, MacroError, MacroParameter, run_macro


def test_macro_parameter() -> None:
    """Test MacroParameter model."""
    param = MacroParameter(name="test", description="Test param", required=True)
    assert param.name == "test"
    assert param.required is True


def test_macro_model() -> None:
    """Test Macro model."""
    macro = Macro(
        name="test_macro",
        description="Test macro",
        parameters=[MacroParameter(name="arg1", description="Argument 1", required=True)],
        steps=["command {arg1}"],
    )
    assert macro.name == "test_macro"
    assert len(macro.steps) == 1


def test_run_macro_missing() -> None:
    """Test running non-existent macro."""
    dispatcher = lambda cmd: None  # noqa: E731

    with pytest.raises(MacroError):
        run_macro("nonexistent", {}, dispatcher)


def test_run_macro_missing_required_param() -> None:
    """Test macro with missing required parameter."""
    from usb_fw.core.macros import create_macro

    macro = Macro(
        name="test_macro",
        description="Test",
        parameters=[MacroParameter(name="required", description="Required", required=True)],
        steps=["command {required}"],
    )
    create_macro(macro)

    dispatcher = lambda cmd: None  # noqa: E731

    with pytest.raises(MacroError):
        run_macro("test_macro", {}, dispatcher)


def test_macro_with_default() -> None:
    """Test macro with default parameter."""
    from usb_fw.core.macros import create_macro

    macro = Macro(
        name="test_default",
        description="Test",
        parameters=[
            MacroParameter(name="required", description="Required", required=True),
            MacroParameter(name="optional", description="Optional", required=False, default="default_value"),
        ],
        steps=["command {required} {optional}"],
    )
    create_macro(macro)

    dispatcher_calls = []

    def dispatcher(cmd: str) -> None:
        dispatcher_calls.append(cmd)

    run_macro("test_default", {"required": "value"}, dispatcher)
    assert len(dispatcher_calls) == 1
    assert "default_value" in dispatcher_calls[0]

