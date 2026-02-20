"""
KrakenAI Admin Agent
====================
Claude-powered agent that can read logs, modify code, manage orders,
and restart the trading bot. Triggered manually via Telegram or automatically
on errors.
"""

import os
import subprocess
import json
import shutil
import anthropic
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# ── Config ────────────────────────────────────────────────────────────────────

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
BOT_DIR = "/home/danliamcorris/kraken-trader/backend"
BACKUP_DIR = "/home/danliamcorris/kraken-trader/backups"

# Files Claude is allowed to write to
WRITABLE_FILES = [
    f"{BOT_DIR}/config.py",
    f"{BOT_DIR}/main.py",
    f"{BOT_DIR}/claude_brain.py",
    f"{BOT_DIR}/kraken_executor.py",
    f"{BOT_DIR}/market_data.py",
]

# ── Tool Definitions ──────────────────────────────────────────────────────────

TOOLS = [
    {
        "name": "run_bash",
        "description": "Execute a bash command on the VM and return stdout/stderr. Use for checking status, running scripts, etc. Avoid destructive commands.",
        "input_schema": {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": "The bash command to run"
                },
                "timeout": {
                    "type": "integer",
                    "description": "Timeout in seconds (default 30)",
                    "default": 30
                }
            },
            "required": ["command"]
        }
    },
    {
        "name": "read_file",
        "description": "Read the contents of a file on the VM.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Absolute path to the file"
                }
            },
            "required": ["path"]
        }
    },
    {
        "name": "write_file",
        "description": "Write content to a file. Automatically creates a backup first. Only works on whitelisted bot files.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Absolute path to the file"
                },
                "content": {
                    "type": "string",
                    "description": "Full file content to write"
                }
            },
            "required": ["path", "content"]
        }
    },
    {
        "name": "get_logs",
        "description": "Get recent logs from the kraken-trader systemd service.",
        "input_schema": {
            "type": "object",
            "properties": {
                "lines": {
                    "type": "integer",
                    "description": "Number of log lines to retrieve (default 100)",
                    "default": 100
                }
            }
        }
    },
    {
        "name": "restart_service",
        "description": "Restart the kraken-trader systemd service.",
        "input_schema": {
            "type": "object",
            "properties": {
                "reason": {
                    "type": "string",
                    "description": "Reason for restart (for logging)"
                }
            },
            "required": ["reason"]
        }
    },
    {
        "name": "stop_service",
        "description": "Stop the kraken-trader systemd service.",
        "input_schema": {
            "type": "object",
            "properties": {
                "reason": {
                    "type": "string",
                    "description": "Reason for stopping"
                }
            },
            "required": ["reason"]
        }
    },
    {
        "name": "kraken_get_open_orders",
        "description": "Get all open orders on Kraken via the trading bot's API.",
        "input_schema": {
            "type": "object",
            "properties": {}
        }
    },
    {
        "name": "kraken_cancel_order",
        "description": "Cancel a specific order on Kraken.",
        "input_schema": {
            "type": "object",
            "properties": {
                "order_id": {
                    "type": "string",
                    "description": "The Kraken order ID to cancel"
                }
            },
            "required": ["order_id"]
        }
    },
    {
        "name": "get_bot_status",
        "description": "Get the current status of the trading bot including balance, position, and service state.",
        "input_schema": {
            "type": "object",
            "properties": {}
        }
    },
    {
        "name": "task_complete",
        "description": "Signal that you have completed the requested task. Provide a summary of what was done.",
        "input_schema": {
            "type": "object",
            "properties": {
                "summary": {
                    "type": "string",
                    "description": "What was done and any important findings"
                },
                "success": {
                    "type": "boolean",
                    "description": "Whether the task was completed successfully"
                }
            },
            "required": ["summary", "success"]
        }
    }
]

# ── Tool Executor ─────────────────────────────────────────────────────────────

