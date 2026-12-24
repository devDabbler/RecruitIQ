"""Reading scans and photos from the page picture, with OCR as the second reader.

No AI and no database: the hosted model is a stand-in that returns a fixed
transcription and records every picture it was handed. The tests that need
both readers need the tesseract program and are skipped where it is missing.

What is pinned here:

* what counts as a disagreement between two readings, and what does not;
* which reading the parser uses, and what it records, in each of the four
  situations (both readers, model only, OCR only, neither);
* what leaves the server: only pages that are pictures, only to a hosted
  provider already in the parsing chain, never to the local model.
"""
import asyncio
import base64
import io
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from backend.services.llm.base import AllProvidersFailedError, LLMResult, ProviderError
from backend.services.llm.chain import build_image_chain
from backend.services.llm.ollama_provider import OllamaProvider
from backend.services.llm.openai_compat_provider import OpenAICompatProvider
from backend.utils.resume_parsing import text_extraction as tx
from backend.utils.resume_parsing.extractors.structured_extractor import create_extraction_prompt
from backend.utils.resume_parsing.image_reading import (
    MAX_PHOTO_SIDE,
    TRANSCRIBE_PROMPT,
    compare_readings,
)
from backend.utils.resume_parsing.resume_parser_main import ResumeParser
from backend.utils.resume_parsing.text_extraction import UnreadableFileError, extract_text
from evals import corpus_scorer as scorer
from evals import run_corpus_eval
from evals.corpus import layout
from evals.corpus.personas import BY_ID
from evals.run_corpus_eval import perfect_answer

CORPUS = Path(__file__).resolve().parents[2] / "evals" / "corpus"
FILES = CORPUS / "files"
MANIFEST = json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))
PICTURES = ("pdf_scan", "jpg_photo", "png_screenshot")
PICTURE_FILES = [m for m in MANIFEST if m["variant"] in PICTURES]

needs_ocr = pytest.mark.skipif(not tx.ocr_available(), reason="tesseract is not installed")


def _run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


class VisionService:
    """Stands in for the LLM service: a parsing model that answers perfectly
    and a hosted image reader that returns ``transcript``."""

    model = "fake"

    def __init__(self, persona_id, transcript=None, fail=False):
        self.answer = perfect_answer(BY_ID[persona_id])
        self.transcript = layout.canonical_text(BY_ID[persona_id]) if transcript is None else transcript
        self.fail = fail
        self.pictures = []  # one list of data URLs per call
        self.prompts = []

    def image_chain(self):
        return SimpleNamespace(providers=[SimpleNamespace(name="openrouter", model="test/vision")])

    async def transcribe_images(self, prompt, images, *, max_tokens):
        self.prompts.append(prompt)
        self.pictures.append(list(images))
        if self.fail:
            raise AllProvidersFailedError([ProviderError("openrouter", "HTTP 404: no endpoints found")])
        return LLMResult(text=self.transcript, provider="openrouter", model="test/vision")

    async def generate_structured(self, *_a, **_k):
        return self.answer

    async def generate_text_async(self, *_a, **_k):
        return json.dumps(self.answer)


def _parse(service, path):
    return _run(ResumeParser(llm_service=service).parse_resume(str(path)))


def _picture(data_url):
    from PIL import Image

    assert data_url.startswith("data:image/jpeg;base64,")
    return Image.open(io.BytesIO(base64.b64decode(data_url.split(",", 1)[1])))


# ------------------------------------------------ comparing two readings --

def test_two_identical_readings_do_not_disagree():
    text = "Maya Chen\nSenior Engineer\n- Led a team of 6 engineers"
    assert compare_readings(text, text) == []


def test_a_missing_space_is_a_disagreement_and_names_its_line():
    """The error this exists for: OCR joins two words, the parser copies it."""
    ocr = "Senior Engineer\nLeda team of 6 engineers"
    model = "Senior Engineer\n- Led a team of 6 engineers"
    assert compare_readings(ocr, model) == [
        {"ocr": "Leda", "model": "Led a", "line": "- Led a team of 6 engineers"}
    ]


def test_the_order_of_lines_and_columns_is_not_a_disagreement():
    """OCR reads a sidebar after the main column, the model before it."""
    main = "Journeyman Electrician\nRan a crew of 4\nApprentice Electrician\nPulled wire"
    side = "SKILLS\nConduit bending\nBlueprint reading"
    assert compare_readings(main + "\n" + side, side + "\n\n" + main) == []


