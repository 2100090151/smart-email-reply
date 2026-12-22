import os
import tempfile

os.environ.update(DATA_DIR=tempfile.mkdtemp(), DATABASE_URL=os.environ.get("TEST_DATABASE_URL", ""), DEMO_MODE="true", RUN_WORKER="false",
                  LLM_MODEL="", EMBEDDING_MODEL="", GOOGLE_CLIENT_ID="gid", GOOGLE_CLIENT_SECRET="gs",
                  MICROSOFT_CLIENT_ID="mid", MICROSOFT_CLIENT_SECRET="ms", PUBLIC_URL="http://testserver")


def pytest_sessionfinish():
    from app import service
    service.worker.stop()
