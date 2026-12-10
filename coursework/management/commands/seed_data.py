import random

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from coursework.models import Application, Department, Student, Teacher, Topic

User = get_user_model()


class Command(BaseCommand):
    help = "Створює тестових викладачів, студентів, теми і заявки"

    def handle(self, *args, **options):
        random.seed(42)
        department, _ = Department.objects.get_or_create(
            name="Кафедра системного проєктування"
        )

        for i in range(1, 6):
            user, created = User.objects.get_or_create(
                username=f"seed_teacher{i:02d}",
                defaults={"first_name": "Тест", "last_name": f"Викладач{i}"},
            )
            if created:
                user.set_password("Test12345!")
                user.save()
            teacher, _ = Teacher.objects.get_or_create(
                user=user,
                defaults={"department": department, "position": "доцент", "max_students": 4},
            )
            for j in range(1, 4):
                Topic.objects.get_or_create(
                    teacher=teacher,
                    title=f"Тема {i}.{j}",
                    defaults={"description": "Тестовий опис теми."},
                )

        topics = list(Topic.objects.all())

        for k in range(1, 21):
            user, created = User.objects.get_or_create(
                username=f"seed_student{k:02d}",
                defaults={"first_name": "Тест", "last_name": f"Студент{k:02d}"},
            )
            if created:
                user.set_password("Test12345!")
                user.save()
            student, _ = Student.objects.get_or_create(
                user=user,
                defaults={"group": "ФЕІ-24" if k <= 10 else "ФЕІ-25", "course": 1},
            )
            if created:
                for priority, topic in enumerate(random.sample(topics, 3), start=1):
                    Application.objects.get_or_create(
                        student=student, topic=topic, defaults={"priority": priority}
                    )

        self.stdout.write(self.style.SUCCESS("Тестові дані створено."))