"""[Block (1) Start : Discord Autonomy & Strategy Reporter]"""

import json
import os
from typing import Any, Dict, List, Optional
import urllib.request


def send_intel_embed(
    webhook_url: str,
    title: str,
    description: str,
    fields: List[Dict[str, Any]],
    color: int = 0x3B82F6,
    footer: str = "OmniCore Autonomous Analyst",
) -> bool:
    if not webhook_url:
        print(f"[discord_intel:local] {title}\n{description}")
        for f in fields:
            print(f"  - {f['name']}: {f['value']}")
        return False

    payload = {
        "embeds": [
            {
                "title": title[:256],
                "description": description[:4000],
                "color": color,
                "fields": [
                    {
                        "name": str(f["name"])[:256],
                        "value": str(f["value"])[:1024],
                        "inline": bool(f.get("inline", False)),
                    }
                    for f in fields[:25]
                ],
                "footer": {"text": footer[:200]},
            }
        ]
    }
    req = urllib.request.Request(
        webhook_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "OmniCore/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return 200 <= resp.status < 300


def report_channel_proposal(
    proposed_name: str,
    category: str,
    score: float,
    pros: str,
    cons: str,
    trend_stats: str,
    webhook_url: Optional[str] = None,
) -> bool:
    url = webhook_url or os.environ.get("DISCORD_WEBHOOK_URL", "")
    cmd = f'python C:\\SandBox\\Projects\\omnicreator-manager\\manager_cli.py create "{proposed_name}" "{category}"'
    return send_intel_embed(
        webhook_url=url,
        title=f"New Channel Opportunity: {proposed_name} ({category})",
        description=f"Opportunity score: **{score:.1f}/10** — ready for your approval.",
        color=0x8B5CF6,
        fields=[
            {
                "name": "Trend & Demand Stats",
                "value": trend_stats or "N/A",
                "inline": False,
            },
            {"name": "Pros", "value": pros or "N/A", "inline": True},
            {"name": "Cons / Risks", "value": cons or "N/A", "inline": True},
            {
                "name": "Approve With One Command",
                "value": f"```powershell\n{cmd}\n```",
                "inline": False,
            },
        ],
    )


""" [Block (1) End : Discord Autonomy & Strategy Reporter]"""
