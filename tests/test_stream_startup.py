"""Exercise the integration with HA's provider attachment and idle lifecycle."""

import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


def camera_class():
    path = Path(__file__).resolve().parents[1] / "custom_components/eufy_nvr/camera.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    camera = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "EufyNvrCamera")
    camera.body = [node for node in camera.body if getattr(node, "name", "") in {
        "async_create_stream", "_arm_hls_idle_timer",
    }]
    assert len(camera.body) == 2

    class BaseCamera:
        async def async_create_stream(self):
            return self.stream

    camera.bases = [ast.Name(id="BaseCamera", ctx=ast.Load())]
    module = ast.fix_missing_locations(ast.Module(body=[camera], type_ignores=[]))
    namespace = {"BaseCamera": BaseCamera, "Any": object, "callback": lambda fn: fn}
    exec(compile(module, str(path), "exec"), namespace)
    return namespace["EufyNvrCamera"]


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["pending", "recording", "no-provider", "removed", "idle", "legacy", "none"])
async def test_hls_startup_timer_arms_only_for_current_hls_provider(mode):
    camera = camera_class()()
    camera.hass = SimpleNamespace(loop=asyncio.get_running_loop())
    providers = {}
    stream = SimpleNamespace(outputs=lambda: providers)
    if mode == "none":
        stream = None
    if mode == "legacy":
        stream = object()
    camera.stream = stream
    assert await camera.async_create_stream() is stream
    timer = SimpleNamespace(start=Mock(), idle=mode == "idle")
    if mode != "no-provider":
        name = "recorder" if mode == "recording" else "hls"
        providers[name] = SimpleNamespace(idle_timer=timer)
    if mode == "removed":
        camera.stream = None
    await asyncio.sleep(0)
    assert timer.start.call_count == int(mode == "pending")