def test_a_line_wrapped_at_a_different_word_is_not_a_disagreement():
    ocr = "Closed $2.8M in new business in 2020 and\nfinished at 134% of quota"
    model = "Closed $2.8M in new business in 2020 and finished at\n134% of quota"
    assert compare_readings(ocr, model) == []
    assert compare_readings(ocr, ocr.replace("\n", " ")) == []


def test_bullet_marks_capitals_and_outside_punctuation_are_ignored():
    ocr = "• Managed 9 Account Executives,\n\"Top performer\" 2020"
    model = "- managed 9 account executives\nTop performer 2020"
    assert compare_readings(ocr, model) == []


def test_accents_and_punctuation_inside_a_word_are_compared():
    found = compare_readings("Tomas Herrera\njamal edwards@example.com", "Tomás Herrera\njamal.edwards@example.com")
    assert [(d["ocr"], d["model"]) for d in found] == [
        ("Tomas", "Tomás"),
        ("jamal edwards@example.com", "jamal.edwards@example.com"),
    ]


def test_words_only_one_reader_saw_are_reported_with_the_other_side_empty():
    ocr = "Regional Sales Manager\nClearWave Software\nReferences available on request"
    model = "Regional Sales Manager\nClearWave Software\nBoston, MA"
    found = compare_readings(ocr, model)
    assert {"ocr": "References available on request", "model": "", "line": "References available on request"} in found
    assert {"ocr": "", "model": "Boston, MA", "line": "Boston, MA"} in found
    assert len(found) == 2


def test_an_illegible_mark_shows_up_against_the_word_ocr_read():
    found = compare_readings("Certified Welder, 2019", "Certified [illegible], 2019")
    assert [(d["ocr"], d["model"]) for d in found] == [("Welder,", "[illegible],")]


def test_two_lines_run_together_by_one_reader_are_reported_once():
    """OCR lost the "I" and ran the issuer, set against the right margin,
    into the certificate's line. The model has the issuer on a line of its
    own. That used to be two findings: "I" against "Scrum.org, 2020", and
    "Scrum.org, 2020" as a line OCR never read."""
    ocr = "Certifications\nProfessional Scrum Master Scrum.org, 2020\nOhio University"
    model = "Certifications\nProfessional Scrum Master I\nScrum.org, 2020\nOhio University"
    assert compare_readings(ocr, model) == [
        {"ocr": "", "model": "I", "line": "Professional Scrum Master I"},
    ]


def test_one_word_read_two_ways_on_different_lines_is_one_disagreement():
    """"IIBA," on its own line for the model, "IBA," at the end of the line
    above for OCR: one word, two readings, both shown."""
    ocr = "Certified Business Analysis Professional (CBAP) IBA, 2019\nOhio University"
    model = "Certified Business Analysis Professional (CBAP)\nIIBA, 2019\nOhio University"
    assert compare_readings(ocr, model) == [
        {"ocr": "IBA,", "model": "IIBA,", "line": "IIBA, 2019"},
    ]


def test_dates_the_readers_put_beside_different_jobs_are_still_two_disagreements():
    ocr = "Analyst at Northwind 2019\nManager at Contoso 2020"
    model = "Analyst at Northwind 2020\nManager at Contoso 2019"
    found = compare_readings(ocr, model)
    assert [(d["ocr"], d["model"]) for d in found] == [("2019", "2020"), ("2020", "2019")]


def test_short_words_one_reader_each_saw_are_not_joined_into_one():
    """Two letters are too few to call two leftovers the same word."""
    ocr = "Led the migration\nto"
    model = "Led the migration\nTX"
    found = compare_readings(ocr, model)
    assert {"ocr": "to", "model": "", "line": "to"} in found
    assert {"ocr": "", "model": "TX", "line": "TX"} in found


@needs_ocr
@pytest.mark.parametrize("entry", PICTURE_FILES, ids=[m["file"] for m in PICTURE_FILES])
def test_real_ocr_against_the_true_text_disagrees_on_a_few_words_only(entry):
    """OCR's reading of each scan and photo against the text the file was
    made from. The real disagreements are OCR's few misreadings; a moved
    line or a whole column must not be among them."""
    ocr = extract_text(str(FILES / entry["file"])).text
    found = compare_readings(ocr, layout.canonical_text(BY_ID[entry["persona"]]))
    assert len(found) <= 6, found
    for d in found:
        assert len((d["ocr"] or d["model"]).split()) <= 3, d


