"""
Integration test for GLM API translation
This test mocks the GLM API and verifies the request format matches Z.AI API spec.
"""

import pytest
import asyncio
import json
from unittest.mock import AsyncMock, patch, MagicMock, Mock
from httpx import Response, RequestError

# Test imports - adjust based on your project structure
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

# Mock the settings and environment
from pydantic_settings import BaseSettings


# Import the module (not the function directly so we can patch)
import main


class TestGLMAPITranslation:
    """Test suite for GLM API translation functionality"""

    @pytest.fixture
    def mock_httpx_client(self):
        """Create a mock httpx AsyncClient"""
        with patch('httpx.AsyncClient') as mock_client_class:
            mock_client = AsyncMock()
            mock_client_class.return_value.__aenter__.return_value = mock_client
            yield mock_client

    @pytest.fixture
    def sample_translation_response(self):
        """Sample successful GLM API response"""
        return {
            "id": "chatcmpl-123",
            "object": "chat.completion",
            "created": 1699012345,
            "model": "glm-4.7-flash",
            "choices": [{
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": "这是翻译后的中文字幕文本。\n这是第二行。"
                }
            }],
            "usage": {
                "prompt_tokens": 50,
                "completion_tokens": 20,
                "total_tokens": 70
            }
        }

    def test_translate_text_request_format(self, mock_httpx_client, sample_translation_response):
        """Test that translate_text sends correctly formatted requests to GLM API"""
        # Setup mock response
        mock_response = MagicMock(spec=Response)
        mock_response.status_code = 200
        mock_response.json.return_value = sample_translation_response
        mock_httpx_client.post.return_value = mock_response

        # Run the translation
        result = asyncio.run(main.translate_text("Hello, world!", "zh", "en"))

        # Verify result
        assert result is not None
        assert "翻译后" in result

        # Verify the request was made
        assert mock_httpx_client.post.call_count == 1

        # Get the call arguments
        call_args = mock_httpx_client.post.call_args

        # Verify URL
        assert call_args[0][0] == "https://api.z.ai/api/paas/v4/chat/completions"

        # Verify headers
        headers = call_args[1]['headers']
        assert headers["Authorization"] == "Bearer a2608a0738464d07a3465137786f35d2.kfgcaUxhzhcK4vrx"
        assert headers["Content-Type"] == "application/json"

        # Verify request body format
        request_body = call_args[1]['json']
        assert "model" in request_body
        assert request_body["model"] == "glm-4.7-flash"
        assert "messages" in request_body
        assert len(request_body["messages"]) == 1
        assert request_body["messages"][0]["role"] == "user"
        assert "Hello, world!" in request_body["messages"][0]["content"]
        assert "Chinese" in request_body["messages"][0]["content"]  # Target language in prompt
        assert request_body["temperature"] == 0.3
        assert request_body["max_tokens"] == 4000

        print("✓ Request format matches Z.AI GLM API specification")

    def test_translate_text_with_retry_on_rate_limit(self, mock_httpx_client, sample_translation_response):
        """Test that translate_text retries on rate limit (429)"""
        # Setup mock responses: first 2 return 429, third succeeds
        rate_limit_response = MagicMock(spec=Response)
        rate_limit_response.status_code = 429
        rate_limit_response.headers = {'Retry-After': '0.5'}
        rate_limit_response.text = "Rate limit exceeded"

        success_response = MagicMock(spec=Response)
        success_response.status_code = 200
        success_response.json.return_value = sample_translation_response

        mock_httpx_client.post.side_effect = [
            rate_limit_response,
            rate_limit_response,
            success_response
        ]

        # Run the translation
        result = asyncio.run(main.translate_text("Hello", "zh", "en"))

        # Verify it succeeded after retries
        assert result is not None
        assert mock_httpx_client.post.call_count == 3

        print("✓ Retry logic works correctly for rate limits")

    def test_translate_text_handles_4xx_errors(self, mock_httpx_client):
        """Test that translate_text doesn't retry on 4xx errors (except 429)"""
        # Setup mock 400 error
        error_response = MagicMock(spec=Response)
        error_response.status_code = 400
        error_response.json.return_value = {
            "error": {
                "message": "Invalid request",
                "type": "invalid_request_error"
            }
        }

        mock_httpx_client.post.return_value = error_response

        # Run the translation
        result = asyncio.run(main.translate_text("Hello", "zh", "en"))

        # Verify it failed without retries
        assert result is None
        assert mock_httpx_client.post.call_count == 1  # Only called once

        print("✓ Client errors (4xx) are handled without retries")

    def test_translate_text_handles_empty_text(self, mock_httpx_client):
        """Test that translate_text handles empty text gracefully"""
        result = asyncio.run(main.translate_text("", "zh", "en"))
        assert result == ""

        result = asyncio.run(main.translate_text("   ", "zh", "en"))
        assert result == "   "

        # Verify no API call was made
        assert mock_httpx_client.post.call_count == 0

        print("✓ Empty text is handled gracefully")

    def test_translate_text_missing_token(self, mock_httpx_client):
        """Test that translate_text handles missing API token"""
        with patch.object(main.settings, 'glm_api_token', ""):
            result = asyncio.run(main.translate_text("Hello", "zh", "en"))

            # Verify it failed early without making API calls
            assert result is None
            assert mock_httpx_client.post.call_count == 0

            print("✓ Missing API token is handled gracefully")


def test_env_example_configuration():
    """Verify .env.example has all required configuration"""
    env_example_path = Path(__file__).parent.parent / '.env.example'
    assert env_example_path.exists(), ".env.example file should exist"

    content = env_example_path.read_text()

    # Check required configuration options
    required_vars = [
        'GLM_API_TOKEN',
        'GLM_API_BASE',
        'GLM_MODEL',
        'GLM_TEMPERATURE',
        'GLM_MAX_TOKENS',
        'GLM_MAX_RETRIES',
        'GLM_RETRY_DELAY'
    ]

    for var in required_vars:
        assert var in content, f"{var} should be in .env.example"

    print("✓ .env.example contains all required configuration")


if __name__ == "__main__":
    # Run tests
    test_env_example_configuration()

    test_suite = TestGLMAPITranslation()

    # Run individual tests
    print("\n=== Running GLM API Integration Tests ===\n")

    print("Test 1: Request format")
    test_instance = test_suite.__class__()
    test_instance.test_translate_text_request_format(
        test_instance.mock_httpx_client.__func__(test_suite),
        test_instance.sample_translation_response.__func__(test_suite)
    )

    print("\nTest 2: Retry on rate limit")
    test_instance.test_translate_text_with_retry_on_rate_limit(
        test_instance.mock_httpx_client.__func__(test_suite),
        test_instance.sample_translation_response.__func__(test_suite)
    )

    print("\nTest 3: Handle 4xx errors")
    test_instance.test_translate_text_handles_4xx_errors(
        test_instance.mock_httpx_client.__func__(test_suite)
    )

    print("\nTest 4: Handle empty text")
    test_instance.test_translate_text_handles_empty_text(
        test_instance.mock_httpx_client.__func__(test_suite)
    )

    print("\nTest 5: Handle missing token")
    test_instance.test_translate_text_missing_token(
        test_instance.mock_httpx_client.__func__(test_suite)
    )

    print("\n=== All tests passed! ===")
