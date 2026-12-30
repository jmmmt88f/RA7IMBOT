RA7 CONTROL + Telegram bot

- Project files remain separate in RA7_CONTROL/ and Botsp--main/.
- Install dependencies: pip install -r requirements.txt
- Start command: python run_both.py
- If either the website or Telegram bot process exits, run_both.py stops the other.
- The owner panel includes a per-account "تشغيل دائم" button.
- Permanent mode is saved in RA7 CONTROL's SQLite database. On website restart it
  attempts to start accounts marked permanent and retries disconnected accounts.
- The hosting service itself must remain running; no button can keep a stopped
  hosting container alive.
- Existing credentials remain encrypted; keep .ra7_credentials.key and
  ra7_control.sqlite3 backed up together.
