"""
Telegram bot  <->  NVIDIA free API

Send the bot a text message in Telegram, it answers with the model's reply.
Each chat keeps a short memory of the conversation. /reset clears it.

Formulae: any LaTeX in the reply is converted to readable Unicode text
(x², √(b²−4ac), α, ∑ ...). Formulae too complex for plain text (matrices,
big nested expressions) are rendered as an image and sent after the text.

Extra packages needed:  pip install unicodeit matplotlib
"""

import asyncio
import io
import logging
import os
import re
from collections import defaultdict, deque

import unicodeit
from dotenv import load_dotenv
from matplotlib.figure import Figure
from openai import APIError, APITimeoutError, AsyncOpenAI, RateLimitError
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ---------- Config ----------
load_dotenv()  # reads the .env file in the same folder

TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
NVIDIA_API_KEY = os.environ["NVIDIA_API_KEY"]

# Only these Telegram user IDs may use the bot (comma-separated in .env).
ALLOWED_USER_IDS = {
    int(x) for x in os.getenv("ALLOWED_USER_IDS", "").split(",") if x.strip()
}

#nvidia/nemotron-3.5-super-vl-120b-a12b

MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"
SYSTEM_PROMPT = (
    "You are a helpful assistant. Keep answers clear and concise. "
    "Write formulae in plain text using Unicode symbols whenever possible, "
    "e.g. x² + y² = r², (a+b)/2, √(b²−4ac), α, Σ, ∫. "
    "Only if a formula is too complex for plain text (matrices, stacked "
    "fractions, multi-line derivations), write it as LaTeX between $ ... $ "
    "delimiters. Never use any other markup for math."
)
MAX_HISTORY_MESSAGES = 20   # last N messages remembered per chat
TELEGRAM_LIMIT = 4000       # Telegram max is 4096 chars per message
MAX_FORMULA_IMAGES = 6      # cap on images sent per reply

client = AsyncOpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=NVIDIA_API_KEY,
    timeout=120,      # the free endpoint can be slow when busy
    max_retries=1,
)

# chat_id -> recent messages
histories: dict[int, deque] = defaultdict(lambda: deque(maxlen=MAX_HISTORY_MESSAGES))

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO
)
# httpx logs full URLs, which contain your bot token -> keep it quiet
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("bot")


# ---------- Math helpers ----------
# matches $$...$$, \[...\], \(...\), and $...$ (but not "$5 and $10")
MATH_RE = re.compile(
    r"\$\$(.+?)\$\$"
    r"|\\\[(.+?)\\\]"
    r"|\\\((.+?)\\\)"
    r"|(?<!\\)\$(?!\s)([^$\n]+?)(?<!\s)\$",
    re.DOTALL,
)
FRAC_CMD = re.compile(r"\\[dt]?frac\s*(?=\{)")
SQRT_CMD = re.compile(r"\\sqrt\s*(?=\{)")


def _group(s: str, i: int):
    """If s[i] is '{', return (content, index after matching '}'), else None."""
    if i >= len(s) or s[i] != "{":
        return None
    depth = 0
    for j in range(i, len(s)):
        if s[j] == "{":
            depth += 1
        elif s[j] == "}":
            depth -= 1
            if depth == 0:
                return s[i + 1:j], j + 1
    return None


def _wrap(s: str) -> str:
    """Add parentheses unless s is a single simple token."""
    s = s.strip()
    return s if re.fullmatch(r"[\w.]+", s) else f"({s})"


def _replace_fracs_and_roots(tex: str) -> str:
    """\\frac{a}{b} -> a/b with sensible brackets, \\sqrt{x} -> √(x)."""
    for _ in range(50):  # safety limit for malformed input
        m = FRAC_CMD.search(tex)
        if m:
            a = _group(tex, m.end())
            b = _group(tex, a[1]) if a else None
            if not (a and b):
                break
            tex = tex[:m.start()] + f"{_wrap(a[0])}/{_wrap(b[0])}" + tex[b[1]:]
            continue
        m = SQRT_CMD.search(tex)
        if m:
            a = _group(tex, m.end())
            if not a:
                break
            tex = tex[:m.start()] + f"√{_wrap(a[0])}" + tex[a[1]:]
            continue
        break
    return tex


def to_unicode(tex: str) -> str:
    tex = _replace_fracs_and_roots(tex)
    for junk in (r"\left", r"\right", r"\displaystyle", r"\textstyle"):
        tex = tex.replace(junk, "")
    return unicodeit.replace(tex)


def is_complex(tex: str, plain: str) -> bool:
    """True if the Unicode version still contains LaTeX leftovers."""
    return r"\begin" in tex or re.search(r"[\\{}^_]", plain) is not None


