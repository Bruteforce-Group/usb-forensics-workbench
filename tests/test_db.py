"""Tests for database operations."""

import tempfile
from datetime import datetime
from pathlib import Path

import pytest

from usb_fw.core.models import Case, Device, Image, Macro, MacroParameter
from usb_fw.infra.db import (
    Database,
    create_case,
    create_device,
    create_image,
    create_macro,
    get_case,
    get_device,
    get_image,
    get_macro,
    list_cases,
    list_images_for_case,
    list_macros,
)


@pytest.fixture
def temp_db() -> Database:
    """Create temporary database for testing."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    db = Database(db_path=db_path)
    yield db
    db_path.unlink(missing_ok=True)


def test_create_case(temp_db: Database) -> None:
    """Test case creation."""
    case = Case(
        id="test_case",
        display_name="Test Case",
        description="Test",
        status="open",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    create_case(case)
    retrieved = get_case("test_case")
    assert retrieved is not None
    assert retrieved.id == "test_case"


def test_create_device(temp_db: Database) -> None:
    """Test device creation."""
    device = Device(
        id="dev1",
        usb_id="dev1",
        serial="ABC123",
        description="Test Device",
        first_seen_at=datetime.utcnow(),
        last_seen_at=datetime.utcnow(),
    )
    create_device(device)
    retrieved = get_device("dev1")
    assert retrieved is not None
    assert retrieved.id == "dev1"


def test_create_image(temp_db: Database) -> None:
    """Test image creation."""
    # Create case first
    case = Case(
        id="test_case",
        display_name="Test",
        status="open",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    create_case(case)

    image = Image(
        id="img1",
        case_id="test_case",
        device_usb_id="dev1",
        image_path="images/test.dd",
        created_at=datetime.utcnow(),
        size_bytes=1000,
        hash_sha256="abc123",
    )
    create_image(image)
    retrieved = get_image("img1")
    assert retrieved is not None
    assert retrieved.case_id == "test_case"


def test_list_cases(temp_db: Database) -> None:
    """Test listing cases."""
    case1 = Case(
        id="case1",
        status="open",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    case2 = Case(
        id="case2",
        status="open",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    create_case(case1)
    create_case(case2)
    cases = list_cases()
    assert len(cases) >= 2
    assert any(c.id == "case1" for c in cases)
    assert any(c.id == "case2" for c in cases)


def test_macro_operations(temp_db: Database) -> None:
    """Test macro CRUD operations."""
    macro = Macro(
        name="test_macro",
        description="Test macro",
        parameters=[MacroParameter(name="arg1", description="Argument", required=True)],
        steps=["command {arg1}"],
    )
    create_macro(macro)

    retrieved = get_macro("test_macro")
    assert retrieved is not None
    assert retrieved.name == "test_macro"

    macros = list_macros()
    assert any(m.name == "test_macro" for m in macros)

