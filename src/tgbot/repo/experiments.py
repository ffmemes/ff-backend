from typing import Any

from sqlalchemy.dialects.postgresql import insert

from src.database import execute, experiment_assignment


async def assign_experiment(
    user_id: int,
    experiment_id: str,
    variant: str,
    assignment_metadata: dict[str, Any] | None = None,
) -> bool:
    """True only for the call that made the assignment, so it can gate a once-per-user event."""
    insert_query = (
        insert(experiment_assignment)
        .values(
            experiment_id=experiment_id,
            user_id=user_id,
            variant=variant,
            assignment_metadata=assignment_metadata or {},
        )
        .on_conflict_do_nothing(
            index_elements=["experiment_id", "user_id"],
        )
    )
    result = await execute(insert_query)
    return result.rowcount > 0
