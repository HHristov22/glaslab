# GlasLab

GlasLab turns Bulgarian text into speech with three male and three female voices. Listen to the same sentence in each voice below, then choose one for your narration, announcements, or app.

Send Bulgarian text and a voice name to the public API to get audio in MP3, WAV, Opus, or PCM. You can adjust the speaking speed, pitch, and pauses, stream audio as it’s generated, or submit several texts in one request.

**No account or API key is required.**

**[API documentation](docs/api.md)** · [Voice list](https://glaslab-840583036406.europe-west1.run.app/v1/voices) · [Service status](https://glaslab-840583036406.europe-west1.run.app/health)

## Voices

> Ще бъдеш уникален феномен – на всеки фронт те очаква УАУ подем!

Use the lowercase API name as the `voice` value in your request.

| Name | Sample | API name |
|---|---|---|
| [Явор](src/glaslab/samples/yavor.mp3) | <audio controls preload="metadata" src="src/glaslab/samples/yavor.mp3" aria-label="Явор"></audio> | `yavor` |
| [Ники](src/glaslab/samples/niki.mp3) | <audio controls preload="metadata" src="src/glaslab/samples/niki.mp3" aria-label="Ники"></audio> | `niki` |
| [Иво](src/glaslab/samples/ivo.mp3) | <audio controls preload="metadata" src="src/glaslab/samples/ivo.mp3" aria-label="Иво"></audio> | `ivo` |
| [Лора](src/glaslab/samples/lora.mp3) | <audio controls preload="metadata" src="src/glaslab/samples/lora.mp3" aria-label="Лора"></audio> | `lora` |
| [Вера](src/glaslab/samples/vera.mp3) | <audio controls preload="metadata" src="src/glaslab/samples/vera.mp3" aria-label="Вера"></audio> | `vera` |
| [Сияна](src/glaslab/samples/siyana.mp3) | <audio controls preload="metadata" src="src/glaslab/samples/siyana.mp3" aria-label="Сияна"></audio> | `siyana` |

## curl

[Request parameters, defaults, and limits](docs/api.md#speech-parameters)

```bash
curl -fsS https://glaslab-840583036406.europe-west1.run.app/v1/speech \
  -H 'Content-Type: application/json' \
  -d '{"voice":"lora","text":"Ще бъдеш уникален феномен – на всеки фронт те очаква УАУ подем!","format":"mp3"}' \
  -o speech.mp3
```

## Python

```python
import json
from pathlib import Path
from urllib.request import Request, urlopen

payload = {
    "voice": "yavor",
    "text": "Ще бъдеш уникален феномен – на всеки фронт те очаква УАУ подем!",
    "format": "wav",
}
request = Request(
    "https://glaslab-840583036406.europe-west1.run.app/v1/speech",
    data=json.dumps(payload).encode(),
    headers={"Content-Type": "application/json"},
)
with urlopen(request, timeout=300) as response:
    Path("speech.wav").write_bytes(response.read())
```

## JavaScript (Node.js)

```javascript
import { writeFile } from "node:fs/promises";

const response = await fetch("https://glaslab-840583036406.europe-west1.run.app/v1/speech", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    voice: "yavor",
    text: "Ще бъдеш уникален феномен – на всеки фронт те очаква УАУ подем!",
    format: "wav"
  })
});

if (!response.ok) {
  throw new Error(`GlasLab ${response.status} — ${await response.text()}`);
}

await writeFile("speech.wav", new Uint8Array(await response.arrayBuffer()));
```

## Options and limits

- **Text** — Send up to 4,000 characters in `text`. Split longer passages into separate requests at paragraph breaks.
- **Format** — Set `format` to `mp3` (default), `wav`, `opus`, or `pcm`. Match the file extension to the format.
- **Speed** — Set `speed` between 0.5 and 2. The default of 1 keeps the voice’s natural pace.
- **Invalid request** — If you receive `422`, check the text, voice name, and options.
- **Rate limit** — Each instance allows 20 synthesis requests per minute across all users. For `429`, follow the [retry guidance](docs/api.md#errors).

[Streaming](docs/api.md#audio-formats-and-streaming) · [Batch requests](docs/api.md#batch-requests)
