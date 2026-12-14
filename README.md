# 🌿 Plantagotchi

Aplicație web dezvoltată în **Python (FastAPI)** și **SQLite** pentru gestionarea, monitorizarea și gamificarea îngrijirii plantelor de apartament, realizată în cadrul disciplinei *Proiect III / Instrumente de Dezvoltare Software*.

---

## ✨ Funcționalități principale

- **Dashboard de monitorizare & Statistici:** Afișează plantele active, numărul de plante care necesită atenție imediată, totalul udărilor efectuate și rata de supraviețuire.
- **Algoritm dinamic de stare de sănătate:** Calculează automat zilele rămase până la următoarea udare și clasifică fiecare plantă în **Optim** (verde), **Însetat** (galben) sau **Risc** (roșu).
- **Asistent AI pentru îngrijirea plantelor (Google Gemini API + Fallback):** Determină automat frecvența optimă de udare, necesarul de lumină și un sfat botanic specific pe baza denumirii speciei, cu mecanism automat de *fallback* offline.
- **Gamificare, Niveluri XP & Protecție Anti-Spam:**
  - `+10 XP` pentru udarea la timp (`0–2` zile înainte de termen);
  - `0 XP` dacă planta a fost deja udată în aceeași zi (prevenire spam);
  - `-5 XP` pentru supra-udare (udare mult prea devreme) sau întârziere.
  - Progresie pe ranguri: *🌱 Începător* → *🌿 Grădinar Amator* → *🌳 Botanist* → *👑 Maestru al Junglei*.
- **Cimitirul Plantelor (Soft Delete) & Restaurare:** Plantele ofilite sunt arhivate cu motivul și data pierderii fără a pierde istoricul, putând fi restaurate oricând în grădină.
- **Jurnal de Îngrijire (`care_logs`):** Evidență cronologică a tuturor udărilor, variațiilor de XP și arhivărilor.
- **Filtrare & Căutare:** Căutare rapidă după nume/specie și filtrare după statusul de sănătate.

---

## 🛠️ Tehnologii utilizate

- **Backend:** Python 3, FastAPI, Uvicorn, Pydantic
- **Frontend:** Jinja2 Templates, Bootstrap 5, JavaScript (Fetch API)
- **Bază de date:** SQLite3 (`users`, `plants`, `care_logs` cu constrângeri `FOREIGN KEY`)
- **Integrare AI:** Google Gemini API (`gemini-3.5-flash-lite`) via HTTP REST + bază botanică locală de rezervă
- **Testare & CI/CD:** Pytest (`TestClient`), GitHub Actions (`.github/workflows/ci.yml`)

---

## 📁 Structura proiectului

```text
Pr.III_Pena_Plantagotchi/
├── .github/workflows/
│   └── ci.yml                  # Pipeline GitHub Actions pentru rularea automata Pytest
├── app/
│   ├── database.py             # Initializare schema SQLite si conexiuni
│   ├── main.py                 # Rute UI (HTML) si endpoint-uri REST API
│   ├── plant_templates.json    # Catalog predefinit de specii
│   ├── schemas.py              # Modele de validare Pydantic
│   └── services.py             # Logica de business (sanatate, XP, niveluri, AI, Cimitir)
├── static/
│   └── style.css               # Stiluri personalizate
├── templates/
│   ├── base.html               # Layout principal si bara de navigare
│   ├── index.html              # Dashboard gradina, KPI, nivel XP si carduri plante
│   ├── add_plant.html          # Formular adaugare planta + buton "Genereaza cu AI"
│   ├── logs.html               # Jurnal cronologic al actiunilor (care_logs)
│   └── cemetery.html           # Cimitirul plantelor arhivate (Soft Delete)
├── tests/
│   └── test_plantagotchi.py    # Suita de teste unitare si de integrare (Pytest)
├── pytest.ini                  # Configurare Pytest
└── requirements.txt            # Dependente Python
```

---

## 🚀 Instalare și rulare locală

1. **Clonarea repository-ului și activarea mediului virtual:**
   ```bash
   git clone https://github.com/Andrei2709/Pr.III_Pena_Plantagotchi.git
   cd Pr.III_Pena_Plantagotchi
   python -m venv venv
   # Windows PowerShell:
   .\venv\Scripts\activate
   ```

2. **Instalarea dependențelor:**
   ```bash
   pip install -r requirements.txt
   ```

3. *(Opțional)* **Configurarea cheii Gemini API:**
   Creează un fișier `.env` în rădăcina proiectului (ignorat de Git) cu:
   ```env
   GEMINI_API_KEY=cheia_ta_google_ai_studio
   ```
   *(Dacă lipsește cheia sau nu există conexiune la internet, aplicația comută automat pe modul de rezervă botanic offline.)*

4. **Pornirea serverului:**
   ```bash
   python -m uvicorn app.main:app --reload
   ```
   Accesează aplicația la `http://127.0.0.1:8000` sau documentația interactivă Swagger UI la `http://127.0.0.1:8000/docs`.

---

## 🧪 Rularea testelor automate

```bash
pytest -v
```