def execute_tool(tool_name: str, tool_input: dict) -> str:
    """Execute a tool call and return the result as a string."""

    try:
        if tool_name == "run_bash":
            command = tool_input["command"]
            timeout = tool_input.get("timeout", 30)
            result = subprocess.run(
                command, shell=True, capture_output=True,
                text=True, timeout=timeout
            )
            output = result.stdout + result.stderr
            return output[:8000] if output else "(no output)"

        elif tool_name == "read_file":
            path = tool_input["path"]
            with open(path, 'r') as f:
                content = f.read()
            return content[:10000]

        elif tool_name == "write_file":
            path = tool_input["path"]
            content = tool_input["content"]

            # Check whitelist
            if path not in WRITABLE_FILES:
                return f"ERROR: {path} is not in the writable files whitelist. Allowed: {WRITABLE_FILES}"

            # Create backup
            os.makedirs(BACKUP_DIR, exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = Path(path).name
            backup_path = f"{BACKUP_DIR}/{filename}.{timestamp}.bak"
            if os.path.exists(path):
                shutil.copy2(path, backup_path)

            # Write file
            with open(path, 'w') as f:
                f.write(content)

            return f"Written successfully. Backup saved to {backup_path}"

        elif tool_name == "get_logs":
            lines = tool_input.get("lines", 100)
            result = subprocess.run(
                f"sudo journalctl -u kraken-trader -n {lines} --no-pager",
                shell=True, capture_output=True, text=True, timeout=15
            )
            return result.stdout[-8000:] if result.stdout else result.stderr

        elif tool_name == "restart_service":
            reason = tool_input["reason"]
            result = subprocess.run(
                "sudo systemctl restart kraken-trader",
                shell=True, capture_output=True, text=True, timeout=30
            )
            if result.returncode == 0:
                return f"Service restarted successfully. Reason: {reason}"
            else:
                return f"Restart failed: {result.stderr}"

        elif tool_name == "stop_service":
            reason = tool_input["reason"]
            result = subprocess.run(
                "sudo systemctl stop kraken-trader",
                shell=True, capture_output=True, text=True, timeout=30
            )
            if result.returncode == 0:
                return f"Service stopped. Reason: {reason}"
            else:
                return f"Stop failed: {result.stderr}"

        elif tool_name == "kraken_get_open_orders":
            import urllib.request
            try:
                with urllib.request.urlopen("http://localhost:8080/api/status", timeout=5) as r:
                    data = json.loads(r.read())
                return json.dumps(data, indent=2)
            except Exception as e:
                return f"Could not reach bot API: {e}"

        elif tool_name == "kraken_cancel_order":
            order_id = tool_input["order_id"]
            import urllib.request
            payload = json.dumps({"order_id": order_id}).encode()
            req = urllib.request.Request(
                "http://localhost:8080/api/cancel-order",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.read().decode()
            except Exception as e:
                return f"Cancel failed: {e}"

        elif tool_name == "get_bot_status":
            import urllib.request
            try:
                with urllib.request.urlopen("http://localhost:8080/api/status", timeout=5) as r:
                    data = json.loads(r.read())
                # Also get service status
                svc = subprocess.run(
                    "sudo systemctl is-active kraken-trader",
                    shell=True, capture_output=True, text=True
                )
                data["service_state"] = svc.stdout.strip()
                return json.dumps(data, indent=2)
            except Exception as e:
                return f"Could not reach bot: {e}"

        elif tool_name == "task_complete":
            return "__TASK_COMPLETE__"

        else:
            return f"Unknown tool: {tool_name}"

    except Exception as e:
        return f"Tool error: {type(e).__name__}: {e}"


# ── Admin Agent Loop ──────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are the admin agent for KrakenAI Trader, an automated crypto trading bot running on a Google Cloud VM.

You have full access to the VM through your tools. Your job is to:
- Diagnose and fix errors in the trading bot
- Modify code, config, and settings when asked
- Monitor the bot's health
- Cancel or manage Kraken orders
- Restart the service when needed

The bot runs as a systemd service called 'kraken-trader'.
Bot files are at: /home/danliamcorris/kraken-trader/backend/
Key files: config.py, main.py, claude_brain.py, kraken_executor.py

Always:
1. Read relevant files/logs BEFORE making changes
2. Make targeted, minimal edits — don't rewrite entire files unless necessary
3. Create a backup before writing (write_file does this automatically)
4. Restart the service after code changes
5. Verify the fix worked by checking logs after restart
6. Call task_complete when done with a clear summary

Dan's trading setup:
- Balance: ~$34, Kraken Pro UK
- Shorts: 10x leverage, Longs: 1x spot only
- Target: $6-10 profit, max $10 loss per trade
- Pairs: SOL, DOGE, XRP, LINK, ADA, LTC, AVAX, ETH
"""

def run_agent(task: str, callback=None) -> str:
    """
    Run the admin agent for a given task.
    callback(message) is called with status updates for Telegram.
    Returns final summary.
    """
    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    messages = [{"role": "user", "content": task}]

    if callback:
        callback(f"🤖 Starting task:\n{task}")

    max_iterations = 20
    iteration = 0

    while iteration < max_iterations:
        iteration += 1

        response = client.messages.create(
            model="claude-sonnet-4-5-20250929",
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages
        )

        # Add assistant response to history
        messages.append({"role": "assistant", "content": response.content})

        # Check stop reason
        if response.stop_reason == "end_turn":
            # Extract text response
            text = next((b.text for b in response.content if hasattr(b, 'text')), "Done.")
            return text

        # Process tool calls
        tool_results = []
        for block in response.content:
            if block.type != "tool_use":
                continue

            tool_name = block.name
            tool_input = block.input

            if callback:
                callback(f"🔧 Using tool: `{tool_name}`")

            result = execute_tool(tool_name, tool_input)

            # Check for task complete signal
            if result == "__TASK_COMPLETE__":
                summary = tool_input.get("summary", "Task completed.")
                success = tool_input.get("success", True)
                icon = "✅" if success else "⚠️"
                final = f"{icon} {summary}"
                if callback:
                    callback(final)
                return final

            tool_results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": result
            })

        # Add tool results to history
        if tool_results:
            messages.append({"role": "user", "content": tool_results})

    return "Agent reached max iterations without completing task."


# ── Standalone test ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("Testing admin agent...")
    result = run_agent("Check the bot status and last 20 log lines. Tell me if everything looks healthy.")
    print(result)
