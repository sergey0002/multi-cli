"""conftest.py — общие фикстуры для тестов multi-cli."""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def _isolated_tmp(monkeypatch, tmp_path):
    """Изолировать spill-хранилище и конфиг в tmp_path."""
    spill_dir = tmp_path / "spill"
    monkeypatch.setenv("MULTI_CLI_RESULTS", str(spill_dir))
    monkeypatch.setenv("MULTI_CLI_CONFIG", str(tmp_path / "no-config.json"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.delenv("MULTI_CLI_PLUGINS", raising=False)
    monkeypatch.chdir(tmp_path)
    from multi_cli import config, hints
    from multi_cli import plugins
    config.reset_cache()
    hints.reset_cache()
    plugins.reset_plugins()
    yield
    config.reset_cache()
    hints.reset_cache()
    plugins.reset_plugins()


@pytest.fixture
def cfg_factory(monkeypatch, tmp_path):
    """Создать конфиг-файл и вернуть путь."""
    def _make(cfg: dict) -> Path:
        p = tmp_path / "multi-cli.json"
        p.write_text(json.dumps(cfg), encoding="utf-8")
        monkeypatch.setenv("MULTI_CLI_CONFIG", str(p))
        from multi_cli import config
        config.reset_cache()
        return p
    return _make


@pytest.fixture
def sample_tree(tmp_path):
    """Дерево файлов для тестов поиска."""
    d = tmp_path / "src"
    d.mkdir()
    (d / "OrderService.py").write_text(
        "class OrderService:\n"
        "    def create_order(self, data):\n"
        "        order = self.repo.save(data)\n"
        "        return order\n"
        "    def get_order(self, id):\n"
        "        return self.repo.find(id)\n",
        encoding="utf-8",
    )
    (d / "OrderRepo.py").write_text(
        "class OrderRepo:\n"
        "    def save(self, data):\n"
        "        pass\n"
        "    def find(self, id):\n"
        "        return None\n",
        encoding="utf-8",
    )
    return d
