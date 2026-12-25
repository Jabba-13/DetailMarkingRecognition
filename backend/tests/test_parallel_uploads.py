from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID

from fastapi.testclient import TestClient

from app.main import create_app


def test_parallel_uploads_keep_each_operators_photos_separate(settings, repository, auth, storage):
    users = 3
    rounds = 5
    start = Barrier(users, timeout=10)
    with TestClient(create_app(session_factory=repository)) as client:
        client.app.state.auth = auth

        def upload(operator):
            login = client.post(
                "/api/auth/login",
                json={
                    "username": f"operator-{operator}",
                    "password": "correct-password",
                    "device_id": f"{operator:064x}",
                },
            )
            assert login.status_code == 200
            tokens = login.json()
            identifiers = set()
            for index in range(rounds):
                photo = f"photo-{operator}-{index}".encode()
                start.wait()
                response = client.post(
                    "/api/recognitions",
                    headers={"Authorization": f"Bearer {tokens['access_token']}"},
                    files={"photo": ("part.jpg", photo, "image/jpeg")},
                )
                assert response.status_code == 200
                identifier = UUID(response.json()["recognition_id"])
                context = client.app.state.recognition.get_context(identifier, tokens["user_id"])
                assert context.photo == photo
                identifiers.add(identifier)
            return identifiers

        with ThreadPoolExecutor(max_workers=users) as pool:
            batches = list(pool.map(upload, range(users)))
        assert len(set.union(*batches)) == users * rounds
        assert not storage.put_calls