# ------------------------------------------------- both readers at work --

@needs_ocr
def test_a_scan_is_parsed_from_the_models_reading_and_ocr_is_the_second_reader():
    service = VisionService("c01")
    result = _parse(service, FILES / "c01-pdf-scan.pdf")
    report = result.fidelity

    assert report["read_method"] == "pdf-model"
    assert report["readers"] == ["model", "ocr"]
    assert report["reading_model"] == "openrouter:test/vision"
    # The text that was parsed and kept is the model's, not OCR's.
    assert "Led a team of 6 engineers" in result.raw_text
    assert scorer.score_document(result.to_dict(), BY_ID["c01"])["perfect"]

    # Every disagreement is recorded with both readings and the line.
    assert report["reader_disagreement_count"] == len(report["reader_disagreements"])
    for d in report["reader_disagreements"]:
        assert set(d) == {"ocr", "model", "line"}
    assert any("disagree" in n or "agrees" in n for n in report["read_notes"])

    # One call for the file, one picture per page, with the tested prompt.
    import pypdf

    pages = len(pypdf.PdfReader(str(FILES / "c01-pdf-scan.pdf")).pages)
    assert [len(call) for call in service.pictures] == [pages]
    assert service.prompts == [TRANSCRIBE_PROMPT]
    # A letter-size page at 200 dpi, the setting the paid test was run with.
    width, height = _picture(service.pictures[0][0]).size
    assert width == 1700 and 2150 <= height <= 2250


@needs_ocr
def test_a_photo_is_sent_once_and_no_larger_than_the_cap():
    service = VisionService("c03")
    result = _parse(service, FILES / "c03-jpg-photo.jpg")
    assert result.fidelity["read_method"] == "image-model"
    assert result.fidelity["readers"] == ["model", "ocr"]
    assert [len(call) for call in service.pictures] == [1]
    assert max(_picture(service.pictures[0][0]).size) <= MAX_PHOTO_SIDE


@needs_ocr
def test_when_the_hosted_model_fails_ocr_reads_alone_and_the_parse_says_so():
    """A blocked or broken hosted model must not fail the upload, and must
    not be silent either: the fallback is written into the result."""
    service = VisionService("c01", fail=True)
    result = _parse(service, FILES / "c01-pdf-scan.pdf")
    report = result.fidelity
    assert len(service.pictures) == 1
    assert report["read_method"] == "pdf-ocr"
    assert report["readers"] == ["ocr"]
    assert report["reader_disagreements"] == []
    assert any("could not read the page images" in n and "OCR alone" in n for n in report["read_notes"])


@needs_ocr
def test_a_reading_that_skipped_most_of_the_page_is_not_used():
    service = VisionService("c01", transcript="Maya Chen\nSenior Software Engineer")
    result = _parse(service, FILES / "c01-pdf-scan.pdf")
    assert result.fidelity["readers"] == ["ocr"]
    assert any("much shorter" in n for n in result.fidelity["read_notes"])


@needs_ocr
def test_without_a_hosted_image_reader_nothing_changes():
    """A local-only install: the service has no image chain, OCR reads alone."""
    from backend.tests.test_parser_rebuild import FakeModel

    result = _parse(FakeModel(perfect_answer(BY_ID["c01"])), FILES / "c01-pdf-scan.pdf")
    assert result.fidelity["read_method"] == "pdf-ocr"
    assert result.fidelity["readers"] == ["ocr"]
    assert result.fidelity["reading_model"] is None


# ----------------------------------------------------- one reader only --

def test_without_ocr_the_model_reads_alone_and_the_parse_says_one_reader(monkeypatch):
    monkeypatch.setattr(tx, "ocr_available", lambda: False)
    for persona, name, method in (("c01", "c01-pdf-scan.pdf", "pdf-model"), ("c03", "c03-jpg-photo.jpg", "image-model")):
        result = _parse(VisionService(persona), FILES / name)
        report = result.fidelity
        assert report["read_method"] == method
        assert report["readers"] == ["model"]
        assert report["reader_disagreements"] == [] and report["reader_disagreement_count"] == 0
        assert any("no second reader" in n for n in report["read_notes"])
        assert scorer.score_document(result.to_dict(), BY_ID[persona])["perfect"]


