"""Regression tests: 2027-01-01 live QA + video/PDF + agent quality."""
import pytest
from pydantic import ValidationError

from app.schemas.content import ArticleInput, ProjectInput, validate_video_url
from app.services.agent_brain import compose_fallback
from app.services.agent_intake import commitment_reply
from app.services.agent_prompt import build_system_prompt
from app.services.agent_text import asks_commitment


def test_video_url_accepts_youtube_and_vimeo():
    assert validate_video_url("https://www.youtube.com/watch?v=abc123XYZ_-")
    assert validate_video_url("https://youtu.be/abc123XYZ_-")
    assert validate_video_url("https://vimeo.com/123456789")
    assert validate_video_url("") == ""


@pytest.mark.parametrize("url", [
    "https://evil.example/embed/1",
    "http://www.youtube.com/watch?v=abc123XYZ_-",
    "javascript:alert(1)",
    "https://youtube.com.evil.example/watch?v=x",
])
def test_video_url_rejects_other_hosts(url):
    with pytest.raises(ValueError):
        validate_video_url(url)


def test_project_and_article_inputs_carry_new_fields():
    project = ProjectInput(title="P", video_url="https://youtu.be/abc123XYZ_-")
    assert project.video_url.endswith("abc123XYZ_-")
    with pytest.raises(ValidationError):
        ProjectInput(title="P", video_url="https://example.com/v.mp4")
    assert ArticleInput(title="A", pdf_media_id=7).pdf_media_id == 7


@pytest.mark.parametrize("text", [
    "Can you book me a meeting with Eban tomorrow at 10am?",
    "Please schedule a call with Eban",
    "احجز لي موعد مع إيبان بكره",
    "بدي اجتماع مع إيبان الساعة عشرة",
])
def test_meeting_booking_is_commitment(text):
    assert asks_commitment(text)


def test_meeting_reply_refuses_and_hands_to_eban():
    en = commitment_reply("en", "book a meeting tomorrow")
    ar = commitment_reply("ar", "احجز موعد اجتماع")
    assert "can't book" in en and "Eban" in en
    assert "ما بقدر أحدد موعد" in ar


def test_fallback_composes_one_language_without_dump():
    chunks = [
        {"source": "cms:profile", "title": "Profile",
         "text": "إيبان مهندس برمجيات وذكاء اصطناعي من غزة. يعمل بصورة مستقلة منذ يناير 2024 في تعلم الآلة والنماذج اللغوية."},
        {"source": "cms:page:services", "title": "Services & Availability",
         "text": "Available remotely from Gaza, Palestine for employment and freelance work. Services include AI agents and RAG."},
        {"source": "cms:page:services", "title": "Services & Availability",
         "text": "متاح للعمل عن بُعد من غزة للوظائف والعمل الحر. تشمل الخدمات وكلاء الذكاء الاصطناعي وأنظمة RAG."},
    ]
    reply = compose_fallback(chunks, "ar")
    assert reply and "Available remotely" not in reply
    assert "Profile —" not in reply and "•" not in reply
    assert reply.count("غزة") >= 1


def test_prompt_requires_thinking_and_synthesis():
    prompt = build_system_prompt("ar", [])
    assert "Think before answering" in prompt
    assert "never paste raw excerpts" in prompt
    assert "Never quote or imply a price" in prompt


def test_migration_revision_id_within_32_chars():
    import pathlib
    text = pathlib.Path("migrations/versions/0016_video_pdf.py").read_text()
    assert 'revision = "0016_video_pdf"' in text
    assert len("0016_video_pdf") <= 32
