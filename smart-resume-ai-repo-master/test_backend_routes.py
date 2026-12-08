"""
Integration test for backend/app.py routes using Flask test_client
Tests /api/health, CORS OPTIONS, /api/ai/status, missing GROQ_API_KEY response, and static file routes.
"""
import sys
import os

# Ensure backend can be imported
sys.path.insert(0, os.path.abspath('.'))

import backend.app as server

app = server.app
client = app.test_client()

def test_health():
    res = client.get('/api/health')
    print("GET /api/health status_code:", res.status_code)
    assert res.status_code == 200, f"Expected 200, got {res.status_code}"
    data = res.get_json()
    print("Health response:", data)
    assert data['status'] == 'healthy', f"Expected status 'healthy', got {data.get('status')}"
    assert data['backend'] == 'running'
    assert 'database' in data
    assert 'ai' in data
    assert 'port' in data
    assert res.headers.get('Access-Control-Allow-Origin') == '*'
    print("✓ test_health PASSED")

def test_cors_preflight():
    res = client.options('/api/health')
    print("OPTIONS /api/health status_code:", res.status_code)
    assert res.status_code == 200
    assert res.headers.get('Access-Control-Allow-Origin') == '*'
    assert 'POST' in res.headers.get('Access-Control-Allow-Methods', '')

    vercel_origin = 'https://modified-project-repo-bwwj.vercel.app'
    preflight = client.options(
        '/api/groq-chat',
        headers={
            'Origin': vercel_origin,
            'Access-Control-Request-Method': 'POST',
            'Access-Control-Request-Headers': 'content-type,x-ai-api-key',
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get('Access-Control-Allow-Origin') == vercel_origin
    assert 'POST' in preflight.headers.get('Access-Control-Allow-Methods', '')
    assert 'x-ai-api-key' in preflight.headers.get('Access-Control-Allow-Headers', '').lower()
    print("✓ test_cors_preflight PASSED (Vercel origin, POST, and X-AI-API-Key allowed)")

def test_ai_status():
    res = client.get('/api/ai/status')
    print("GET /api/ai/status status_code:", res.status_code)
    assert res.status_code == 200
    data = res.get_json()
    print("AI status response:", data)
    assert 'groq_configured' in data
    assert 'key_status' in data
    print("✓ test_ai_status PASSED")

def test_ssl_verification():
    import ssl
    ctx = server.get_ssl_context()
    assert ctx.check_hostname is True, "SSLContext must strictly enforce check_hostname"
    assert ctx.verify_mode == ssl.CERT_REQUIRED, "SSLContext must enforce CERT_REQUIRED (never verify=False)"
    assert os.environ.get('SSL_CERT_FILE'), "SSL_CERT_FILE must be configured from certifi"
    print("✓ test_ssl_verification PASSED: Strict TLS verification confirmed active")

def _without_server_ai_env(fn):
    """Runs fn with server AI keys and load_dotenv_custom temporarily cleared."""
    keys = ('GROQ_API_KEY', 'GROK_API_KEY', 'XAI_API_KEY')
    saved_env = {k: os.environ.get(k) for k in keys}
    orig_loader = server.load_dotenv_custom
    for k in keys:
        os.environ.pop(k, None)
    server.load_dotenv_custom = lambda *args, **kwargs: None
    try:
        return fn()
    finally:
        server.load_dotenv_custom = orig_loader
        for k, v in saved_env.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)


def test_groq_missing_key():
    def _run():
        res = client.post('/api/groq-chat', json={'prompt': 'Hello world'})
        print("POST /api/groq-chat status_code:", res.status_code)
        data = res.get_json()
        print("Groq-chat response:", data)
        assert res.status_code == 503 or res.status_code == 400
        assert 'No AI API key configured' in data.get('error', '')
    _without_server_ai_env(_run)
    print("✓ Missing key error message properly returned to client")
    print("✓ test_groq_missing_key PASSED")


def test_cover_letter_missing_key():
    def _run():
        res = client.post('/api/ai/cover-letter', json={
            'company': 'Acme Inc',
            'role': 'Software Engineer',
            'job_description': 'Coding',
            'resume_text': 'Developer skills'
        })
        print("POST /api/ai/cover-letter status_code:", res.status_code)
        data = res.get_json()
        assert not data.get('success')
        assert res.status_code == 503 or res.status_code == 400
        assert 'No AI API key configured' in data.get('error', '')
    _without_server_ai_env(_run)
    print("✓ Cover letter missing key error message properly returned")
    print("✓ test_cover_letter_missing_key PASSED")


def test_configured_key():
    def _run():
        # Set a dummy key in os.environ temporarily to test detection and masking
        os.environ['GROQ_API_KEY'] = 'gsk_testdummykey1234567890abcdef'
        res = client.get('/api/health')
        assert res.status_code == 200
        data = res.get_json()
        assert data['ai']['groq_configured'] is True
        assert 'gsk_te' in data['ai']['key_status']
        assert 'cdef' in data['ai']['key_status']
        # Ensure full secret is masked and never exposed
        assert 'gsk_testdummykey1234567890abcdef' not in str(data)

        status_res = client.get('/api/ai/status')
        assert status_res.status_code == 200
        s_data = status_res.get_json()
        assert s_data['groq_configured'] is True
        assert s_data['configured'] is True
        assert 'gsk_testdummykey1234567890abcdef' not in str(s_data)
    _without_server_ai_env(_run)
    print("✓ test_configured_key PASSED: Masking & detection verified without leaking secret")


def test_configure_key_endpoint():
    # Deprecated endpoint must return 410 and NEVER persist keys into .env or os.environ
    before_env = {}
    for p in ['.env', 'backend/.env']:
        if os.path.exists(p):
            with open(p, 'r', encoding='utf-8') as f:
                before_env[p] = f.read()

    res = client.post('/api/ai/configure-key', json={'key': 'gsk_mocksecretkey998877665544332211'})
    assert res.status_code == 410, f"Expected 410 Gone, got {res.status_code}"
    data = res.get_json()
    assert data['success'] is False
    assert 'disabled' in data.get('error', '').lower()
    assert 'gsk_mocksecretkey998877665544332211' not in str(data)
    assert os.environ.get('GROQ_API_KEY') != 'gsk_mocksecretkey998877665544332211'

    for p, prev in before_env.items():
        with open(p, 'r', encoding='utf-8') as f:
            assert f.read() == prev, f"{p} must never be modified by /api/ai/configure-key"
    print("✓ test_configure_key_endpoint PASSED (410 Gone, server .env untouched)")


def test_groq_chat_byok_request_settings():
    from unittest import mock

    def _mock_response(status_code, payload):
        resp = mock.MagicMock()
        resp.status_code = status_code
        resp.ok = 200 <= status_code < 300
        resp.reason = 'Error'
        resp.text = ''
        resp.json.return_value = payload
        return resp

    def _run():
        before_env = {}
        for p in ['.env', 'backend/.env']:
            if os.path.exists(p):
                with open(p, 'r', encoding='utf-8') as f:
                    before_env[p] = f.read()

        # 1. xAI Grok BYOK works with zero server keys configured
        with mock.patch('requests.post', return_value=_mock_response(200, {
            'choices': [{'message': {'content': 'BYOK xAI connected'}}]
        })) as m_post:
            res = client.post(
                '/api/groq-chat',
                headers={'X-AI-API-Key': 'xai-userbyok-key-99998888'},
                json={'prompt': 'Reply OK', 'provider': 'xai', 'model': 'grok-4.7'},
            )
            assert res.status_code == 200, res.get_json()
            body = res.get_json()
            assert body['success'] is True
            assert body['provider'] == 'xai'
            assert body['model'] == 'grok-4.7'
            assert 'xai-userbyok-key-99998888' not in str(body)
            assert m_post.call_args[0][0] == 'https://api.x.ai/v1/chat/completions'
            assert m_post.call_args[1]['headers']['Authorization'] == 'Bearer xai-userbyok-key-99998888'

        # 2. Groq Cloud BYOK overrides an existing server key
        os.environ['XAI_API_KEY'] = 'xai-serverkey-should-not-be-used'
        with mock.patch('requests.post', return_value=_mock_response(200, {
            'choices': [{'message': {'content': 'BYOK Groq connected'}}]
        })) as m_post:
            res = client.post(
                '/api/groq-chat',
                headers={'X-AI-API-Key': 'gsk_userbyok_key_11112222'},
                json={'prompt': 'Reply OK', 'provider': 'groq', 'model': 'llama-3.1-8b-instant'},
            )
            assert res.status_code == 200, res.get_json()
            body = res.get_json()
            assert body['provider'] == 'groq'
            assert body['model'] == 'llama-3.1-8b-instant'
            assert m_post.call_args[0][0] == 'https://api.groq.com/openai/v1/chat/completions'
            assert m_post.call_args[1]['headers']['Authorization'] == 'Bearer gsk_userbyok_key_11112222'
        os.environ.pop('XAI_API_KEY', None)

        # 3. OpenAI-compatible BYOK provider uses custom base URL
        with mock.patch('requests.post', return_value=_mock_response(200, {
            'choices': [{'message': {'content': 'BYOK OpenAI-compatible connected'}}]
        })) as m_post:
            res = client.post(
                '/api/groq-chat',
                headers={'X-AI-API-Key': 'sk-or-byok-77776666'},
                json={
                    'prompt': 'Reply OK',
                    'provider': 'openai_compatible',
                    'api_base_url': 'https://openrouter.ai/api/v1',
                    'model': 'openai/gpt-4o-mini',
                },
            )
            assert res.status_code == 200, res.get_json()
            body = res.get_json()
            assert body['provider'] == 'openai_compatible'
            assert m_post.call_args[0][0] == 'https://openrouter.ai/api/v1/chat/completions'
            assert m_post.call_args[1]['headers']['Authorization'] == 'Bearer sk-or-byok-77776666'

        # 4. Server Default remains available when optional server key exists
        os.environ['GROQ_API_KEY'] = 'gsk_optional_server_fallback_key'
        with mock.patch('requests.post', return_value=_mock_response(200, {
            'choices': [{'message': {'content': 'Server default OK'}}]
        })) as m_post:
            res = client.post(
                '/api/groq-chat',
                json={'prompt': 'Reply OK', 'provider': 'server_default'},
            )
            assert res.status_code == 200, res.get_json()
            assert m_post.call_args[1]['headers']['Authorization'] == 'Bearer gsk_optional_server_fallback_key'
        os.environ.pop('GROQ_API_KEY', None)

        # 5. Actionable provider errors keep status, redact secret, and include CORS headers
        for code, payload, expected_type in [
            (401, {'error': {'message': 'Invalid key xai-err-secret-0000'}}, 'invalid_credentials'),
            (402, {'error': 'Payment required'}, 'insufficient_credits'),
            (403, {'error': 'Permission denied for project'}, 'forbidden'),
            (404, {'error': 'Model not found'}, 'model_unavailable'),
            (429, {'error': 'Rate limit exceeded'}, 'rate_limit'),
        ]:
            with mock.patch('requests.post', return_value=_mock_response(code, payload)):
                err_res = client.post(
                    '/api/groq-chat',
                    headers={
                        'Origin': 'https://modified-project-repo-bwwj.vercel.app',
                        'X-AI-API-Key': 'xai-err-secret-0000',
                    },
                    json={'prompt': 'Reply OK', 'provider': 'xai', 'model': 'grok-4.7'},
                )
                assert err_res.status_code == code, (code, err_res.status_code)
                err_body = err_res.get_json()
                assert err_body['error_type'] == expected_type, err_body
                assert 'xai-err-secret-0000' not in err_body.get('error', '')
                assert err_res.headers.get('Access-Control-Allow-Origin') == 'https://modified-project-repo-bwwj.vercel.app'
                assert 'x-ai-api-key' in err_res.headers.get('Access-Control-Allow-Headers', '').lower()

        for p, prev in before_env.items():
            with open(p, 'r', encoding='utf-8') as f:
                assert f.read() == prev, f"{p} must never be modified by BYOK requests"

    _without_server_ai_env(_run)
    print("✓ test_groq_chat_byok_request_settings PASSED")


def test_gemini_byok_adapter_and_routes():
    import io
    from contextlib import redirect_stdout
    from unittest import mock

    def _mock_response(status_code, payload):
        resp = mock.MagicMock()
        resp.status_code = status_code
        resp.ok = 200 <= status_code < 300
        resp.reason = 'Error'
        resp.text = ''
        resp.json.return_value = payload
        return resp

    def _run():
        before_env = {}
        for p in ['.env', 'backend/.env']:
            if os.path.exists(p):
                with open(p, 'r', encoding='utf-8') as f:
                    before_env[p] = f.read()

        # 1. Status metadata exposes native 'gemini' adapter and non-deprecated supported models
        st = client.get('/api/ai/status').get_json()
        assert 'gemini' in st.get('adapters', []), st
        gemini_models = st.get('supported_models', {}).get('gemini', [])
        assert 'gemini-3.8-flash' in gemini_models, gemini_models
        for deprecated in ('gemini-1.5-flash', 'gemini-1.5-pro', 'gemini-2.5-flash', 'gemini-2.5-pro'):
            assert deprecated not in gemini_models, f"Deprecated model {deprecated} must not be advertised"

        # 2. CORS preflight still allows X-AI-API-Key
        pre = client.options(
            '/api/groq-chat',
            headers={
                'Origin': 'https://modified-project-repo-bwwj.vercel.app',
                'Access-Control-Request-Method': 'POST',
                'Access-Control-Request-Headers': 'Content-Type, X-AI-API-Key',
            },
        )
        assert pre.status_code == 200
        assert 'x-ai-api-key' in pre.headers.get('Access-Control-Allow-Headers', '').lower()

        # 3. Chat endpoint routes to native Gemini REST endpoint with x-goog-api-key header (never URL param or Bearer)
        gemini_ok_payload = {
            'candidates': [{
                'content': {
                    'parts': [{'text': 'Gemini BYOK connected'}]
                },
                'finishReason': 'STOP',
            }]
        }
        with mock.patch('requests.post', return_value=_mock_response(200, gemini_ok_payload)) as m_post:
            res = client.post(
                '/api/groq-chat',
                headers={
                    'Origin': 'https://modified-project-repo-bwwj.vercel.app',
                    'X-AI-API-Key': 'AIzaTestGeminiKey99998888',
                },
                json={
                    'prompt': 'Reply OK',
                    'system_instruction': 'Be concise.',
                    'provider': 'gemini',
                    'model': 'gemini-3.8-flash',
                },
            )
            assert res.status_code == 200, res.get_json()
            body = res.get_json()
            assert body['success'] is True
            assert body['provider'] == 'gemini'
            assert body['model'] == 'gemini-3.8-flash'
            assert body['text'] == 'Gemini BYOK connected'
            assert 'AIzaTestGeminiKey99998888' not in str(body)

            called_url = m_post.call_args[0][0]
            called_headers = m_post.call_args[1]['headers']
            called_json = m_post.call_args[1]['json']
            assert called_url == 'https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent'
            assert '?key=' not in called_url
            assert called_headers.get('x-goog-api-key') == 'AIzaTestGeminiKey99998888'
            assert 'Authorization' not in called_headers
            assert called_json['systemInstruction']['parts'][0]['text'] == 'Be concise.'
            assert called_json['contents'][0]['parts'][0]['text'] == 'Reply OK'
            assert os.environ.get('GEMINI_API_KEY') is None

        # 4. Other existing AI routes (/api/ai/suggest-summary, /api/ai/cover-letter) use Gemini BYOK cleanly
        with mock.patch('requests.post', return_value=_mock_response(200, {
            'candidates': [{'content': {'parts': [{'text': 'Executive summary via Gemini.'}]}}]
        })) as m_post:
            sum_res = client.post(
                '/api/ai/suggest-summary',
                headers={'X-AI-API-Key': 'AIzaTestGeminiKey99998888'},
                json={'role': 'Backend Engineer', 'skills': 'Python, Flask', 'provider': 'gemini', 'model': 'gemini-3.5-flash-lite'},
            )
            assert sum_res.status_code == 200, sum_res.get_json()
            assert sum_res.get_json()['provider'] == 'gemini'
            assert 'gemini-3.5-flash-lite:generateContent' in m_post.call_args[0][0]

        with mock.patch('requests.post', return_value=_mock_response(200, {
            'candidates': [{'content': {'parts': [{'text': 'Dear Hiring Manager...'}]}}]
        })) as m_post:
            cl_res = client.post(
                '/api/ai/cover-letter',
                headers={'X-AI-API-Key': 'AIzaTestGeminiKey99998888'},
                json={'company': 'Google', 'role': 'Software Engineer', 'provider': 'gemini', 'model': 'gemini-3.1-pro-preview'},
            )
            assert cl_res.status_code == 200, cl_res.get_json()
            assert cl_res.get_json()['provider'] == 'gemini'
            assert 'gemini-3.1-pro-preview:generateContent' in m_post.call_args[0][0]

        # 5. Deprecated Gemini models are rejected cleanly without silent fallback
        for old_model in ('gemini-1.5-flash', 'gemini-2.5-pro'):
            dep_res = client.post(
                '/api/groq-chat',
                headers={'X-AI-API-Key': 'AIzaTestGeminiKey99998888'},
                json={'prompt': 'Hi', 'provider': 'gemini', 'model': old_model},
            )
            assert dep_res.status_code == 400, dep_res.get_json()
            assert dep_res.get_json()['error_type'] == 'model_unavailable'

        # 6. Gemini upstream errors (400 API_KEY_INVALID, 403, 404, 429 RESOURCE_EXHAUSTED) redact keys in response & logs
        log_buf = io.StringIO()
        with redirect_stdout(log_buf):
            for up_code, up_payload, exp_http, exp_type in [
                (
                    400,
                    {'error': {'code': 400, 'message': 'API key not valid for AIzaTestGeminiSecret7777', 'status': 'INVALID_ARGUMENT', 'details': [{'reason': 'API_KEY_INVALID'}]}},
                    401,
                    'invalid_credentials',
                ),
                (
                    400,
                    {'error': {'code': 400, 'message': 'User location is not supported for the API use.', 'status': 'FAILED_PRECONDITION'}},
                    400,
                    'location_unsupported',
                ),
                (
                    403,
                    {'error': {'code': 403, 'message': 'Permission denied for AIzaTestGeminiSecret7777', 'status': 'PERMISSION_DENIED'}},
                    403,
                    'forbidden',
                ),
                (
                    404,
                    {'error': {'code': 404, 'message': 'models/gemini-unknown is not found', 'status': 'NOT_FOUND'}},
                    404,
                    'model_unavailable',
                ),
                (
                    429,
                    {'error': {'code': 429, 'message': 'Quota exceeded for AIzaTestGeminiSecret7777', 'status': 'RESOURCE_EXHAUSTED'}},
                    429,
                    'rate_limit',
                ),
            ]:
                with mock.patch('requests.post', return_value=_mock_response(up_code, up_payload)):
                    err_res = client.post(
                        '/api/groq-chat',
                        headers={
                            'Origin': 'https://modified-project-repo-bwwj.vercel.app',
                            'X-AI-API-Key': 'AIzaTestGeminiSecret7777',
                        },
                        json={'prompt': 'Reply OK', 'provider': 'gemini', 'model': 'gemini-3.8-flash'},
                    )
                    assert err_res.status_code == exp_http, (up_code, err_res.status_code, err_res.get_json())
                    err_body = err_res.get_json()
                    assert err_body['error_type'] == exp_type, err_body
                    assert 'AIzaTestGeminiSecret7777' not in str(err_body)
                    assert err_res.headers.get('Access-Control-Allow-Origin') == 'https://modified-project-repo-bwwj.vercel.app'
                    assert 'x-ai-api-key' in err_res.headers.get('Access-Control-Allow-Headers', '').lower()
                    if exp_type == 'location_unsupported':
                        err_lower = err_body.get('error', '').lower()
                        assert 'location' in err_lower or 'eligibility' in err_lower, err_body
                        assert 'outbound ip' in err_lower, err_body
                        assert 'vpn' not in err_lower and 'proxy' not in err_lower, err_body

        assert 'AIzaTestGeminiSecret7777' not in log_buf.getvalue()

        for p, prev in before_env.items():
            with open(p, 'r', encoding='utf-8') as f:
                assert f.read() == prev, f"{p} must never be modified by Gemini BYOK requests"

    _without_server_ai_env(_run)
    print("✓ test_gemini_byok_adapter_and_routes PASSED")


def test_gemini_server_fallback_and_override():
    import io
    from contextlib import redirect_stdout
    from unittest import mock

    def _mock_response(status_code, payload):
        resp = mock.MagicMock()
        resp.status_code = status_code
        resp.ok = 200 <= status_code < 300
        resp.reason = 'Error'
        resp.text = ''
        resp.json.return_value = payload
        return resp

    def _run():
        before_env = {}
        for p in ['.env', 'backend/.env']:
            if os.path.exists(p):
                with open(p, 'r', encoding='utf-8') as f:
                    before_env[p] = f.read()

        # 1. Missing GEMINI_API_KEY returns clear setup message without breaking other providers
        miss_res = client.post(
            '/api/groq-chat',
            json={'prompt': 'Hello', 'provider': 'gemini', 'model': 'gemini-3.8-flash'},
        )
        assert miss_res.status_code == 503, miss_res.get_json()
        miss_body = miss_res.get_json()
        assert miss_body['error_type'] == 'not_configured'
        assert 'GEMINI_API_KEY' in miss_body['error']

        # Other BYOK providers still work when GEMINI_API_KEY is absent
        with mock.patch('requests.post', return_value=_mock_response(200, {
            'choices': [{'message': {'content': 'Groq still works'}}]
        })):
            g_res = client.post(
                '/api/groq-chat',
                headers={'X-AI-API-Key': 'gsk_otherprovider_key_12345678'},
                json={'prompt': 'Hi', 'provider': 'groq', 'model': 'llama-3.3-70b-versatile'},
            )
            assert g_res.status_code == 200, g_res.get_json()

        # 2. Server-side GEMINI_API_KEY fallback works when user provides no key, and is never leaked
        server_secret = 'AIzaServerSharedSecret55556666'
        os.environ['GEMINI_API_KEY'] = server_secret

        st_res = client.get('/api/ai/status')
        assert st_res.status_code == 200
        st_body = st_res.get_json()
        assert st_body['gemini_configured'] is True
        assert st_body['active_provider'] == 'gemini'
        assert server_secret not in str(st_body)

        with mock.patch('requests.post', return_value=_mock_response(200, {
            'candidates': [{'content': {'parts': [{'text': 'Server Gemini fallback OK'}]}}]
        })) as m_post:
            fb_res = client.post(
                '/api/groq-chat',
                json={'prompt': 'Reply OK', 'provider': 'gemini', 'model': 'gemini-3.8-flash'},
            )
            assert fb_res.status_code == 200, fb_res.get_json()
            fb_body = fb_res.get_json()
            assert fb_body['provider'] == 'gemini'
            assert fb_body['text'] == 'Server Gemini fallback OK'
            assert server_secret not in str(fb_body)
            assert m_post.call_args[1]['headers'].get('x-goog-api-key') == server_secret
            assert '?key=' not in m_post.call_args[0][0]

        with mock.patch('requests.post', return_value=_mock_response(200, {
            'candidates': [{'content': {'parts': [{'text': 'Server default via Gemini OK'}]}}]
        })) as m_post:
            sd_res = client.post(
                '/api/groq-chat',
                json={'prompt': 'Reply OK', 'provider': 'server_default'},
            )
            assert sd_res.status_code == 200, sd_res.get_json()
            assert sd_res.get_json()['provider'] == 'gemini'
            assert m_post.call_args[1]['headers'].get('x-goog-api-key') == server_secret

        # 3. User-supplied Gemini key strictly overrides shared GEMINI_API_KEY and never silently falls back on error
        user_secret = 'AIzaUserOverrideSecret99990000'
        with mock.patch('requests.post', return_value=_mock_response(200, {
            'candidates': [{'content': {'parts': [{'text': 'User BYOK override OK'}]}}]
        })) as m_post:
            byok_res = client.post(
                '/api/groq-chat',
                headers={'X-AI-API-Key': user_secret},
                json={'prompt': 'Reply OK', 'provider': 'gemini', 'model': 'gemini-3.5-flash-lite'},
            )
            assert byok_res.status_code == 200, byok_res.get_json()
            assert byok_res.get_json()['text'] == 'User BYOK override OK'
            assert m_post.call_args[1]['headers'].get('x-goog-api-key') == user_secret
            assert user_secret not in str(byok_res.get_json())
            assert server_secret not in str(byok_res.get_json())

        # Both user key and server key are redacted in error responses and stdout logs; no fallback on BYOK 401
        log_buf = io.StringIO()
        with redirect_stdout(log_buf):
            with mock.patch('requests.post', return_value=_mock_response(
                400,
                {'error': {'code': 400, 'message': f'API key not valid: {user_secret}', 'status': 'INVALID_ARGUMENT', 'details': [{'reason': 'API_KEY_INVALID'}]}},
            )) as m_post:
                err_res = client.post(
                    '/api/groq-chat',
                    headers={'X-AI-API-Key': user_secret},
                    json={'prompt': 'Reply OK', 'provider': 'gemini', 'model': 'gemini-3.8-flash'},
                )
                assert err_res.status_code == 401, err_res.get_json()
                assert m_post.call_count == 1, 'User BYOK failure must not silently fall back to server GEMINI_API_KEY'
                assert user_secret not in str(err_res.get_json())
                assert server_secret not in str(err_res.get_json())

            with mock.patch('requests.post', return_value=_mock_response(
                400,
                {'error': {'code': 400, 'message': f'API key not valid: {server_secret}', 'status': 'INVALID_ARGUMENT', 'details': [{'reason': 'API_KEY_INVALID'}]}},
            )):
                srv_err = client.post(
                    '/api/groq-chat',
                    json={'prompt': 'Reply OK', 'provider': 'gemini', 'model': 'gemini-3.8-flash'},
                )
                assert srv_err.status_code == 401, srv_err.get_json()
                assert server_secret not in str(srv_err.get_json())

        captured_logs = log_buf.getvalue()
        assert user_secret not in captured_logs
        assert server_secret not in captured_logs

        os.environ.pop('GEMINI_API_KEY', None)
        for p, prev in before_env.items():
            with open(p, 'r', encoding='utf-8') as f:
                assert f.read() == prev, f"{p} must never be modified"

    _without_server_ai_env(_run)
    print("✓ test_gemini_server_fallback_and_override PASSED")


if __name__ == '__main__':
    print("==================================================")
    print("STARTING BACKEND FLASK ROUTE INTEGRATION TESTS")
    print("==================================================")
    test_ssl_verification()
    test_health()
    test_cors_preflight()
    test_ai_status()
    test_groq_missing_key()
    test_cover_letter_missing_key()
    test_configured_key()
    test_configure_key_endpoint()
    test_groq_chat_byok_request_settings()
    test_gemini_byok_adapter_and_routes()
    test_gemini_server_fallback_and_override()
    print("==================================================")
    print("ALL BACKEND FLASK ROUTE TESTS PASSED!")
    print("==================================================")
