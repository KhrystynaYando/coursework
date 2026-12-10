import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from .models import Application, Teacher


def load_pending():
    """Заявки, які ще можна розглядати, і вільні місця у викладачів."""
    approved = Application.objects.filter(status="approved")
    busy_students = set(approved.values_list("student_id", flat=True))
    taken_topics = set(approved.values_list("topic_id", flat=True))

    used = {}
    for teacher_id in approved.values_list("topic__teacher_id", flat=True):
        used[teacher_id] = used.get(teacher_id, 0) + 1
    capacity = {t.id: t.max_students - used.get(t.id, 0) for t in Teacher.objects.all()}

    pending = (
        Application.objects.filter(status="pending")
        .select_related("topic")
        .order_by("created_at", "id")
    )
    apps = [
        a
        for a in pending
        if a.student_id not in busy_students and a.topic_id not in taken_topics
    ]
    return apps, capacity


def queue_allocation(apps, capacity):
    """Спосіб 1: заявки розглядаються за порядком подання."""
    capacity = dict(capacity)
    assigned = {}
    taken = set()
    for a in apps:
        teacher_id = a.topic.teacher_id
        if (
            a.student_id in assigned
            or a.topic_id in taken
            or capacity.get(teacher_id, 0) <= 0
        ):
            continue
        assigned[a.student_id] = a
        taken.add(a.topic_id)
        capacity[teacher_id] -= 1
    return list(assigned.values())


def optimal_allocation(apps, capacity):
    """Спосіб 2: максимум призначених студентів, потім мінімум суми пріоритетів."""
    n = len(apps)
    if n == 0:
        return []

    big = 100.0
    cost = np.array([a.priority - big for a in apps], dtype=float)

    rows = []
    upper = []
    for sid in sorted({a.student_id for a in apps}):
        rows.append([1.0 if a.student_id == sid else 0.0 for a in apps])
        upper.append(1.0)
    for tid in sorted({a.topic_id for a in apps}):
        rows.append([1.0 if a.topic_id == tid else 0.0 for a in apps])
        upper.append(1.0)
    for teid in sorted({a.topic.teacher_id for a in apps}):
        rows.append([1.0 if a.topic.teacher_id == teid else 0.0 for a in apps])
        upper.append(float(max(capacity.get(teid, 0), 0)))

    constraint = LinearConstraint(np.array(rows), -np.inf, np.array(upper))
    result = milp(
        c=cost,
        constraints=constraint,
        integrality=np.ones(n),
        bounds=Bounds(0, 1),
    )
    if result.x is None:
        return []
    return [a for a, x in zip(apps, result.x) if x > 0.5]