# 🚀 Deployen naar Render.com (Gratis!)

Render.com is de makkelijkste manier om jouw FastAPI portfolio online te zetten.  
Het heeft een **gratis tier** en werkt direct met GitHub.

---

## Stap 1 — Push je code naar GitHub

```bash
# In je portfolio-map:
git init
git add .
git commit -m "Initial commit: portfolio CMS"

# Maak een nieuw repo aan op github.com, dan:
git remote add origin https://github.com/JOUW-NAAM/portfolio.git
git branch -M main
git push -u origin main
```

> ⚠️ Controleer dat `.env` in je `.gitignore` staat — nooit wachtwoorden uploaden!

---

## Stap 2 — Account aanmaken op Render

Ga naar **https://render.com** en log in met je GitHub account.

---

## Stap 3 — Nieuwe Web Service aanmaken

1. Klik op **"New +"** → **"Web Service"**
2. Koppel je GitHub repository
3. Vul de instellingen in:

| Veld | Waarde |
|------|--------|
| **Name** | `portfolio` (of wat je wil) |
| **Region** | Frankfurt (EU) |
| **Branch** | `main` |
| **Runtime** | `Python 3` |
| **Build Command** | `pip install -r requirements.txt` |
| **Start Command** | `uvicorn main:app --host 0.0.0.0 --port $PORT` |

4. Kies **Free** plan → klik **"Create Web Service"**

---

## Stap 4 — Environment Variables instellen

In het Render-dashboard, ga naar **Environment** tab en voeg toe:

| Key | Value |
|-----|-------|
| `SECRET_KEY` | (genereer een lange willekeurige string) |
| `ADMIN_USERNAME` | `admin` |
| `ADMIN_PASSWORD` | (kies een sterk wachtwoord) |

> 💡 Tip om een goede SECRET_KEY te genereren:
> ```python
> python -c "import secrets; print(secrets.token_hex(32))"
> ```

---

## Stap 5 — Persistent Disk (voor de database)

Standaard wordt de SQLite database **gewist** bij elke deploy.  
Om je data te bewaren, voeg een **Persistent Disk** toe:

1. Ga naar **Disks** in je Render service
2. Klik **"Add Disk"**
3. Vul in:
   - **Name:** `portfolio-db`
   - **Mount Path:** `/data`
   - **Size:** 1 GB (gratis)

4. Pas daarna `database.py` aan (zie sectie hieronder ↓)

---

## database.py aanpassen voor Persistent Disk

```python
import os

# Op Render: gebruik /data/portfolio.db (persistent)
# Lokaal: gebruik ./portfolio.db
DB_PATH = os.getenv("DATABASE_PATH", "./portfolio.db")
DATABASE_URL = f"sqlite:///{DB_PATH}"
```

En voeg in Render de environment variable toe:
```
DATABASE_PATH = /data/portfolio.db
```

---

## Stap 6 — Deploy! 🎉

Render deployt automatisch zodra je naar GitHub pusht.

```bash
# Elke keer als je iets aanpast:
git add .
git commit -m "Update portfolio"
git push
# → Render pakt dit automatisch op en deployt opnieuw
```

---

## ✅ Checklist vóór go-live

- [ ] `SECRET_KEY` is een lange willekeurige string (niet de default)
- [ ] `ADMIN_PASSWORD` is een sterk wachtwoord
- [ ] `.env` staat in `.gitignore` (nooit op GitHub)
- [ ] Jouw naam staat in `templates/base.html`
- [ ] Contact info bijgewerkt in `templates/contact.html`
- [ ] Persistent Disk geconfigureerd (anders verlies je data bij deploy)

---

## 🔧 Problemen oplossen

**Site is traag bij eerste bezoek**  
→ Render's gratis tier "slaapt" na 15 minuten inactiviteit. De eerste request duurt dan ~30s. Upgrade naar de betaalde tier ($7/maand) om dit te vermijden.

**Database wordt gewist bij elke deploy**  
→ Je hebt geen Persistent Disk geconfigureerd. Zie Stap 5 hierboven.

**`ModuleNotFoundError`**  
→ Controleer dat alle packages in `requirements.txt` staan en dat de Build Command correct is.

**Admin login werkt niet**  
→ Controleer de Environment Variables in het Render dashboard.
