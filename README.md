# Long-form pilot

Turns public records into a rough-cut documentary. One folder per case. Nothing renders until a
person signs off on the exact script.

## Setup

```bash
pip install -r requirements.txt
```

Needs `ffmpeg`. Drafting needs Claude credentials:

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

## Run a case

| Step | Command | Who |
|---|---|---|
| 1. Open the case | `python src/pilot.py new my-case` | Person picks it |
| 2. Write one records request per agency | `python src/pilot.py foia my-case` | Person confirms the statute, signs, sends |
| 3. Log facts and clips | edit `cases/my-case/case.json` | Person verifies each one |
| 4. Draft the script | `python src/pilot.py draft my-case` | Automated |
| 5. Run the gate | `python src/pilot.py check my-case` | Automated |
| 6. Sign off | `python src/pilot.py approve my-case --by "Name"` | Person |
| 7. Add voice | `voice/<segment id>.wav`, `.mp3` or `.m4a` | Person or a voice tool |
| 8. Rough cut and captions | `python src/pilot.py cut my-case` | Automated |
| 9. Upload sheet | `python src/pilot.py package my-case` | Automated |

`cut --silent` gives a timing cut before the voice exists. Upload is manual.

## case.json entries

```json
{
  "people":  [{"id": "P1", "name": "Full Name", "minor": false, "status": "charged"}],
  "sources": [{"id": "S1", "title": "Complaint", "kind": "court_record", "url": ""}],
  "facts":   [{"id": "F1", "text": "One claim.", "source": "S1", "locator": "p. 3",
               "people": ["P1"], "outcome": false, "verified_by": "Name"}],
  "clips":   [{"id": "C1", "file": "bodycam.mp4", "in": 12.0, "out": 47.5,
               "rights": "public_record", "description": "The stop begins",
               "redaction_checked_by": "Name"}]
}
```

- `status`: charged, convicted, deferred (plea entered, no final conviction), acquitted, dismissed, not_charged, not_applicable
- `kind`: court_record, agency_record, footage, news. News alone cannot support a claim.
- `rights`: public_record, licensed, own. Anything else blocks the cut.
- `outcome`: true on the fact that states how a person's case ended or where it stands.

## What the gate catches

It blocks uncited segments, numbers missing from the cited facts, unverified facts, uncleared or
unreviewed clips, named minors, and named people with no case outcome. It warns on guilt language.

It cannot tell whether a sentence twists a fact it cites, whether a name was really checked, or
whether a video is defamatory. Read the script against the records before signing.

## Tests

```bash
python -m pytest
```

Git ignores everything in `cases/`. Case files hold unverified claims about real people. Back them up
somewhere private.