def test_with_neither_reader_the_uploader_gets_a_plain_message(monkeypatch):
    monkeypatch.setattr(tx, "ocr_available", lambda: False)
    with pytest.raises(UnreadableFileError) as err:
        _parse(VisionService("c01", fail=True), FILES / "c01-pdf-scan.pdf")
    assert "scan or a photo" in str(err.value)
    assert "c01-pdf-scan" not in str(err.value)


def test_without_ocr_and_without_a_hosted_reader_a_scan_is_refused_as_before(monkeypatch):
    from backend.tests.test_parser_rebuild import FakeModel

    monkeypatch.setattr(tx, "ocr_available", lambda: False)
    with pytest.raises(UnreadableFileError) as err:
        _parse(FakeModel(perfect_answer(BY_ID["c01"])), FILES / "c01-pdf-scan.pdf")
    assert "OCR" in str(err.value)


def test_an_empty_transcription_counts_as_a_failure(monkeypatch):
    monkeypatch.setattr(tx, "ocr_available", lambda: False)
    with pytest.raises(UnreadableFileError):
        _parse(VisionService("c01", transcript="```\n```"), FILES / "c01-pdf-scan.pdf")


# -------------------------------------------- what is sent and what is not --

@pytest.mark.parametrize("persona, name", [
    ("c01", "c01-pdf-single.pdf"), ("c10", "c10-pdf-two-column.pdf"), ("c07", "c07-docx.docx"), ("c12", "c12-txt.txt"),
])
def test_a_file_with_selectable_text_is_never_sent_as_a_picture(persona, name):
    service = VisionService(persona)
    result = _parse(service, FILES / name)
    assert service.pictures == []
    assert result.fidelity["readers"] == []
    assert result.fidelity["reading_model"] is None
    assert "model" not in result.fidelity["read_method"]


def _mixed_pdf(tmp_path, order):
    """A PDF whose pages are taken from a text PDF ("t") and a scan ("s")."""
    import pypdf

    text_page = pypdf.PdfReader(str(FILES / "c08-pdf-single.pdf")).pages[0]
    scan_page = pypdf.PdfReader(str(FILES / "c01-pdf-scan.pdf")).pages[0]
    writer = pypdf.PdfWriter()
    for kind in order:
        writer.add_page(text_page if kind == "t" else scan_page)
    path = tmp_path / "mixed.pdf"
    with open(path, "wb") as handle:
        writer.write(handle)
    return path


def test_only_the_scanned_pages_of_a_mixed_pdf_are_sent_and_the_order_is_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(tx, "ocr_available", lambda: False)
    service = VisionService("c08", transcript="SCANNED PAGE\nWelding certificate 2019 issued in Reno")
    parser = ResumeParser(llm_service=service)
    path = _mixed_pdf(tmp_path, "tsts")
    result = _run(parser.parse_resume(str(path)))

    # Two separate scanned pages: two calls of one picture each. The two
    # pages with selectable text were not rendered.
    assert [len(call) for call in service.pictures] == [1, 1]
    assert result.fidelity["read_method"] == "pdf-mixed-model"
    text = result.raw_text
    first = text.index("SCANNED PAGE")
    second = text.index("SCANNED PAGE", first + 1)
    name = BY_ID["c08"]["name"]
    assert text.index(name) < first < text.index(name, first) < second


def test_consecutive_scanned_pages_go_in_one_call(tmp_path, monkeypatch):
    monkeypatch.setattr(tx, "ocr_available", lambda: False)
    service = VisionService("c08", transcript="SCANNED PAGES\nWelding certificate 2019 issued in Reno")
    result = _run(ResumeParser(llm_service=service).parse_resume(str(_mixed_pdf(tmp_path, "tss"))))
    assert [len(call) for call in service.pictures] == [2]
    assert result.raw_text.count("SCANNED PAGES") == 1


# ------------------------------------------------------------ providers --

