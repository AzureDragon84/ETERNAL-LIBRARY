import sqlmodel as sq

from ..context import ctx
from ..core.taskman import TaskManager
from ..dao import ActivityType, Novel, UserActivity
from ..server.models.activity import UserActivityStats
from ..utils.time_utils import current_timestamp


class UserActivityService:
    def __init__(self) -> None:
        self.taskman = TaskManager(ctx.config.crawler.runner_concurrency)

    def record(self, user_id: str, activity_type: ActivityType, target_id: str) -> None:
        self.taskman.submit_task(self._record, user_id, activity_type, target_id)

    def _record(self, user_id: str, activity_type: ActivityType, target_id: str) -> None:
        ts = current_timestamp()
        with ctx.db.session() as sess:
            activity = sess.get(UserActivity, (user_id, activity_type, target_id))
            if activity is None:
                activity = UserActivity(
                    user_id=user_id,
                    activity_type=activity_type,
                    target_id=target_id,
                    updated_at=ts,
                )
                sess.add(activity)
            else:
                activity.visit_count += 1
                activity.updated_at = ts

            # Keep a live, retention-independent popularity counter on the novel
            # so the novel list can sort by it without touching this table.
            # A Core UPDATE avoids the BaseTable before_update hook (so it does
            # not bump updated_at) and increments atomically.
            if activity_type in (ActivityType.NOVEL, ActivityType.NOVEL_TRANSLATION):
                sess.exec(
                    sq.update(Novel)
                    .where(sq.col(Novel.id) == target_id)
                    .values(popularity=sq.col(Novel.popularity) + 1)
                )

            sess.commit()

    def get_user_stats(self, user_id: str) -> UserActivityStats:
        with ctx.db.session() as sess:
            rows = sess.exec(
                sq.select(
                    sq.col(UserActivity.activity_type),
                    sq.func.sum(UserActivity.visit_count),
                    sq.func.max(UserActivity.updated_at),
                )
                .where(UserActivity.user_id == user_id)
                .group_by(sq.col(UserActivity.activity_type))
            ).all()

        visits = {ActivityType(int(r[0])): int(r[1]) for r in rows}
        last_activity = max((int(r[2]) for r in rows), default=None)
        activity_count = sum(int(r[1]) for r in rows)

        return UserActivityStats(
            last_activity=last_activity,
            activity_count=activity_count,
            visits=visits,
        )
