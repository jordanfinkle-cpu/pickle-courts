# Share and install Pickle Courts

This package is for **Codex on a Mac**, with Python 3.10 or later. It includes the booking workflow and helpers, but **no member accounts, passwords, sessions, or reservations**.

1. Unzip the package. Give Codex the extracted `pickle-courts` folder and say: **“Install this skill for me.”** It belongs in the receiving user's Codex skills directory, normally `~/.codex/skills/pickle-courts` in the desktop environment. If their installation uses another skills directory, Codex should use that directory instead.
2. Start a new chat or reload Codex if the skill is not discovered immediately.
3. Select **pickle-courts** from the `/` skill menu, or explicitly type **`$pickle-courts`**. Skill command availability depends on the client; `$pickle-courts` is the explicit invocation fallback.

The skill asks for the club, playing date, court, time/duration, account, and whether to book now or at release. Choose **Add account** to enter credentials into the local sign-in window. Credentials stay in that Mac's Keychain. Multiple accounts can be assigned to separate reservations and submitted concurrently.

For a scheduled local attempt, keep the Mac awake and Codex running. A reservation is confirmed only after Life Time verifies it. The one-time task stops after reporting its outcome.

Share this original package, not the runtime data folder at `~/Library/Application Support/pickle-courts`.

Invocation reference: [OpenAI skill and slash-command documentation](https://learn.chatgpt.com/docs/reference/slash-commands).
