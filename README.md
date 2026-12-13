# Exness Auto Trading Bot (Python)

Bot sederhana (EMA crossover) pakai **Exness Trading API** (REST).  
**Penting:** hanya untuk **akun Exness platform/Exness Terminal** (dibuat di PA: Open new account → Platform = Exness). **Akun MT4/MT5 tidak bisa** dipakai API ini.

## Setup
```bash
cd exness-trading-bot
python -m venv .venv && source .venv/bin/activate   # opsional
pip install -r requirements.txt
cp .env.example .env
# isi EXNESS_API_KEY, EXNESS_PRIVATE_KEY (Ed25519), EXNESS_ACCOUNT_ID, EXNESS_GATEWAY_HOST
```

## Cara pakai
```bash
python main.py --check          # tes discovery + ambil detail akun
python main.py --once           # evaluasi sinyal 1x (DRY_RUN default)
python main.py                  # loop (Ctrl+C untuk stop)
```
Set `DRY_RUN=0` di `.env` untuk kirim order beneran (risiko nyata).

## Catatan
- Mutating trading **async**: response awal = ACK; hasil final via Server Events / operation status.
- Bot ini contoh minimal (1 posisi, tanpa SL/TP/manajemen risiko lanjutan). Uji di akun kecil/demo dulu.
- Jangan commit `.env` / private key.
