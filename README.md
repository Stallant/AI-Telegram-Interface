# AI Telegram Interface

A lightweight Telegram-based interface for interacting with large language models (LLMs) using NVIDIA's free API offerings.

The project makes AI assistants accessible across devices that support Telegram, including smartphones, computers, and compatible Apple Watch Telegram clients, where conventional AI chat interfaces and text input options may be limited.

## Features

- **NVIDIA API integration** — interact with LLMs through NVIDIA's OpenAI-compatible API.
- **Cross-device accessibility** — access the assistant through Telegram.
- **Conversation memory** — retains the last 20 messages per chat for contextual conversations.
- **Mathematical expressions** — converts LaTeX into readable Unicode and attempts to render complex equations as images.
- **Access control** — restricts usage to authorized Telegram user IDs.
- **Automatic message splitting** — handles replies exceeding Telegram's message length limit.
- **Typing indicator** — displays a typing status while waiting for the model.
- **Error handling** — handles API errors, timeouts, and rate limits.

## Getting Started

### 1. Prerequisites

- Python 3.10 or newer
- A Telegram account
- An NVIDIA API key
- An active internet connection

### 2. Clone the repository

```bash
git clone https://github.com/Stallant/AI-Telegram-Interface.git
cd AI-Telegram-Interface
```

### 3. Install dependencies

```bash
python -m pip install python-telegram-bot openai python-dotenv unicodeit matplotlib
```

### 4. Obtain API credentials

**Telegram bot token**

1. Open [@BotFather](https://t.me/BotFather) on Telegram.
2. Send `/newbot` and follow the instructions.
3. Copy the generated bot token.

**NVIDIA API key**

1. Visit [NVIDIA Build](https://build.nvidia.com/).
2. Sign in or create an account.
3. Obtain an API key for NVIDIA's hosted model API.

### 5. Configure environment variables

Create a file named `.env` in the root folder of the project, alongside `bot.py`, with the following format:

```env
TELEGRAM_BOT_TOKEN=
NVIDIA_API_KEY=
ALLOWED_USER_IDS=
```

Fill in the values with your credentials and Telegram user IDs.

| Variable | Description |
| --- | --- |
| `TELEGRAM_BOT_TOKEN` | Bot token obtained from BotFather. |
| `NVIDIA_API_KEY` | API key obtained from NVIDIA. |
| `ALLOWED_USER_IDS` | Comma-separated list of authorized numeric Telegram user IDs. |

For example, to authorize multiple users:

```env
ALLOWED_USER_IDS=123456789,987654321
```

If you do not know your Telegram user ID, leave `ALLOWED_USER_IDS` empty, start the bot, and send it `/start`. The bot will respond with your user ID. Add it to `.env` and restart the bot.

> **Security:** Never share your API keys or bot token. The `.env` file is excluded from Git through `.gitignore`. Do not commit it to GitHub.

### 6. Run the bot

```bash
python bot.py
```

On Windows, you can alternatively double-click `run.bat`.

Open your bot in Telegram, send `/start`, and begin chatting. Keep the host computer and bot process running to maintain access.

## Bot Commands

| Command | Description |
| --- | --- |
| `/start` | Display the welcome message and instructions. |
| `/reset` | Clear the current chat's conversation history. |

Send any regular text message to interact with the configured LLM.

## Model Configuration

The default model configured in `bot.py` is:

```python
MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"
```

You can replace this value with another compatible model available through NVIDIA's API.

Other configurable settings in `bot.py` include:

| Setting | Default | Description |
| --- | --- | --- |
| `MAX_HISTORY_MESSAGES` | `20` | Number of recent messages retained per chat. |
| `TELEGRAM_LIMIT` | `4000` | Maximum characters per outgoing text chunk. |
| `MAX_FORMULA_IMAGES` | `6` | Maximum formula images per response. |
| `SYSTEM_PROMPT` | Concise assistant | Controls the assistant's behavior and response style. |

## How It Works

```mermaid
flowchart LR
    A[Telegram User] --> B[Python Telegram Bot]
    B --> C[NVIDIA API]
    C --> B
    B --> D[Response and Math Formatting]
    D --> A
```

The bot checks the sender's user ID, forwards the message and recent conversation history to NVIDIA's API, formats the response, and sends it back through Telegram.

## Project Structure

```text
AI-Telegram-Interface/
├── bot.py       # Main bot implementation
├── run.bat      # Windows launch script
├── .env         # Local credentials (create manually)
├── .gitignore   # Excludes credentials from Git
└── README.md    # Project documentation
```

## Limitations

- The host machine must remain online while the bot is in use.
- Conversation history is stored in memory and is lost when the bot restarts.
- NVIDIA's free API offerings are subject to availability and rate limits.
- User input is currently text-only, even if the configured model supports other modalities.
- Some complex LaTeX expressions may not render correctly and fall back to text.
- Apple Watch access depends on the capabilities of the Telegram client being used.
- Messages and recent conversation context are sent to NVIDIA's hosted API for processing.

## Technologies Used

- Python
- python-telegram-bot
- NVIDIA API
- OpenAI Python SDK
- python-dotenv
- Unicodeit
- Matplotlib
