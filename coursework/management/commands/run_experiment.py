from types import SimpleNamespace

import numpy as np
from django.core.management.base import BaseCommand

from coursework.allocation import optimal_allocation, queue_allocation

UNASSIGNED_COST = 4


def make_scenario(rng, students, teachers, per_teacher, capacity, skewed):
    topics = [
        SimpleNamespace(id=t * per_teacher + k, teacher_id=t)
        for t in range(teachers)
        for k in range(per_teacher)
    ]
    if skewed:
        ranks = rng.permutation(len(topics)) + 1
        weights = 1.0 / ranks
    else:
        weights = np.ones(len(topics))
    weights = weights / weights.sum()

    apps = []
    for s in range(students):
        picks = rng.choice(len(topics), size=3, replace=False, p=weights)
        for priority, idx in enumerate(picks, start=1):
            apps.append(
                SimpleNamespace(
                    student_id=s,
                    topic_id=topics[idx].id,
                    priority=priority,
                    topic=topics[idx],
                )
            )
    capacity_map = {t: capacity for t in range(teachers)}
    return apps, capacity_map


def evaluate(chosen, students):
    assigned = len(chosen)
    first = sum(1 for a in chosen if a.priority == 1)
    cost = sum(a.priority for a in chosen) + (students - assigned) * UNASSIGNED_COST
    return np.array([assigned, first, cost], dtype=float)


class Command(BaseCommand):
    help = "Серія експериментів: порівняння двох способів розподілу"

    def handle(self, *args, **options):
        trials = 100
        students, teachers, per_teacher, capacity = 30, 8, 5, 3
        self.stdout.write(
            f"Студентів: {students}, викладачів: {teachers}, "
            f"тем у кожного: {per_teacher}, ліміт: {capacity}, повторів: {trials}"
        )
        self.stdout.write("")

        scenarios = (
            ("Рівномірний попит на теми", False),
            ("Нерівномірний попит (є популярні теми)", True),
        )
        for label, skewed in scenarios:
            rng = np.random.default_rng(2026)
            queue_results = []
            optimal_results = []
            for _ in range(trials):
                apps, cap = make_scenario(
                    rng, students, teachers, per_teacher, capacity, skewed
                )
                queue_results.append(evaluate(queue_allocation(apps, cap), students))
                optimal_results.append(evaluate(optimal_allocation(apps, cap), students))
            queue = np.array(queue_results)
            optimal = np.array(optimal_results)

            self.stdout.write(self.style.SUCCESS(label))
            for name, data in (("За чергою", queue), ("Оптимальний", optimal)):
                mean = data.mean(axis=0)
                std = data.std(axis=0)
                self.stdout.write(
                    f"  {name}: призначено {mean[0]:.1f} ± {std[0]:.1f}, "
                    f"перший вибір {mean[1]:.1f} ± {std[1]:.1f}, "
                    f"сумарна ціна {mean[2]:.1f} ± {std[2]:.1f}"
                )
            better = int((optimal[:, 2] < queue[:, 2]).sum())
            equal = int((optimal[:, 2] == queue[:, 2]).sum())
            worse = trials - better - equal
            self.stdout.write(
                f"  Оптимальний кращий у {better} із {trials} повторів, "
                f"однаково у {equal}, гірше у {worse}"
            )
            self.stdout.write("")