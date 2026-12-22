API = "/api/v1"


def test_health(client):
    res = client.get(f"{API}/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["mockMode"] is True
    assert body["ocr"] == {"ready": True, "engine": "mock"}
    assert body["translator"] == {"ready": True, "provider": "mock"}
    assert body["stt"] == {"ready": True, "engine": "mock"}


def test_ocr_mock(client, png_bytes):
    res = client.post(
        f"{API}/ocr",
        files={"image": ("frame.png", png_bytes, "image/png")},
        data={"frameId": "f-000123"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["frameId"] == "f-000123"
    assert (body["imageWidth"], body["imageHeight"]) == (1280, 720)
    assert body["blocks"][0]["text"] == "Welcome, adventurer!"
    assert body["blocks"][0]["bbox"] == {"x": 412, "y": 588, "width": 356, "height": 38}
    assert set(body["timings"]) == {"decodeMs", "ocrMs"}


def test_ocr_min_confidence_filters(client, png_bytes):
    res = client.post(
        f"{API}/ocr",
        files={"image": ("frame.png", png_bytes, "image/png")},
        data={"frameId": "f-1", "minConfidence": "0.99"},
    )
    assert res.json()["blocks"] == []


def test_ocr_rejects_unsupported_type(client):
    res = client.post(
        f"{API}/ocr",
        files={"image": ("a.gif", b"GIF89a", "image/gif")},
        data={"frameId": "f-1"},
    )
    assert res.status_code == 415
    assert res.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_ocr_rejects_broken_image(client):
    res = client.post(
        f"{API}/ocr",
        files={"image": ("a.png", b"not an image", "image/png")},
        data={"frameId": "f-1"},
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "IMAGE_DECODE_FAILED"


def test_translations_with_cache(client):
    payload = {
        "requestId": "r-000456",
        "sourceLanguage": "en",
        "targetLanguage": "ko",
        "items": [{"id": "b1", "text": "Welcome, adventurer!"}, {"id": "b2", "text": "ITEM SHOP"}],
    }
    first = client.post(f"{API}/translations", json=payload).json()
    assert first["requestId"] == "r-000456"
    assert [i["translatedText"] for i in first["items"]] == ["환영합니다, 모험가님!", "아이템 상점"]
    assert [i["cached"] for i in first["items"]] == [False, False]

    second = client.post(f"{API}/translations", json=payload).json()
    assert [i["cached"] for i in second["items"]] == [True, True]


def test_translations_unsupported_language(client):
    res = client.post(
        f"{API}/translations",
        json={
            "requestId": "r-1",
            "sourceLanguage": "en",
            "targetLanguage": "ja",
            "items": [{"id": "b1", "text": "hi"}],
        },
    )
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "UNSUPPORTED_LANGUAGE"


def test_translations_invalid_request(client):
    res = client.post(f"{API}/translations", json={"requestId": "r-1"})
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "INVALID_REQUEST"


def test_screen_translations_mock(client, png_bytes):
    res = client.post(
        f"{API}/screen-translations",
        files={"image": ("frame.png", png_bytes, "image/png")},
        data={"frameId": "f-000123", "targetLanguage": "ko"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["frameId"] == "f-000123"
    block = body["blocks"][0]
    assert block["text"] == "Welcome, adventurer!"
    assert block["translatedText"] == "환영합니다, 모험가님!"
    assert set(body["timings"]) == {"decodeMs", "ocrMs", "translateMs", "totalMs"}


def test_delete_session(client):
    assert client.delete(f"{API}/sessions/7d1e-unknown").status_code == 204


def test_health_stt_unavailable_does_not_change_status(client):
    from app.services.stt.base import UnavailableSpeechRecognizer

    client.app.state.speech_recognizer = UnavailableSpeechRecognizer("whisper")
    body = client.get(f"{API}/health").json()
    assert body["status"] == "ok"
    assert body["stt"] == {"ready": False, "engine": "whisper"}


def test_blocks_have_polygon_and_angle(client, png_bytes):
    """mock 처럼 기운 상자를 주지 않는 엔진은 bbox 네 꼭짓점과 angle 0 (OCR-08)."""
    corners = [[412, 588], [768, 588], [768, 626], [412, 626]]
    ocr = client.post(
        f"{API}/ocr",
        files={"image": ("frame.png", png_bytes, "image/png")},
        data={"frameId": "f1"},
    ).json()
    assert ocr["blocks"][0]["polygon"] == corners
    assert ocr["blocks"][0]["angle"] == 0
    screen = client.post(
        f"{API}/screen-translations",
        files={"image": ("frame.png", png_bytes, "image/png")},
        data={"frameId": "f1", "targetLanguage": "ko"},
    ).json()
    assert screen["blocks"][0]["polygon"] == corners
    assert screen["blocks"][0]["angle"] == 0
