"""Create Prefect automations for ff-backend.

Run AFTER serve_flows.py has registered deployments:
    python scripts/setup_automations.py

Idempotent — deletes and recreates all ff:* automations.
"""

import asyncio
import sys
from dataclasses import dataclass
from datetime import timedelta

from prefect.automations import Automation, EventTrigger, Posture
from prefect.client.orchestration import get_client
from prefect.events.actions import PauseDeployment, RunDeployment

DEPLOYMENT_NAMES = {
    "parse_tg": "Parse Telegram Channels/Parse Telegram Sources",
    "parse_vk": "Parse VK Groups/Parse VK Sources",
    "tg_pipeline": "Memes from Telegram Pipeline/TG Meme Pipeline",
    "vk_pipeline": "Memes from VK Pipeline/VK Meme Pipeline",
    "final_pipeline": "Final Memes Pipeline/Final Meme Pipeline",
    "stats_meme": "Calculate meme_stats/Calculate meme_stats",
    "stats_user": "Calculate user_stats/Calculate user_stats",
    "stats_source": "Calculate meme_source_stats/Calculate meme_source_stats",
    "stats_ums": "Calculate user_meme_source_stats/Calculate user_meme_source_stats",
    "describe": "Describe Memes (OpenRouter Vision)/Describe Memes (OpenRouter)",
}

PREFIX = "ff:"


COMPLETED = frozenset({"prefect.flow-run.Completed"})
FAILED = frozenset(
    {"prefect.flow-run.Failed", "prefect.flow-run.TimedOut", "prefect.flow-run.Crashed"}
)


@dataclass(frozen=True, slots=True)
class Rule:
    """When `watch` emits `events` (or, proactive, fails to), act on the `target` deployment."""

    name: str
    description: str
    watch: str
    target: str
    within_minutes: int = 0
    threshold: int = 1
    posture: Posture = Posture.Reactive
    events: frozenset[str] = COMPLETED
    action: type[RunDeployment] | type[PauseDeployment] = RunDeployment


def chain(source: str, target: str, name: str, description: str) -> Rule:
    return Rule(f"chain:{source}->{name}", description, source, target)


def monitor(key: str, minutes: int, description: str) -> Rule:
    return Rule(f"monitor:{key}", description, key, key, minutes, posture=Posture.Proactive)


def circuit(key: str, minutes: int, description: str) -> Rule:
    return Rule(
        f"circuit:{key}", description, key, key, minutes, 3, events=FAILED, action=PauseDeployment
    )


RULES = (
    chain("parse_tg", "tg_pipeline", "tg_pipeline", "TG parser -> TG pipeline"),
    chain("parse_vk", "vk_pipeline", "vk_pipeline", "VK parser -> VK pipeline"),
    chain("tg_pipeline", "final_pipeline", "final", "tg_pipeline -> final pipeline"),
    chain("vk_pipeline", "final_pipeline", "final", "vk_pipeline -> final pipeline"),
    monitor("stats_meme", 75, "Auto-retrigger: meme_stats not completed in 75 min"),
    monitor("stats_user", 75, "Auto-retrigger: user_stats not completed in 75 min"),
    monitor("parse_tg", 120, "Auto-retrigger: TG parser not completed in 2 hours"),
    monitor("final_pipeline", 180, "Safety net: final pipeline not completed in 3 hours"),
    circuit("parse_tg", 30, "Pause TG parser after 3 failures in 30 min"),
    circuit("parse_vk", 30, "Pause VK parser after 3 failures in 30 min"),
    circuit("describe", 60, "Pause describe_memes after 3 failures in 1h"),
)


async def resolve_deployment_ids() -> dict[str, str]:
    ids = {}
    async with get_client() as client:
        for key, name in DEPLOYMENT_NAMES.items():
            try:
                dep = await client.read_deployment_by_name(name)
                ids[key] = dep.id
                print(f"  + {key}: {dep.id}")
            except Exception as e:
                print(f"  - {key} ({name}): {e}")
    return ids


async def delete_existing_automations():
    async with get_client() as client:
        automations = await client.read_automations()
        count = 0
        for auto in automations:
            if auto.name.startswith(PREFIX):
                await client.delete_automation(auto.id)
                print(f"  Deleted: {auto.name}")
                count += 1
        if count == 0:
            print("  (none found)")


async def create_automations(ids: dict):
    created = 0
    for rule in RULES:
        if rule.watch not in ids or rule.target not in ids:
            continue
        trigger = EventTrigger(
            posture=rule.posture,
            expect=set(rule.events),
            match_related={
                "prefect.resource.id": f"prefect.deployment.{ids[rule.watch]}",
                "prefect.resource.role": "deployment",
            },
            threshold=rule.threshold,
            within=timedelta(minutes=rule.within_minutes),
        )
        automation = Automation(
            name=f"{PREFIX}{rule.name}",
            description=rule.description,
            trigger=trigger,
            actions=[rule.action(deployment_id=ids[rule.target])],
        )
        await automation.acreate()
        created += 1
        print(f"  Created: {automation.name}")

    print(f"\nTotal: {created} automations created.")


async def main():
    print("Step 1: Deleting existing ff:* automations...")
    await delete_existing_automations()

    print("\nStep 2: Resolving deployment IDs...")
    ids = await resolve_deployment_ids()

    if not ids:
        print("\nERROR: No deployments found. Start serve_flows.py first.")
        sys.exit(1)

    print(f"\nStep 3: Creating automations ({len(ids)} deployments found)...")
    await create_automations(ids)

    print("\nDone! Automations are active.")


if __name__ == "__main__":
    asyncio.run(main())
