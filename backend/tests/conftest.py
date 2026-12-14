"""Shared test fixtures."""

import shutil

import pytest

from margin.agent import prompt


@pytest.fixture(autouse=True)
def isolated_prompt_lock(tmp_path_factory, monkeypatch):
    """Tests that start eval runs write to a copy of the prompt lock, never the real one."""
    copy = tmp_path_factory.mktemp("lock") / "prompt_lock.json"
    shutil.copy(prompt.PROMPT_LOCK, copy)
    monkeypatch.setattr(prompt, "PROMPT_LOCK", copy)
    return copy
