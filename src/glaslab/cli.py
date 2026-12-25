import argparse
import subprocess
from pathlib import Path

from pydantic import ValidationError

from .client import GlasLab


def main():
    parser = argparse.ArgumentParser(prog="glaslab", description="Българска реч от текст")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("voices", help="Покажи гласовете")
    download = commands.add_parser("download", help="Изтегли ресурси за офлайн синтез")
    selection = download.add_mutually_exclusive_group(required=True)
    selection.add_argument("--all", action="store_true", help="Всички гласове")
    selection.add_argument("--voice", help="Един глас")
    speak = commands.add_parser("speak", help="Запиши реч във файл")
    speak.add_argument("text", metavar="ТЕКСТ")
    speak.add_argument("--voice", default="yavor")
    speak.add_argument("-o", "--output", type=Path, default=Path("speech.mp3"))
    speak.add_argument("--offline", action="store_true")
    speak.add_argument("--speed", type=float, default=1)
    speak.add_argument("--pitch", type=float, default=0)
    speak.add_argument("--volume-db", type=float, default=0)
    serve = commands.add_parser("serve", help="Стартирай HTTP API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", default=8765, type=int)
    args = parser.parse_args()
    if args.command == "serve":
        try:
            import uvicorn

            from .api import app
        except ModuleNotFoundError as e:
            if e.name not in {"uvicorn", "fastapi"}:
                raise
            parser.error("Инсталирай GlasLab с добавката [server].")
        uvicorn.run(app, host=args.host, port=args.port, access_log=False)
        return
    client = GlasLab(offline=getattr(args, "offline", False))
    try:
        if args.command == "voices":
            for v in client.voices():
                print(f"{v['id']:<12} {v['name']}")
        elif args.command == "download":
            print(client.download(args.voice))
        else:
            print(
                client.speak(
                    args.text,
                    args.voice,
                    args.output,
                    speed=args.speed,
                    pitch=args.pitch,
                    volume_db=args.volume_db,
                )
            )
    except ValidationError:
        parser.error("Провери гласа, текста и параметрите на записа.")
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as e:
        parser.error(str(e))
