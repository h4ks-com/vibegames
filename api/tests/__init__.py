import os
import tempfile

os.environ.update(
    GITHUB_API_TOKEN="test-token",
    GITHUB_REPOSITORY="https://github.com/h4ks-com/vibedgames-ai.git",
    PROJECTS_PATH="games",
    API_KEYS='["test-key"]',
    CAPTURE_API_URL="http://capture.test",
    CAPTURE_API_KEY="test-capture",
    DB_PATH=f"sqlite:///{tempfile.mkdtemp(prefix='vibegames-tests-')}/test.db",
    APP_URL="https://games.test",
    ENABLE_SUBDOMAINS="true",
    BASE_DOMAIN="games.test",
    LOGTO_ISSUER="https://logto.test/oidc",
    LOGTO_CLIENT_ID="test-client",
    LOGTO_CLIENT_SECRET="test-secret",
)
