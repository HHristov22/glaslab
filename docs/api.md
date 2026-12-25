# GlasLab API

[Request examples](../README.md#curl) · [Voice samples](../README.md#voices) · [Speech parameters](#speech-parameters) · [Errors](#errors)

The public API requires no account or API key. Send request bodies as UTF-8 JSON with `Content-Type: application/json`. All users share a limit of 20 synthesis requests per minute per instance.

Set the base URL before running the shell examples.

```bash
export GLASLAB_URL=https://glaslab-840583036406.europe-west1.run.app
```

## Endpoints

| Method and path | Successful response |
|---|---|
| `GET /health` | 200 · Service status, voice count, and model count |
| `GET /v1/voices` | 200 · Available voices and sample paths |
| `GET /v1/voices/{voice}/sample` | 200 · MP3 of the same sample sentence for each voice |
| `POST /v1/speech` | 200 · Complete audio file or raw PCM |
| `POST /v1/speech/stream` | 200 · Audio streamed one phrase at a time |
| `POST /v1/audio/speech` | 200 · Speech generated with `input` and `response_format` |
| `POST /v1/batch` | 202 · Job ID and status path |
| `GET /v1/jobs/{token}` | 200 · Progress and paths to completed recordings |
| `GET /v1/jobs/{token}/audio/{index}` | 200 · Recording at the specified zero-based index |
| `DELETE /v1/jobs/{token}` | 204 · Finished job deleted |
| `GET /openapi.json` | 200 · Machine-readable OpenAPI schema |

## Choosing a voice

`GET /v1/voices` returns an array of voice records. Use the lowercase `id` as the value of `voice` in a synthesis request. The `sample` path is relative to the base URL.

```json
{
  "id": "siyana",
  "name": "Сияна",
  "gender": "female",
  "language": "bg",
  "sample": "/v1/voices/siyana/sample"
}
```

## Speech parameters

These fields apply to `/v1/speech`, `/v1/speech/stream`, and each item in `/v1/batch`.

| Field | Default | Accepted values |
|---|---|---|
| `voice` | Required | A lowercase [API name](../README.md#voices) |
| `text` | Required | 1–4,000 characters after trimming leading and trailing whitespace |
| `format` | `mp3` | `mp3`, `wav`, `opus`, or `pcm`. Streaming supports only `mp3` and `pcm`. |
| `speed` | 1 | 0.5–2. Higher values produce faster speech. |
| `pitch` | 0 | −6 to +6 semitones |
| `volume_db` | 0 | −20 to +6 dB. Increasing the volume may cause distortion. |
| `sentence_pause_ms` | 0 | 0–2,000 ms of extra silence between sentences |
| `paragraph_pause_ms` | 0 | 0–4,000 ms of extra silence between paragraphs separated by a blank line |
| `pronunciations` | `{}` | Up to 64 case-sensitive replacements for whole words or phrases |

### Pronunciation and pauses

This example spells out “API” in Bulgarian, lowers the pitch by one semitone, and adds a 250 ms pause between sentences.

```bash
curl -fsS "$GLASLAB_URL/v1/speech" -H 'Content-Type: application/json' \
  -d '{"voice":"yavor","text":"Как работи API? Нека проверим.","pronunciations":{"API":"ей пи ай"},"pitch":-1,"sentence_pause_ms":250,"format":"wav"}' \
  -o demo.wav
```

Use Cyrillic spellings to guide pronunciation of foreign names. Each replacement applies only to the current request. Keys can contain up to 80 characters and values up to 100. The text must still fit within 4,000 characters after substitution.

Include at least one letter or digit. Square brackets are reserved. Each request item allows up to 100 consecutive non-whitespace characters and 120 phrases. A complete recording can be up to 10 minutes long. Split longer passages into separate requests. Unsupported characters may cause a `422` response.

## Audio formats and streaming

| Format | Content type | Encoding |
|---|---|---|
| `mp3` | `audio/mpeg` | MP3 |
| `wav` | `audio/wav` | 24 kHz, 16-bit mono |
| `opus` | `audio/ogg` | Opus in an Ogg container |
| `pcm` | `application/octet-stream` | Headerless 24 kHz mono, signed 16-bit little-endian |

The stream starts when the first phrase is ready. If the connection drops after streaming begins, retry the request.

Use `ffplay` to play a PCM stream directly.

```bash
curl -fsSN "$GLASLAB_URL/v1/speech/stream" -H 'Content-Type: application/json' \
  -d '{"voice":"siyana","text":"Здравейте! Започваме след малко.","format":"pcm"}' \
  | ffplay -nodisp -autoexit -f s16le -ar 24000 -ch_layout mono -i -
```

To save an MP3 stream, set `"format":"mp3"` and replace the pipe and `ffplay` command with `-o stream.mp3`.

## Python integration

The `/v1/audio/speech` endpoint accepts only `model`, `input`, `voice`, `response_format`, and `speed`. Set `model` to `glaslab`, `input` to the text, and `voice` to a voice ID. These three fields are required. The optional `response_format` and `speed` fields use the same defaults and limits as `format` and `speed` in [speech parameters](#speech-parameters).

This example uses the Python standard library.

```python
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen

base = os.getenv("GLASLAB_URL", "https://glaslab-840583036406.europe-west1.run.app")
headers = {"Content-Type": "application/json"}

payload = {"model": "glaslab", "voice": "siyana", "input": "Добър ден!", "response_format": "mp3"}
request = Request(base + "/v1/audio/speech", json.dumps(payload).encode(), headers)
with urlopen(request, timeout=120) as response:
    Path("speech.mp3").write_bytes(response.read())
```

## Batch requests

Send 1–8 items per job. Each item uses the [speech parameters](#speech-parameters).

```bash
curl -fsS "$GLASLAB_URL/v1/batch" -H 'Content-Type: application/json' \
  -d '{"items":[{"voice":"yavor","text":"Първи урок."},{"voice":"ivo","text":"Втори урок.","format":"wav"}]}'
```

On Cloud Run, the request waits for processing to finish. The local server processes jobs in the background.

The response contains `id` and `status_url`. Use the returned `id` in place of `{token}` in the job endpoints. **Keep the job URL private.** Anyone with it can download or delete the results.

```bash
JOB_ID='replace-with-returned-id'
curl -fsS "$GLASLAB_URL/v1/jobs/$JOB_ID"
```

Once the status is `done`, download both recordings. The final command deletes the job only if both downloads succeed.

```bash
curl -fsS "$GLASLAB_URL/v1/jobs/$JOB_ID/audio/0" -o first.mp3 &&
curl -fsS "$GLASLAB_URL/v1/jobs/$JOB_ID/audio/1" -o second.wav &&
curl -fsS -X DELETE "$GLASLAB_URL/v1/jobs/$JOB_ID"
```

Check `status`, `completed`, and `total` to track progress. The status can be `queued`, `running`, `done`, or `failed`. When the job is `done`, `results` lists the relative audio paths in request order. If any item fails, the whole job fails.

Each job can hold up to 32 MiB of audio. The service keeps up to eight jobs at a time. Download results within 15 minutes of completion. Jobs live in memory and disappear when the instance restarts. Single synthesis requests do not save audio to disk on the server.

## Errors

Check the HTTP status before saving the response as audio. Errors that occur before audio transmission begins return JSON with a `detail` field.

| Status | Meaning |
|---|---|
| 401 | Missing or invalid API key when local authentication is enabled |
| 404 | Unknown sample voice, job, or recording index. The job may have expired. |
| 409 | Results are unavailable, or the job is still running or queued and cannot be deleted. |
| 411 | The hosted API requires a valid `Content-Length` header and rejects chunked POST requests. |
| 413 | The POST body exceeds 512 KiB. |
| 422 | Invalid text, voice ID, parameter, or format |
| 429 | Request or job limit reached. Wait as directed by `Retry-After` or delete completed jobs. |
| 500 | Speech synthesis or audio encoding failed. |
