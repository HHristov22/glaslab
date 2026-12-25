# GlasLab

GlasLab turns Bulgarian text into speech with three male and three female voices. Listen to the same sentence in each voice below, then choose one for your narration, announcements, or app.

Send Bulgarian text and a voice name to the public API to get audio in MP3, WAV, Opus, or PCM. You can adjust the speaking speed, pitch, and pauses, stream audio as it’s generated, or submit several texts in one request.

**No account or API key is required.**

**[API documentation](docs/api.md)** · [Voice list](https://glaslab-840583036406.europe-west1.run.app/v1/voices) · [Service status](https://glaslab-840583036406.europe-west1.run.app/health)

## Voices

> Ще бъдеш уникален феномен – на всеки фронт те очаква УАУ подем!

Unmute the player to hear each sample. Use the lowercase API name as the `voice` value in your request.

| Name | Sample | API name |
|---|---|---|
| Явор | https://github.com/user-attachments/assets/b8600a5b-69d8-4d42-83a4-b0bc96f8c05d | `yavor` |
| Ники | https://github.com/user-attachments/assets/a72906e5-2bf2-44c5-adba-2252d4a007a0 | `niki` |
| Иво | https://github.com/user-attachments/assets/2c74dadf-ff8f-45d7-a8f7-dddec9d58b4d | `ivo` |
| Лора | https://github.com/user-attachments/assets/b73ae8d3-7430-4b62-a3b9-ec22c31b1147 | `lora` |
| Вера | https://github.com/user-attachments/assets/811cfdcc-3a1d-4212-8625-e0c028d33833 | `vera` |
| Сияна | https://github.com/user-attachments/assets/1a0b13ba-da89-4730-b923-1de71bcfeeff | `siyana` |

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
