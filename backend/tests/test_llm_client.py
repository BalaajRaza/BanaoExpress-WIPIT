import pytest
from app.core.llm_client import OllamaClient, OllamaClientError
from app.config import OllamaSettings


def test_ollama_client_init():
    settings = OllamaSettings(
        base_url="http://localhost:11434",
        chat_model="qwen2.5:1.5b",
        embed_model="bge-m3:latest"
    )
    client = OllamaClient(settings)
    assert client.base_url == "http://localhost:11434"
    assert client.settings.chat_model == "qwen2.5:1.5b"


def test_ollama_client_unreachable():
    # Test client pointing to a dummy closed port
    bad_settings = OllamaSettings(base_url="http://127.0.0.1:54321")
    client = OllamaClient(bad_settings)
    assert client.is_alive() is False

