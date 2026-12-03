"""Unit tests for LLM env/backends (no live network)."""

import os
import unittest
from unittest import mock

from lore import llm
from lore.llm import (
    default_backend,
    default_model_name,
    default_timeout_seconds,
    llm_settings,
    set_llm_backend,
)


class LlmConfigTests(unittest.TestCase):
    def setUp(self):
        set_llm_backend(None)

    def tearDown(self):
        set_llm_backend(None)

    def test_openai_env_preferred(self):
        env = {
            "OPENAI_BASE_URL": "http://golem:4000/v1",
            "OPENAI_API_KEY": "test-key",
            "OPENAI_MODEL": "Gemma-4-26B-A4B",
            "OPENAI_TEMPERATURE": "0",
            "OPENAI_MAX_TOKENS": "256",
            "OPENAI_SEED": "0",
            "OPENAI_TIMEOUT_SECONDS": "120",
            "LORE_MODEL": "qwen2.5:7b",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            for key in ("LORE_LLM_TIMEOUT", "LORE_LLM_BASE_URL", "LORE_BACKEND"):
                os.environ.pop(key, None)
            self.assertEqual(default_backend(), "openai")
            self.assertEqual(default_model_name(), "Gemma-4-26B-A4B")
            self.assertEqual(default_model_name("ollama"), "qwen2.5:7b")
            self.assertEqual(default_timeout_seconds(), 120)
            settings = llm_settings("openai")
            self.assertEqual(settings["backend"], "openai")
            self.assertEqual(settings["base_url"], "http://golem:4000/v1")

    def test_switch_to_ollama(self):
        env = {
            "OPENAI_BASE_URL": "http://golem:4000/v1",
            "OPENAI_MODEL": "Gemma-4-26B-A4B",
            "LORE_MODEL": "qwen2.5:7b",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            self.assertEqual(set_llm_backend("ollama"), "ollama")
            self.assertEqual(default_backend(), "ollama")
            self.assertEqual(default_model_name(), "qwen2.5:7b")
            self.assertEqual(llm_settings()["backend"], "ollama")

    def test_ollama_fallback_without_base_url(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            for key in (
                "OPENAI_BASE_URL",
                "LORE_LLM_BASE_URL",
                "OPENAI_MODEL",
                "LORE_MODEL",
                "LORE_BACKEND",
                "OLLAMA_MODEL",
            ):
                os.environ.pop(key, None)
            llm._backend_override = None
            self.assertEqual(default_backend(), "ollama")
            self.assertEqual(llm_settings()["backend"], "ollama")
            self.assertIsNone(default_model_name())


if __name__ == "__main__":
    unittest.main()