def _settings(**overrides):
    base = dict(
        ollama_chat_enabled=True,
        openrouter_api_key="",
        openrouter_enabled=True,
        anthropic_api_key="",
        llm_provider_order="ollama,openrouter,anthropic",
        llm_provider_order_resume_parsing="openrouter:google/gemini-3.1-flash-lite,anthropic,ollama",
        image_reading_enabled=True,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _image_providers(**overrides):
    return [f"{p.name}:{p.model}" for p in build_image_chain(_settings(**overrides)).providers]


def test_pictures_go_only_to_the_hosted_parsing_provider():
    hosted = _image_providers(openrouter_api_key="sk-or-test", anthropic_api_key="sk-ant-test")
    # Not Ollama, and not a provider whose image support is not built.
    assert hosted == ["openrouter:google/gemini-3.1-flash-lite"]


def test_no_key_no_pictures():
    assert _image_providers() == []
    assert _image_providers(openrouter_api_key="sk-or-test", openrouter_enabled=False) == []


def test_a_local_only_install_sends_no_pictures_even_with_keys():
    """The two settings that make an install private are enough: the image
    chain is drawn from the parsing order, so there is no third one to set."""
    assert _image_providers(
        openrouter_api_key="sk-or-test", anthropic_api_key="sk-ant-test",
        llm_provider_order="ollama", llm_provider_order_resume_parsing="ollama",
    ) == []


def test_ollama_is_left_out_wherever_it_sits_in_the_order():
    assert _image_providers(
        openrouter_api_key="sk-or-test", llm_provider_order_resume_parsing="ollama,openrouter:some/model",
    ) == ["openrouter:some/model"]


def test_the_switch_turns_image_reading_off():
    assert _image_providers(openrouter_api_key="sk-or-test", image_reading_enabled=False) == []


def test_the_local_provider_refuses_pictures_before_any_request(monkeypatch):
    async def no_request(self, *args, **kwargs):
        raise AssertionError("a picture was about to be sent to the local model")

    monkeypatch.setattr(httpx.AsyncClient, "post", no_request)
    provider = OllamaProvider(base_url="http://localhost:1")
    with pytest.raises(ProviderError) as err:
        _run(provider.generate("read this", images=["data:image/jpeg;base64,AAAA"]))
    assert "never sent to the local model" in str(err.value)


def test_the_claude_provider_refuses_pictures():
    from backend.services.llm.anthropic_provider import AnthropicProvider

    provider = AnthropicProvider(api_key="sk-ant-test", model="claude-haiku-4-5")
    assert provider.accepts_images is False
    with pytest.raises(ProviderError):
        _run(provider.generate("read this", images=["data:image/jpeg;base64,AAAA"]))


def _hosted_call(monkeypatch, **kwargs):
    sent = {}

    async def fake_post(self, url, **request):
        sent.update(request["json"])
        body = {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}], "usage": {"cost": 0.001}}
        return httpx.Response(200, content=json.dumps(body).encode(), headers={"Content-Type": "application/json"})

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    provider = OpenAICompatProvider(name="openrouter", base_url="https://example.invalid/api/v1", api_key="k", model="m")
    _run(provider.generate("read this", max_tokens=4000, **kwargs))
    return sent


def test_the_hosted_provider_attaches_pictures_in_the_openai_format(monkeypatch):
    urls = ["data:image/jpeg;base64,AAAA", "data:image/jpeg;base64,BBBB"]
    sent = _hosted_call(monkeypatch, images=urls, temperature=0)
    assert sent["messages"] == [{"role": "user", "content": [
        {"type": "text", "text": "read this"},
        {"type": "image_url", "image_url": {"url": urls[0]}},
        {"type": "image_url", "image_url": {"url": urls[1]}},
    ]}]
    assert sent["temperature"] == 0.0
    assert sent["max_tokens"] == 4000


def test_a_text_call_to_the_hosted_provider_is_unchanged(monkeypatch):
    sent = _hosted_call(monkeypatch)
    assert sent["messages"] == [{"role": "user", "content": "read this"}]
    assert "temperature" not in sent


def test_the_service_reads_pictures_through_the_image_chain_only():
    from backend.services.llm_service import LLMService

    private = LLMService(_settings(
        openrouter_api_key="sk-or-test", llm_provider_order="ollama", llm_provider_order_resume_parsing="ollama",
    ))
    assert private.image_chain().providers == []
    with pytest.raises(AllProvidersFailedError):
        _run(private.transcribe_images("read this", ["data:image/jpeg;base64,AAAA"], max_tokens=4000))


