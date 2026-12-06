"""Root WSGI entrypoint delegating to smart-resume-ai-repo-master/backend/app.py."""

import importlib.util
import os
import sys

_REAL_BACKEND_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', 'smart-resume-ai-repo-master', 'backend')
)
if _REAL_BACKEND_DIR not in sys.path:
    sys.path.insert(0, _REAL_BACKEND_DIR)

_REAL_APP_PATH = os.path.join(_REAL_BACKEND_DIR, 'app.py')
_spec = importlib.util.spec_from_file_location('smart_resume_backend_app', _REAL_APP_PATH)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)

app = _module.app

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    debug_mode = os.environ.get('FLASK_DEBUG', 'false').strip().lower() in ('1', 'true', 'yes')
    app.run(host='0.0.0.0', port=port, debug=debug_mode)
