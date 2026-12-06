"""Start-up on Windows: single instance, logging, the background start and restart, main().
"""
import logging
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
import discord

import status_store

import console_state as state
import database

logger = logging.getLogger(__name__)


# Single-instance lock: holding a local port means "the bot is running".
# The OS releases the port when the process exits, even after a crash,
# so there is no stale lock file to clean up.
INSTANCE_LOCK_PORT = 47831
instance_lock: socket.socket | None = None


def acquire_single_instance_lock() -> socket.socket | None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", INSTANCE_LOCK_PORT))
        sock.listen(1)
        return sock
    except OSError:
        sock.close()
        return None


LOG_PATH = Path(__file__).resolve().parent / "bot.log"
ERR_PATH = Path(__file__).resolve().parent / "bot.err"  # the background copy's stderr (crashes before logging)


def setup_logging() -> None:
    """Everything goes to bot.log (rotated at 1 MB). With a console, it is shown there too."""
    from logging.handlers import RotatingFileHandler

    background = "--background" in sys.argv
    has_console = not background and sys.stdout is not None and sys.stderr is not None
    if not has_console:  # pythonw: print() and stray writes would otherwise fail or vanish
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
        if sys.stderr is None:
            sys.stderr = sys.stdout
        # In the background, stderr is bot.err (set by the launcher): it catches a crash that happens
        # before logging starts, such as an import error, which would otherwise leave no trace.
    fmt = logging.Formatter("[%(asctime)s] [%(levelname)-7s] %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for noisy in ("httpx", "httpcore", "hpack"):  # one line per database request otherwise
        logging.getLogger(noisy).setLevel(logging.WARNING)
    file_handler = RotatingFileHandler(LOG_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)
    if has_console:
        console = logging.StreamHandler()
        console.setFormatter(fmt)
        root.addHandler(console)

    def log_uncaught(exc_type, exc, tb):
        logging.getLogger("main_bot").critical("Uncaught error", exc_info=(exc_type, exc, tb))
    sys.excepthook = log_uncaught
    threading.excepthook = lambda args: log_uncaught(args.exc_type, args.exc_value, args.exc_traceback)


def launch_background() -> bool:
    """Start a copy of the bot with no window, independent of this terminal. True if it started."""
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    cmd = [str(pythonw if pythonw.exists() else exe), str(Path(__file__).resolve().with_name("main_bot.py")), "--background"]
    detached = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    for flags in (detached | 0x01000000, detached):  # first try to also leave the terminal's job
        try:
            with open(ERR_PATH, "w", encoding="utf-8") as err:
                subprocess.Popen(cmd, cwd=str(Path(__file__).resolve().parent), creationflags=flags,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err,
                                 close_fds=True)
            return True
        except OSError:
            continue
    return False


def wait_until_running(timeout: float = 20.0) -> bool:
    """Audit B10: True once a bot copy holds the single-instance port. It CONNECTS to the port and
    never binds it, so checking can't stop the new copy from taking the lock."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            socket.create_connection(("127.0.0.1", INSTANCE_LOCK_PORT), timeout=0.5).close()
            return True
        except OSError:
            time.sleep(0.5)
    return False


def startup_error() -> str:
    """The end of bot.err: why a background copy died before its logging started."""
    try:
        lines = ERR_PATH.read_text(encoding="utf-8", errors="replace").strip().splitlines()
    except OSError:
        return ""
    return "\n".join(lines[-6:])




def running_elsewhere_message() -> str | None:
    """Never two copies on two computers (the move to the old laptop): the reason not to start, or None."""
    other = status_store.running_elsewhere()
    if other is None:
        return None
    return (f"The Discord bot is already running on another computer ({other}). Quit it there first "
            f"(type \"bot panel\" in #twin-console, then Quit completely), then start it here. If that computer "
            f"was switched off without quitting, wait a minute and try again.")


def main() -> None:
    """Run the bot (python main_bot.py). See PLAN.md, \"Bot panel and power\"."""
    global instance_lock
    setup_logging()
    _args = sys.argv[1:]
    if sys.platform == "win32" and "--background" not in _args and "--foreground" not in _args:
        # Started from a terminal or by double-clicking start_bot.bat: move to the background, so
        # closing the window does not stop the bot. (`python main_bot.py --foreground` stays here.)
        _probe = acquire_single_instance_lock()
        if _probe is None:
            print("The Discord bot is already running. Use the bot panel in Discord to restart or quit it.")
            sys.exit(1)
        _probe.close()
        elsewhere = running_elsewhere_message()
        if elsewhere:
            print(elsewhere)
            sys.exit(1)
        if launch_background():
            print("⏳ Starting the bot in the background…")
            if wait_until_running():
                print("✅ The bot is running in the background. You can close this window.")
                print(f"   It will say 'Bot is on' in Discord. Log file: {LOG_PATH}")
                sys.exit(0)
            print("❌ The bot did not start. The last lines of the error log:")
            print(startup_error() or f"   (nothing in {ERR_PATH.name}; see {LOG_PATH})")
            sys.exit(1)
        print("Could not start in the background, so it runs here (closing this window stops it).")

    instance_lock = acquire_single_instance_lock()
    if instance_lock is None:
        logger.error("The Discord bot is already running. Stop the other copy first, then start again.")
        print("The Discord bot is already running. Stop the other copy first, then start again.")
        sys.exit(1)

    elsewhere = running_elsewhere_message()
    if elsewhere:  # in the background, stderr is bot.err, which the starting window shows
        logger.error(elsewhere)
        print(elsewhere, file=sys.stderr)
        sys.exit(1)

    if not state.DISCORD_BOT_TOKEN:
        raise RuntimeError("DISCORD_BOT_TOKEN is not set in .env.")
    if state.OWNER_DISCORD_ID is None or state.CONSOLE_CHANNEL_ID is None:
        raise RuntimeError(
            "OWNER_DISCORD_ID and TWIN_CONSOLE_CHANNEL_ID must be set in .env "
            "(numeric Discord IDs). The bot refuses to start without them."
        )
    if database.supabase_admin is None:
        raise RuntimeError("SUPABASE_SERVICE_KEY must be set in .env: the bot can't read or save facts without it.")
    logger.info("Starting the bot (pid %s)", os.getpid())
    try:
        state.client.run(state.DISCORD_BOT_TOKEN, log_handler=None)  # returns after client.close() or Ctrl+C
    except (discord.LoginFailure, discord.ConnectionClosed) as exc:
        if isinstance(exc, discord.ConnectionClosed) and exc.code != 4004:
            raise  # any other disconnect: a real crash, reported on the next start
        # Audit B9: a rejected token is not a crash. Say so plainly and record a clean stop.
        logger.error("Discord rejected DISCORD_BOT_TOKEN. Put the current token in .env, then start again.")
        status_store.clear_marker()
        status_store.mark_quit("Discord rejected the bot token")
        sys.exit(1)
    status_store.clear_marker()  # a clean exit: the next start must not report a crash
    if not state.stopping and not state.restart_requested:
        status_store.mark_quit("stopped on the PC")  # e.g. Ctrl+C in --foreground mode
    if state.restart_requested:
        # Free the single-instance port first, or the new copy would refuse to start.
        instance_lock.close()
        if launch_background():
            logger.info("Restarting: a new copy was started in the background.")
        else:
            logger.error("Could not start a new copy. Run start_bot.bat yourself.")
    logger.info("The bot has stopped.")
