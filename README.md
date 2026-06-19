# fitness-coach

An automated personal training coach powered by Claude AI and Garmin Connect data.

Every morning at 4:30 AM it wakes up, reads your Garmin metrics (sleep, HRV, body battery, recent activities, training load), and sends you a personalized workout plan for the day via Telegram — written as if a real coach who knows your history is talking to you.

On Mondays it also pulls your weekly training status (VO2max trend, acute/chronic load ratio, training status phase) and builds a full week plan.

## How it works

```
Cron (4:30 AM)
    → fitness_coach.py
        → Claude Code CLI (--resume for session continuity)
            → Garmin MCP tools (get_sleep, get_body_battery, get_hrv_status, ...)
            → Reads/writes state/fitness_memory.md (long-term athlete profile)
        → Telegram Bot API (sends the report)
```

The coach maintains a persistent memory file (`state/fitness_memory.md`) where it stores your profile, goals, injuries, and a rolling training log. This file grows over time and gives the coach the context to track your progression week over week.

## Requirements

- [Claude Code CLI](https://claude.ai/code) installed and authenticated
- [garmin-mcp](https://github.com/Tyler-Irving/garmin-mcp) configured as an MCP server in Claude Code settings
- A Telegram bot ([@BotFather](https://t.me/botfather)) with your chat ID
- Python 3.10+

## Setup

1. Clone this repo:
   ```bash
   git clone https://github.com/davidreinagarcia/fitness-coach
   cd fitness-coach
   ```

2. Copy and fill in the env file:
   ```bash
   cp .env.example .env
   # edit .env with your Telegram bot token and chat ID
   ```

3. Edit `state/fitness_memory.md` with your profile, goals, and any injuries.

4. Configure garmin-mcp in your Claude Code settings (`~/.claude/settings.json`):
   ```json
   {
     "mcpServers": {
       "garmin": {
         "command": "garmin-mcp",
         "args": ["stdio"]
       }
     }
   }
   ```

5. Install the cron job:
   ```bash
   sudo cp fitness-coach.cron /etc/cron.d/fitness-coach
   # edit the file to set your username and paths
   ```

6. Test it manually:
   ```bash
   python3 fitness_coach.py
   # or for the full Monday report:
   python3 fitness_coach.py --weekly
   ```

## Memory file

`state/fitness_memory.md` is the coach's long-term brain. Edit it directly to:
- Set or update your goals
- Log injuries or physical constraints
- Add context the coach should know

The coach reads it at the start of every session and appends to it after each report.

## Session continuity

Each run resumes the previous Claude session (`--resume`), so the coach accumulates context over time without you having to repeat yourself. The session ID is stored in `state/fitness_session_id.txt`.

## License

MIT
