import pytest

pytestmark = pytest.mark.db


def test_post_without_a_token_is_refused(client):
    resp = client.post("/playground/run",
                       json={"language": "python", "source": "print(1)"})
    assert resp.status_code in (400, 403)


def test_post_with_the_token_passes_the_guard(client):
    resp = client.post("/playground/run",
                       json={"language": "python", "source": "print(1)"},
                       headers={"X-CSRF-Token": client.csrf})
    assert resp.status_code not in (400, 403)


def test_razorpay_api_is_not_csrf_exempt(client):
    # The Razorpay endpoints run in the signed-in user's browser, so they
    # carry the session CSRF token like every other POST - a tokenless
    # request must be refused by the guard, not reach the view.
    resp = client.post("/api/create-order", json={})
    assert resp.status_code in (400, 403)