def render_formula(tex: str):
    """Render LaTeX to a PNG (BytesIO) with matplotlib; None if unsupported."""
    tex = re.sub(r"\\[dt]frac", r"\\frac", tex)
    tex = tex.replace(r"\displaystyle", "").replace(r"\textstyle", "")
    try:
        fig = Figure(figsize=(0.01, 0.01))
        fig.text(0, 0, f"${tex}$", fontsize=22)
        buf = io.BytesIO()
        fig.savefig(
            buf, format="png", dpi=200, bbox_inches="tight",
            pad_inches=0.2, facecolor="white",
        )
        buf.seek(0)
        return buf
    except Exception:
        return None  # matplotlib's mathtext doesn't support everything


def humanize_math(text: str):
    """
    Turn LaTeX in a reply into readable text.
    Returns (new_text, images) where images is a list of BytesIO PNGs for
    formulae that were too complex for plain text.
    """
    images: list[io.BytesIO] = []

    def convert(m):
        tex = next(g for g in m.groups() if g is not None).strip()
        plain = to_unicode(tex)
        if not is_complex(tex, plain):
            return plain
        if len(images) < MAX_FORMULA_IMAGES:
            buf = render_formula(tex)
            if buf:
                images.append(buf)
                return f"[formula {len(images)} - see image below]"
        return plain  # best effort if it can't be rendered

    return MATH_RE.sub(convert, text), images


# ---------- Helpers ----------
async def authorised(update: Update) -> bool:
    """Block strangers. If the allow-list is empty, tell the user their ID."""
    uid = update.effective_user.id
    if uid in ALLOWED_USER_IDS:
        return True
    await update.message.reply_text(
        f"Not authorised.\nYour Telegram user ID is: {uid}\n"
        "Put it in ALLOWED_USER_IDS in your .env file and restart the bot."
    )
    return False


def split_text(text: str, limit: int = TELEGRAM_LIMIT):
    """Split a long reply into Telegram-sized chunks, preferring line breaks."""
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = limit
        yield text[:cut]
        text = text[cut:].lstrip("\n")
    if text:
        yield text


async def keep_typing(chat, stop: asyncio.Event):
    """Show 'typing...' in Telegram until the model has answered."""
    while not stop.is_set():
        try:
            await chat.send_action(ChatAction.TYPING)
        except Exception:
            pass
        try:
            await asyncio.wait_for(stop.wait(), timeout=4)
        except asyncio.TimeoutError:
            pass


# ---------- Handlers ----------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await authorised(update):
        return
    await update.message.reply_text(
        "Hi! Send me any message and I'll answer using an LLM.\n"
        "/reset - forget the conversation so far"
    )


async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await authorised(update):
        return
    histories[update.effective_chat.id].clear()
    await update.message.reply_text("Conversation cleared.")


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await authorised(update):
        return

    chat_id = update.effective_chat.id
    history = histories[chat_id]
    history.append({"role": "user", "content": update.message.text})

    stop = asyncio.Event()
    typing_task = asyncio.create_task(keep_typing(update.effective_chat, stop))

    try:
        response = await client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "system", "content": SYSTEM_PROMPT}, *history],
            temperature=0.7,
            top_p=0.95,
            max_tokens=4096,
        )
        reply = (response.choices[0].message.content or "").strip()
        if not reply:
            reply = "(The model returned an empty reply. Try rephrasing.)"
        # History keeps the model's original text (with LaTeX), so its
        # context is unaffected; only what you see is converted.
        history.append({"role": "assistant", "content": reply})

    except APITimeoutError:
        history.pop()  # drop the unanswered question
        reply = "The NVIDIA endpoint timed out (the free tier is often busy). Try again in a minute."
    except RateLimitError:
        history.pop()
        reply = "Rate limit hit on the free API. Wait a bit and try again."
    except APIError as e:
        history.pop()
        log.exception("NVIDIA API error")
        reply = f"API error: {getattr(e, 'message', e)}"
    except Exception:
        history.pop()
        log.exception("Unexpected error")
        reply = "Something went wrong. Check the bot's console for details."
    finally:
        stop.set()
        await typing_task

    # Convert LaTeX -> readable text (+ images for complex formulae).
    # Runs in a thread because rendering images can take a moment.
    try:
        reply, images = await asyncio.to_thread(humanize_math, reply)
    except Exception:
        log.exception("Math conversion failed; sending the raw reply")
        images = []

    # Plain text (no parse_mode) so stray * or _ characters never break sending.
    for chunk in split_text(reply):
        await update.message.reply_text(chunk)

    for n, img in enumerate(images, 1):
        try:
            await update.message.reply_photo(photo=img, caption=f"Formula {n}")
        except Exception:
            log.exception("Could not send formula image %d", n)


# ---------- Main ----------
def main():
    app = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("reset", reset))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    log.info("Bot running. Press Ctrl+C to stop.")
    app.run_polling()


if __name__ == "__main__":
    main()
