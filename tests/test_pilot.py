import copy
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import pilot

# Everyone and everything here is invented.
CASE = {
    **pilot.TEMPLATE,
    "agencies": [{"name": "Example City Police", "records_contact": "records@example.com",
                  "extra_requests": ["Parking policy."]},
                 {"name": "Example County Sheriff", "records_contact": "", "extra_requests": []}],
    "records_law": "the Example Records Act",
    "incident": {"date": "2024-01-02", "location": "Example City", "summary": "A traffic stop",
                 "case_number": ""},
    "people": [{"id": "P1", "name": "Pat Testperson", "minor": False, "status": "dismissed"}],
    "sources": [{"id": "S1", "title": "Order of dismissal", "kind": "court_record", "url": ""}],
    "facts": [
        {"id": "F1", "text": "The stop lasted 42 minutes.", "source": "S1", "locator": "p. 2",
         "people": ["P1"], "outcome": False, "verified_by": "Reviewer"},
        {"id": "F2", "text": "The charge against Pat Testperson was dismissed.", "source": "S1",
         "locator": "p. 4", "people": ["P1"], "outcome": True, "verified_by": "Reviewer"}],
    "clips": [{"id": "C1", "file": "a.mp4", "in": 0, "out": 2, "rights": "public_record",
               "description": "test bars", "redaction_checked_by": "Reviewer"}],
}
SCRIPT = {
    "title": "A 42 minute stop", "description": "What the record shows.",
    "segments": [
        {"id": "s1", "mode": "narration", "narration": "The stop lasted 42 minutes.",
         "facts": ["F1"], "clip": "C1", "card": ""},
        {"id": "s2", "mode": "sound", "narration": "", "facts": [], "clip": "C1", "card": ""},
        {"id": "s3", "mode": "narration", "narration": "The charge against Testperson was dismissed.",
         "facts": ["F2"], "clip": "", "card": "Testperson's charge: dismissed"}],
}


@pytest.fixture
def folder(tmp_path):
    for sub in ("footage", "voice"):
        (tmp_path / sub).mkdir()
    (tmp_path / "footage" / "a.mp4").touch()
    pilot.save(tmp_path / "case.json", CASE)
    pilot.save(tmp_path / "script.json", SCRIPT)
    return tmp_path


def errors(folder, change):
    case, script = copy.deepcopy(CASE), copy.deepcopy(SCRIPT)
    change(case, script)
    return "\n".join(pilot.check(case, script, folder)[0])


def test_clean_case_passes(folder):
    assert errors(folder, lambda c, s: None) == ""


@pytest.mark.parametrize("change, expected", [
    (lambda c, s: s["segments"][0].update(narration="It lasted 43 minutes."), "numbers not in cited facts: 43"),
    (lambda c, s: s.update(title="A 99 minute stop"), "title/description: numbers"),
    (lambda c, s: s["segments"][0].update(facts=[]), "cites no fact"),
    (lambda c, s: s["segments"][0].update(facts=["F9"]), "unknown fact F9"),
    (lambda c, s: c["facts"][0].update(verified_by=""), "F1: not verified"),
    (lambda c, s: c["facts"][0].update(locator=""), "F1: no page"),
    (lambda c, s: c["sources"][0].update(kind="news"), "needs a primary record"),
    (lambda c, s: c["clips"][0].update(rights="unknown"), "rights not cleared"),
    (lambda c, s: c["clips"][0].update(redaction_checked_by=""), "no one checked"),
    (lambda c, s: c["clips"][0].update(file="gone.mp4"), "is missing"),
    (lambda c, s: c["people"][0].update(minor=True), "names a minor"),
    (lambda c, s: c["facts"][1].update(outcome=False), "never cites their case outcome"),
    (lambda c, s: s["segments"][1].update(clip=""), "needs a clip"),
])
def test_gate_blocks(folder, change, expected):
    assert expected in errors(folder, change)


def test_guilt_language_warns(folder):
    script = copy.deepcopy(SCRIPT)
    script["title"] = "The guilty driver"
    assert any("guilty" in w for w in pilot.check(CASE, script, folder)[1])


def test_edit_voids_approval(folder):
    with pytest.raises(SystemExit, match="No sign-off"):
        pilot.require_approval(folder)
    pilot.cmd_approve(folder, SimpleNamespace(by="Reviewer"))
    pilot.require_approval(folder)
    script = copy.deepcopy(SCRIPT)
    script["description"] = "Changed."
    pilot.save(folder / "script.json", script)
    with pytest.raises(SystemExit, match="No sign-off"):
        pilot.require_approval(folder)


def test_foia_letter(folder):
    pilot.cmd_foia(folder, None)
    city = (folder / "foia-example-city-police.txt").read_text()
    assert "Under the Example Records Act" in city and "6. Parking policy." in city
    assert "6." not in (folder / "foia-example-county-sheriff.txt").read_text()


def test_draft_sends_only_verified_facts(folder, monkeypatch):
    anthropic = pytest.importorskip("anthropic")
    case = copy.deepcopy(CASE)
    case["facts"][0]["verified_by"] = ""
    pilot.save(folder / "case.json", case)
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": pilot.MODEL,
            "content": [{"type": "text", "text": json.dumps(SCRIPT)}], "stop_reason": "end_turn",
            "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}})

    import httpx2
    client = anthropic.Anthropic(
        api_key="test", http_client=httpx2.Client(transport=httpx2.MockTransport(handler)))
    monkeypatch.setattr(anthropic, "Anthropic", lambda: client)
    pilot.cmd_draft(folder, SimpleNamespace(force=True))
    sent = json.loads(seen["messages"][0]["content"])
    assert [f["id"] for f in sent["facts"]] == ["F2"]
    assert seen["fallbacks"] == "default" and seen["output_config"]["format"]["type"] == "json_schema"
    assert pilot.load(folder / "script.json") == SCRIPT


def test_cut_and_package(folder):
    def ffmpeg(*args):
        subprocess.run(["ffmpeg", "-y", "-v", "error", *map(str, args)], check=True)
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=640x480:d=2", "-f", "lavfi", "-i", "sine=d=2",
           "-shortest", folder / "footage" / "a.mp4")
    pilot.cmd_approve(folder, SimpleNamespace(by="Reviewer"))
    with pytest.raises(SystemExit, match="No voice file"):
        pilot.cmd_cut(folder, SimpleNamespace(silent=False))
    pilot.cmd_cut(folder, SimpleNamespace(silent=True))
    with pytest.raises(SystemExit, match="silent timing cut"):
        pilot.cmd_package(folder, None)
    for sid in ("s1", "s3"):
        ffmpeg("-f", "lavfi", "-i", "sine=f=300:d=3", folder / "voice" / f"{sid}.wav")
    pilot.cmd_cut(folder, SimpleNamespace(silent=False))
    cut = folder / "build" / "rough-cut.mp4"
    assert float(pilot.probe(cut, "format=duration")) == pytest.approx(3.4 + 2 + 3.4, abs=0.3)
    assert pilot.probe(cut, "stream=width,height", "v") == "1920,1080"
    assert "00:00:00,000 -->" in (folder / "build" / "captions.srt").read_text()
    pilot.cmd_package(folder, None)
    assert "Order of dismissal" in (folder / "build" / "upload.md").read_text()
