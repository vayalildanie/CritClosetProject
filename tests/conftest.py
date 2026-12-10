import socket

import pytest


@pytest.fixture(autouse=True)
def _no_network(request, monkeypatch):
    """Offline tests must never touch the network. Tests marked `live` are exempt."""
    if request.node.get_closest_marker("live"):
        return

    def refuse(*args, **kwargs):
        raise RuntimeError("offline test tried to open a network connection")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
