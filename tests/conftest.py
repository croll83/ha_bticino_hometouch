"""Fixtures for BTicino Hometouch tests.

Run from the repo root (offline, nothing connects to BTicino):
    pip install pytest-homeassistant-custom-component PyTurboJPEG
    pytest tests -o asyncio_mode=auto
"""
import sys
from pathlib import Path

import pytest

# Make "custom_components" importable when pytest runs from the repo root
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading custom_components/ in every test."""
    yield
