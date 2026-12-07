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
    print("==================================================")
    print("ALL BACKEND FLASK ROUTE TESTS PASSED!")
    print("==================================================")
