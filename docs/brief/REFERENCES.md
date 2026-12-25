# Референции за GlasLab

## Първи избор за обучение

- [Piper от OHF-Voice](https://github.com/OHF-Voice/piper1-gpl) и [официални инструкции за обучение](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/TRAINING.md). Избери и фиксирай версия, съвместима с Dimitar. Картата му изисква Piper 1.5 или по-нова версия. Провери съвпадението на фонемния речник, честотата и конфигурацията, преди да започнеш обучение.
- [Dimitar medium — тренировъчни файлове на фиксирана ревизия](https://huggingface.co/datasets/rhasspy/piper-checkpoints/tree/26e71a442ade46b3d7d947aa35b11b531db9b3a4/bg/bg_BG/dimitar/medium). Запази MODEL_CARD и config.json. Файлът за дообучаване е epoch=1999-step=132000.ckpt, 849329588 байта. Очакван SHA-256 по Git LFS при проверката на 25.12.2026 е `034dbb71521c8bd2943133ff8b8f70d32cd659ddfa332871088a3551e06bfb6a`. При несъответствие прекрати зареждането.
- [Dimitar — готови ONNX файлове за синтез](https://huggingface.co/rhasspy/piper-voices/tree/main/bg/bg_BG/dimitar/medium). Използвай .onnx и съответния .onnx.json за базовия тест. Запиши точната ревизия при изтеглянето. Честотата на Dimitar е 22050 Hz. Конвертирай до 24000 Hz само на изхода за FortuneBite.
- [Лицензиране на Piper](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md) и [карта на Dimitar](https://huggingface.co/rhasspy/piper-voices/blob/main/bg/bg_BG/dimitar/medium/MODEL_CARD). Отдели условията за кода, изходния корпус, базовия модел и записите на говорителя.

## Допълнителни източници

- [eSpeak NG](https://github.com/espeak-ng/espeak-ng) за фонемизация. Провери конкретната инсталация с български текст.
- [Whisper](https://github.com/openai/whisper) за помощ при транскрипция. Ръчно потвърдената реплика има предимство.
- [PyTorch MPS](https://docs.pytorch.org/docs/stable/notes/mps.html) за проверка на Apple Silicon.
- [ONNX Runtime](https://onnxruntime.ai/docs/) за локален синтез.
- [bgmtts3](https://huggingface.co/monydochev/bgmtts3) за сравнение. Не е зависимост за обучение в GlasLab.

## Какво да предостави Христо

За началото са достатъчни файловете от този пакет. За дизайн са полезни снимка на предпочитан аудиоредактор и снимка на библиотека с гласове. За всеки бъдещ глас добави име, описание на тембъра, желано темпо и 3–5 изречения, които трябва да звучат особено добре.

За проверка на микрофона започни с 10–15 кратки записа от същия човек в тиха стая. Качи ги в локалното студио, без музика, ефекти или други говорители. Пази еднаква дистанция и сила. Първата серия служи за проверка на процеса. За първия сериозен експеримент планирай ориентировъчно 1–2 часа приети записи и прецени по тестовите проби дали са нужни още.

Не са нужни .env, пароли, API ключове, лични късмети, базата или целият проект FortuneBite. За по-късна интеграция прегледай само services/tts/api.py, apps/api/audio_worker.py, apps/api/audio.py и docs/06-VOICE.md в оригиналното репо, ако имаш разрешен достъп.