# ------------------------------------------------------ the published policy --

def test_the_policy_says_pictures_are_sent_when_they_are():
    from backend.routers.transparency import hosted_resume_providers, image_reading_policy

    settings = _settings(openrouter_api_key="sk-or-test")
    policy = image_reading_policy(settings)
    assert policy.sends_images is True
    assert policy.providers == ["openrouter:google/gemini-3.1-flash-lite"]
    # Nobody receives a picture who does not already receive the resume text.
    assert {p.split(":")[0] for p in policy.providers} <= set(hosted_resume_providers(settings))
    assert "contact details included" in policy.what_is_sent
    assert any("local model" in line for line in policy.never_sent)
    assert policy.ocr_installed == tx.ocr_available()


def test_the_policy_says_nothing_is_sent_on_a_local_only_install():
    from backend.routers.transparency import image_reading_policy

    policy = image_reading_policy(_settings(
        openrouter_api_key="sk-or-test", llm_provider_order="ollama", llm_provider_order_resume_parsing="ollama",
    ))
    assert policy.sends_images is False
    assert policy.providers == []
    assert "only reader" in policy.second_reader or "cannot be read" in policy.second_reader


def test_the_policy_names_the_second_reader_only_when_there_is_one(monkeypatch):
    from backend.routers.transparency import image_reading_policy

    settings = _settings(openrouter_api_key="sk-or-test")
    monkeypatch.setattr(tx, "ocr_available", lambda: True)
    assert "every word they disagree on is recorded" in image_reading_policy(settings).second_reader
    monkeypatch.setattr(tx, "ocr_available", lambda: False)
    assert "no second reader" in image_reading_policy(settings).second_reader


def test_policy_text_has_no_em_dashes():
    from backend.routers.transparency import image_reading_policy

    for settings in (_settings(openrouter_api_key="sk-or-test"), _settings()):
        assert "—" not in image_reading_policy(settings).model_dump_json()


# ------------------------------------------------------- prompt and eval --

def test_prompt_keeps_a_wrapped_school_name_together():
    """c10-pdf-two-column: "University of Massachusetts" / "Amherst" in a
    narrow sidebar came back as a school and a location."""
    prompt = create_extraction_prompt("Maya Chen\nEngineer")
    assert "wrap onto a second line" in prompt
    assert 'join the two with a space in "institution"' in prompt
    # The example must not be the answer to a file in the test corpus.
    assert "Massachusetts" not in prompt and "Amherst" not in prompt


def _eval_file(variant, calls, **extra):
    return {"variant": variant, "error": None, "perfect": True, "ai_calls": calls, **extra}


def test_eval_cost_is_what_the_provider_billed_and_counts_picture_calls():
    parse = {"kind": "parse", "provider": "openrouter", "model": "m",
             "usage": {"prompt_tokens": 3000, "completion_tokens": 900, "cost": 0.002}}
    image = {"kind": "image", "provider": "openrouter", "model": "m",
             "usage": {"prompt_tokens": 1500, "completion_tokens": 700, "cost": 0.0008}}
    cost = run_corpus_eval._cost({"files": [_eval_file("pdf_scan", [image, parse]), _eval_file("docx", [parse])]})
    assert cost["calls"] == 3 and cost["image_calls"] == 1
    assert cost["usd_reported"] == pytest.approx(0.0048)
    assert cost["image_usd"] == pytest.approx(0.0008)

    # A hosted call with no billed amount: the total cannot be taken on trust.
    unbilled = {"kind": "parse", "provider": "openrouter", "model": "m", "usage": {"prompt_tokens": 10}}
    assert run_corpus_eval._cost({"files": [_eval_file("docx", [unbilled, parse])]})["usd_reported"] is None


def test_eval_counts_who_read_the_picture_files():
    files = [
        _eval_file("pdf_scan", [], readers=["model", "ocr"], reader_disagreements=2),
        _eval_file("jpg_photo", [], readers=["model"]),
        _eval_file("png_screenshot", [], readers=["ocr"]),
        _eval_file("pdf_scan", []),  # recorded before image reading: OCR alone
        _eval_file("docx", [], readers=[]),
    ]
    assert run_corpus_eval._picture_readers(files) == {
        "files": 4, "both": 1, "model_only": 1, "ocr_only": 2, "disagreements": 2, "perfect": 4,
    }
