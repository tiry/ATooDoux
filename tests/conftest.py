"""Shared test fixtures for AgentTooDoux tests."""

import pytest

from agenttoodoux.db import DBManager


@pytest.fixture
def db() -> DBManager:
    """Provide a fresh in-memory database for each test."""
    manager = DBManager("sqlite:///:memory:")
    manager.create_tables()
    return manager
