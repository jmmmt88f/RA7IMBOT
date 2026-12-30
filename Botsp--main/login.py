# login.py — ALLIFF launcher
import os, sys, time, threading
import requests, urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from config import *
from worker import load_bot_accounts, bot_worker
import api

__all__ = ['main']


def main():
    try:
        from cfonts import render
        print(render('ALLIFF', colors=['white', 'red'], align='center'))
    except Exception:
        pass
    console.print('[bold red]Telegram: KiraDevX[/bold red]')

    accs = load_bot_accounts()
    if accs:
        console.print(f'[cyan]Loaded {len(accs)} accounts from account.txt[/cyan]')

        def _spawn():
            for uid, pw in accs:
                threading.Thread(
                    target=bot_worker,
                    args=(uid, pw, REGION),
                    daemon=True,
                ).start()
                time.sleep(0.8)
        threading.Thread(target=_spawn, daemon=True).start()
    else:
        console.print('[yellow]account.txt فارغ — زيد UID:PASS[/yellow]')

    try:
        from telegram_bot import start_telegram_bot
        threading.Thread(target=start_telegram_bot, daemon=True).start()
    except Exception as e:
        console.print(f'[red]فشل تشغيل بوت تلغرام: {e}[/red]')

    app.run(host=API_HOST, port=API_PORT, threaded=True, use_reloader=False)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        console.print('\n[yellow]Shutdown[/yellow]')
        os._exit(0)
    except Exception as e:
        import traceback
        console.print(f'ErORr ¦ {e}')
        traceback.print_exc()