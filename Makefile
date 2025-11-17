.PHONY: help install test format lint type-check run build-sandbox clean

help:
	@echo "USB Forensics Workbench - Makefile"
	@echo ""
	@echo "Available targets:"
	@echo "  install       - Install package and dependencies"
	@echo "  test          - Run tests"
	@echo "  format        - Format code with black"
	@echo "  lint          - Lint code with ruff"
	@echo "  type-check    - Type check with mypy"
	@echo "  run           - Run the application"
	@echo "  build-sandbox - Build Docker sandbox image"
	@echo "  clean         - Clean build artifacts"

install:
	pip install -e ".[dev]"

test:
	pytest -v

format:
	black usb_fw/ tests/

lint:
	ruff check usb_fw/ tests/

type-check:
	mypy usb_fw/

run:
	python -m usb_fw.app

build-sandbox:
	docker build -f Dockerfile.sandbox -t usb-fw-sandbox:latest .

clean:
	find . -type d -name __pycache__ -exec rm -r {} +
	find . -type f -name "*.pyc" -delete
	find . -type f -name "*.pyo" -delete
	find . -type d -name "*.egg-info" -exec rm -r {} +
	rm -rf .pytest_cache .mypy_cache .ruff_cache

