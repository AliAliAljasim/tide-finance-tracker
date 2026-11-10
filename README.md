# Finance

A personal finance web app for Canadians. You upload bank and credit card statements and the app pulls the transactions out of them. It sorts each transaction into a spending category, and then shows where your money goes. It also tracks monthly budgets and contribution room for registered accounts (TFSA, FHSA, RRSP and others). An assistant can answer questions about your own data.

All AI runs locally through [Ollama](https://ollama.com). No statement text or financial data leaves the machine.

- **Backend:** Python / Flask
- **Frontend:** server-rendered Jinja templates with plain JavaScript and CSS (no build step)
- **Storage:** a local JSON file, used through a small Firestore-compatible client
- **AI:** a local LLM (default `qwen2.5:7b`) via Ollama, with structured JSON output

---

## Contents

- [Features](#features)
- [Getting started](#getting-started)
- [Running the app (Makefile)](#running-the-app-makefile)
- [Demo data](#demo-data)
- [Configuration](#configuration)
- [Project layout](#project-layout)
- [How it works](#how-it-works)
  - [Statement parsing pipeline](#statement-parsing-pipeline)
  - [Categorization](#categorization)
  - [Duplicate detection](#duplicate-detection)
  - [Account balances](#account-balances)
  - [Budgets](#budgets)
  - [Investing and registered accounts](#investing-and-registered-accounts)
  - [AI assistant](#ai-assistant)
  - [Storage](#storage)
- [Pages](#pages)
- [API reference](#api-reference)
- [Security and privacy](#security-and-privacy)
- [Testing](#testing)

---

## Features

| Area | What it does |
|---|---|
| **Accounts and auth** | Sign up and log in (bcrypt password hashing). Sessions expire after 30 minutes of inactivity. Password reset links are signed and expire after one hour. A welcome flow runs on first login. You can edit your profile, change your password, choose a light/dark/system theme and hide amounts. |
| **Bank accounts** | Chequing, savings and credit card accounts, each with an opening balance. The current balance is recalculated from confirmed transactions. |
| **Statement upload** | Upload a PDF, JPG or PNG (10 MB max). The app extracts the text (using OCR for scans), masks account numbers and parses the transactions with the local LLM. It then checks that the balances add up. |
| **Review before saving** | Parsed transactions go to a review screen first. There you can edit, add or delete rows, change categories, and keep or skip duplicates. Nothing counts until you confirm the statement. |
| **Auto-categorization** | The app uses your own rules for a merchant first, then keyword rules, then the LLM. Changing a category remembers it for that merchant. |
| **Summary and dashboard** | Monthly income and spending, a breakdown by category with the matching transactions, and recent activity. |
| **Budgets** | Monthly limits per category. An alert shows at 80% and again at 100% of a limit. |
| **Investing** | TFSA, FHSA, RRSP, RESP, RDSP, LIRA, RRIF and non-registered accounts. The app shows contribution room for each year, lifetime caps, RESP grant room (with carry-forward), and a warning before a contribution goes over the limit. You can also enter each account's market value to see the gain or loss against what you've put in. |
| **AI assistant** | Answers questions using a snapshot of your data. It can suggest adding an account, which you then confirm. |

---

## Getting started

### Requirements

- Python 3.10+
- [Ollama](https://ollama.com), optional but recommended. Without it, parsing uses a simple fallback parser, categorization uses keyword rules only, and the assistant is unavailable.
- `tesseract-ocr` system package, optional. Only needed to read scanned PDFs and photos.

### Install

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Optional: the local model used for parsing, categorization and the assistant
ollama pull qwen2.5:7b

# Optional: OCR for scanned statements (Debian/Ubuntu)
sudo apt install tesseract-ocr
```

### Run

```bash
make ollama   # start the local model server (if installed)
make start    # start the app in the background
```

Open <http://127.0.0.1:5000> and create an account.

---

## Running the app (Makefile)

The app runs in the background. Its PID is stored in `.app.pid` and its output is written to `app.log`.

| Command | Description |
|---|---|
| `make start` | Start the app at `http://127.0.0.1:5000`. Does nothing if it's already running. |
| `make down` | Stop the app. |
| `make restart` | `down`, then `start`. |
| `make status` | Show whether the app is running. |
| `make logs` | Follow `app.log`. |
| `make ollama` | Start `ollama serve` if it isn't already running. Logs go to `~/.ollama/serve.log`. |
| `make demo` | Load sample data, load the model and keep it in memory, then start the app. See [Demo data](#demo-data). |
| `make unload` | Remove the sample data, unload the model from memory, then restart the app. |

You can also run the app in the foreground with `.venv/bin/python app.py` (Flask debug mode, port 5000).

---

## Demo data

`make demo` fills an existing user account with realistic sample data:

- bank accounts with three months of confirmed statements (Aug–Oct 2026), plus early-November credit card activity
- one statement left waiting for review
- investing accounts with contributions logged and market values (except the RRSP, which shows an account without one)
- November spending set up so the budget alerts appear (Groceries over its limit, Dining past 80%)

Every document the script creates is tagged `sample: True`. `make unload` removes exactly those documents and nothing else.

The demo account's email isn't committed. Put it in an untracked `.demo.mk`:

```make
DEMO_EMAIL := you@example.com
```

or pass it on the command line:

```bash
make demo DEMO_EMAIL=you@example.com
make unload DEMO_EMAIL=you@example.com
```

The account must already exist, so sign up first. Both targets stop the app while seeding. The server keeps the data file in memory and would overwrite changes made while it runs. You can also run the script directly:

```bash
.venv/bin/python scripts/seed_demo_data.py --email you@example.com
.venv/bin/python scripts/seed_demo_data.py --email you@example.com --remove
```

---

## Configuration

Set these as environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `SECRET_KEY` | a development key | Signs session cookies and password reset tokens. **Set this in any real deployment.** |
| `FORCE_HTTPS` | unset | When `1`, redirects HTTP to HTTPS (based on `X-Forwarded-Proto`) and marks session cookies `Secure`. Use it behind a TLS-terminating proxy. |
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Ollama server address. Set it to an empty string to turn every AI step off. |
| `OLLAMA_MODEL` | `qwen2.5:7b` | Model tag used for every AI call (about 5 GB of RAM on CPU). |
| `OLLAMA_ASSISTANT_MODEL` | `OLLAMA_MODEL` | A separate model for the chat assistant only. On CPU, a smaller model such as `qwen2.5:3b` answers several times faster, while statement parsing keeps the larger, more accurate model. |
| `OLLAMA_KEEP_ALIVE` | `30m` | How long Ollama keeps a model in memory after each call. Ollama's own default is 5 minutes, after which the next question waits 1–2 minutes for the model to load again. |

The Makefile reads `OLLAMA_MODEL`, `OLLAMA_ASSISTANT_MODEL` and `DEMO_EMAIL`, from the command line or from `.demo.mk`, and passes the model settings on to the app. `make demo` loads both models and keeps them in memory for 3 hours. `make unload` unloads them.

> **Assistant speed.** On CPU, each answer takes roughly 12–46 seconds with `qwen2.5:7b`, and loading the model the first time takes about 2 minutes. For a faster assistant, run `ollama pull qwen2.5:3b` and set `OLLAMA_ASSISTANT_MODEL := qwen2.5:3b` in `.demo.mk`, or run on a machine with a GPU, which Ollama uses automatically.

---

## Project layout

```
app.py                 Flask app: page routes, JSON API, validation, balances, budgets
parsing.py             Statement pipeline: extract text / OCR -> mask -> LLM parse -> validate
categorization.py      Default categories, merchant normalization, keyword rules, LLM categorization, duplicate detection
registered.py          Contribution-room rules for TFSA/FHSA/RRSP/RESP/RDSP/LIRA/RRIF/non-registered (pure functions)
assistant.py           Builds the data snapshot and prompt for the AI assistant
llm.py                 Minimal Ollama client with JSON-schema structured output
firestore_db.py        Local JSON-file store with a Firestore-like API
templates/             Jinja page templates (base.html is the app shell)
static/js/             One script per page plus shared ui.js / shell.js
static/css/            Styles (app, auth, welcome, assistant, icon font)
scripts/
  seed_demo_data.py            Add/remove demo data for a user
  generate_test_statements.py  Regenerate the synthetic PDFs in tests/fixtures/
tests/                 pytest suite and fixture statements
.github/workflows/     CI: runs pytest on pull requests
instance/              Runtime data (not tracked): local_db.json, uploads/
```

---

## How it works

### Statement parsing pipeline

`POST /api/upload` (in `app.py`) uses the functions in `parsing.py`:

1. **Extract text** (`extract_text`). Reads the PDF text layer with `pdfplumber`. Scanned PDFs and images go through `pytesseract`. If OCR is needed but not available, the upload fails with a clear error and nothing is saved.
2. **Mask account numbers** (`mask_account_numbers`). Any run of 9 or more digits (spaces and dashes allowed) becomes `XXXX…1234` before the text goes anywhere else.
3. **Parse** (`parse_statement_text`). Sends the masked text to the local LLM with a fixed prompt and a JSON schema, and gets back the period, the opening and closing balances, and one record per transaction. The amount signs are then checked against the running balance, because small models often get debit and credit backwards. Credit cards are handled in reverse: the balance goes up when you buy something.
   *Without Ollama*, a small regex parser reads a simple line format so the flow can still be demoed. This is the format used by the test fixtures.
4. **Validate** (`validate_transactions`). Checks that opening balance + transactions = closing balance, and that every date falls inside the statement period. Rows that fail are flagged for review.
5. **Categorize** and **detect duplicates** (see below).

The transactions are saved as *unconfirmed* rows linked to the statement, and the user is sent to `/review/<statement_id>`. When the user confirms:

- unresolved duplicates are dropped (checked again against anything confirmed since the upload)
- the remaining rows are marked `confirmed`
- **the uploaded file is deleted**
- the account balance is recalculated

Discarding a statement deletes its rows and its file.

### Categorization

`categorize_transactions` in `categorization.py` assigns a category to each transaction, using the first of these that applies:

1. **Normalize** the merchant: `"GROCERY STORE #123"` → `grocery store` (the `merchant_key`).
2. **Your merchant rules.** When you change a transaction's category, the app remembers that category for its `merchant_key`.
3. **Keyword rules.** Ordered substring matches (`netflix` → Subscriptions, `payroll` → Salary, …).
4. **LLM.** Transactions still uncategorized are sent in batches of 15. Each one is limited to categories of the right kind: income for credits, expense for debits, and Transfers for either.
5. **Default.** Anything left becomes `Other` or `Other income`. A failed AI call never fails the upload.

Categories are global and created the first time they're needed. There are 5 income categories and 12 expense categories.

### Duplicate detection

A new transaction is marked as a duplicate if a *confirmed* transaction in the same account has the same date, amount and `merchant_key`. This catches re-uploaded or overlapping statements. On the review screen you can **Keep** a flagged row. Rows that are still flagged when you confirm are skipped.

### Account balances

`current_balance` = `opening_balance` ± the confirmed transactions:

- chequing / savings: opening + credits − debits
- credit card (amount owed): opening + debits − credits

### Budgets

A budget is a monthly limit for one expense category. The budget report adds up the confirmed debits in that category for the month and gives each budget a status: `ok`, `warning` (80% or more) or `over` (100% or more). Alerts appear on the Budgets page and in the app shell.

### Investing and registered accounts

Investing accounts are separate from bank accounts. They have no statements and no balance, only contribution limits and a log of contributions and withdrawals. They're stored as `registered_accounts`. `registered.py` calculates room year by year, from the account's `start_year` to the current year:

| Kind | Types | Rules |
|---|---|---|
| **annual** | TFSA, FHSA, RRSP | New room every Jan 1. **TFSA:** the year's limit plus everything withdrawn the year before. Unused room carries forward. **FHSA:** $8,000 a year, at most $8,000 of unused room carries forward, and a $40,000 lifetime cap. **RRSP:** the user enters the yearly room from their Notice of Assessment, and the penalty only applies past a $2,000 cushion. |
| **lifetime** | RESP ($50,000), RDSP ($200,000) | No yearly room, only a cap on total contributions. RESP also tracks the Canada Education Savings Grant (see below). |
| **none** | LIRA, RRIF, non-registered | No limits. The log is just a record of money in and out. |

**RESP grant (CESG).** The grant pays 20% of contributions. Every year adds $500 of grant room ($2,500 of contributions), and unused room carries forward. One year can pay at most $1,000 of grant (that year's $500 plus $500 caught up, which takes $5,000 of contributions), and $7,200 over the beneficiary's lifetime. Each year's row shows the grant room carried in, the most grant payable that year, the contributions needed to earn it, and the unused room carried into the next year. Enter `unused_grant` for grant room left over from before you started tracking (ask your RESP provider). The $7,200 lifetime cap only counts grants earned since tracking started.

**Market value.** Every investing account has an optional `market_value` that you enter by hand, for example from your latest statement. The app records the date in `market_value_date` whenever the value changes, and calculates:

- `net_invested`: contributions made before tracking, plus contributions minus withdrawals since
- `gain`: market value minus net invested

Clearing the value stops tracking it. The Investing page totals the market values of the accounts that have one.

When you set up an account, enter `starting_room` (from CRA My Account, as of Jan 1 of the start year) and, for FHSA and lifetime types, any `prior_contributions` made before you started tracking. If a contribution would go over the limit, the API returns a warning that explains the penalty and asks you to confirm before saving.

### AI assistant

The assistant (`assistant.py`, `POST /api/assistant`) doesn't use tools, because small local models are unreliable at arithmetic and at multi-step tool calls. Instead, the model gets a **JSON snapshot** with every total already calculated: accounts, investing room, this month's budgets, monthly spending for the last 12 months, and the 25 most recent transactions. It answers in a fixed JSON format: `{reply, action}`.

The only action it can take is *suggesting* a new bank or investing account. The server checks the suggestion with the same rules as the normal API, and the UI shows a card the user has to confirm. Only then is the regular accounts endpoint called. The model sees the 12 most recent messages, and each message is capped at 2,000 characters. It can use its own model (`OLLAMA_ASSISTANT_MODEL`; see [Configuration](#configuration)).

If Ollama isn't running, the endpoint returns `503` with a hint to run `make ollama`.

### Storage

`firestore_db.py` copies the subset of the `google-cloud-firestore` client API that the app uses (`collection`, `document`, `get`, `set`, `update`, `delete`, `add`, `where('==')`, `limit`, `stream`). Instead of a remote database, it stores everything in a single JSON file, `instance/local_db.json`. The file is held in memory and written atomically after every change. Because the API matches, you could switch to real Firestore without changing `app.py`.

Data model:

```
categories/{id}                         global: name, kind (income|expense), is_default
users/{uid}                             email, password_hash, name, preferences, ...
  accounts/{id}                         name, type, institution, opening_balance, current_balance
  statements/{id}                       account_id, status (processing|parsed|failed|confirmed), period, balances, balance_ok
  transactions/{id}                     account_id, statement_id, date, description, amount, type (debit|credit),
                                        merchant_key, category_id, flagged, flag_reason, is_duplicate, confirmed
  merchant_rules/{merchant_key}         category_id
  budgets/{category_id}                 amount
  registered_accounts/{id}              name, type, institution, start_year, starting_room, prior_contributions, annual_room,
                                        unused_grant (RESP), market_value, market_value_date
  registered_transactions/{id}          account_id, date, type (contribution|withdrawal), amount, note
```

> Only one app process should use the data file at a time. Stop the server before running scripts that change it.

---

## Pages

| Path | Page |
|---|---|
| `/` | Goes to the dashboard if you're logged in, otherwise to login |
| `/signup`, `/login`, `/logout` | Authentication |
| `/forgot-password`, `/reset-password/<token>` | Password reset |
| `/welcome` | First-run setup. Users without a name are sent here before any other page. |
| `/dashboard` | Overview: balances, recent transactions, budget alerts |
| `/accounts`, `/accounts/<id>` | Bank accounts and the transactions for one account |
| `/upload` | Upload a statement |
| `/review/<statement_id>` | Review and confirm parsed transactions |
| `/summary` | Monthly totals and category breakdown |
| `/budgets` | Monthly category budgets |
| `/investing`, `/investing/<id>` | Investing accounts and their contribution room |
| `/registered[/<id>]` | Old URLs, permanently redirected to `/investing` |

---

## API reference

Every endpoint except signup, login and password reset requires a logged-in session. Requests and responses are JSON, except the upload, which is `multipart/form-data`. Errors look like `{"error": "message"}` and come with a 4xx/5xx status.

### Auth and profile

| Method | Endpoint | Description |
|---|---|---|
| POST | `/api/signup` | Create an account |
| POST | `/api/login` | Log in |
| POST | `/api/forgot-password` | Create a reset link. The response is the same whether or not the email exists. |
| POST | `/api/reset-password` | Set a new password using a reset token |
| POST | `/api/change-password` | Change the password while logged in |
| GET / PUT | `/api/profile` | Read or update profile (name) |
| GET / PUT | `/api/preferences` | `theme` (`system` / `light` / `dark`), `hide_amounts` (bool) |

> No email service is connected yet. The reset link is printed to the server log, and in debug mode it's also returned as `dev_reset_url`.

### Accounts and statements

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/categories` | All categories |
| GET / POST | `/api/accounts` | List or create bank accounts (`name`, `type`, `institution`, `opening_balance`) |
| GET / PUT / DELETE | `/api/accounts/<id>` | Read, update or delete one account |
| GET | `/api/statements` | List statements |
| POST | `/api/upload` | Form fields: `file`, `account_id`, optional `period_start` / `period_end`. Returns `{statement_id}`, or `422` with `retry: true` if parsing failed. |
| GET | `/api/statements/<id>` | A statement and its transactions |
| DELETE | `/api/statements/<id>` | Discard a statement |
| POST | `/api/statements/<id>/transactions` | Add a row while reviewing |
| PUT / DELETE | `/api/statements/<id>/transactions/<tx_id>` | Edit or remove a row. Changing the category updates the merchant rule. |
| POST | `/api/statements/<id>/confirm` | Confirm. Returns `account_balance` and `skipped_duplicates`. |

### Reporting and budgets

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/transactions/recent?limit=8` | Latest confirmed transactions (1–50) |
| GET | `/api/summary/monthly` | Income and spending per month (up to 36 months) |
| GET | `/api/summary/categories` | Spending by category |
| GET | `/api/summary/categories/transactions` | The transactions behind one category total |
| GET | `/api/budgets` | Budget report with alerts |
| PUT / DELETE | `/api/budgets/<category_id>` | Set or remove a category's monthly budget |

### Investing

| Method | Endpoint | Description |
|---|---|---|
| GET / POST | `/api/registered` | List (with calculated room) or create investing accounts |
| GET / PUT / DELETE | `/api/registered/<id>` | Read, update or delete one. The account type can't be changed. A PUT can send only the fields that change, e.g. `{"market_value": 4500}`, or `null` to clear it. |
| POST | `/api/registered/<id>/transactions` | Body: `type` (`contribution` / `withdrawal`), `date`, `amount`, optional `note`. If a contribution would go over the limit, returns `409` with `confirm_required: true` and `over_by`. Send it again with `force: true` to save it anyway. |
| DELETE | `/api/registered/<id>/transactions/<tx_id>` | Remove a logged entry |

### Assistant

| Method | Endpoint | Description |
|---|---|---|
| POST | `/api/assistant` | Body: `{"messages": [{"role": "user"\|"assistant", "content": "..."}]}`. Returns `{reply, proposal}`, where `proposal` is `null` or `{endpoint, payload, summary}`. |

---

## Security and privacy

- Passwords are hashed with bcrypt and must be at least 8 characters.
- Session cookies are `HttpOnly` and `SameSite=Lax`, and also `Secure` when `FORCE_HTTPS=1`. A session expires after 30 minutes of inactivity.
- Password reset tokens are signed, expire after 1 hour, and the endpoint doesn't reveal whether an email has an account.
- Account numbers are masked before any statement text is processed. Uploaded files are deleted when the statement is confirmed, discarded, or fails to parse.
- Every AI call goes to a local Ollama server. Nothing is sent to a third-party service.
- Every user's data is stored under their own user document, and every API call is limited to the logged-in user.
- `instance/`, `*.json`, `.env` and `.demo.mk` are git-ignored.

---

## Testing

```bash
.venv/bin/pytest
```

`tests/conftest.py` sets `OLLAMA_HOST=""` for every test, so the suite never calls the LLM. Parsing uses the fallback parser and categorization uses keyword rules, which keeps the results deterministic. The suite covers the parsing pipeline, validation, categorization (including an accuracy check), onboarding, preferences, investing room rules, the assistant, and integration tests for each sprint.

GitHub Actions (`.github/workflows/tests.yml`) runs the suite on Python 3.12 and 3.14 for every pull request and every push to `main`. It needs neither Ollama nor Tesseract.

The fixture statements in `tests/fixtures/` are made-up data. To regenerate them (this needs `fpdf2`, which isn't in `requirements.txt`):

```bash
.venv/bin/pip install fpdf2
.venv/bin/python scripts/generate_test_statements.py
```
