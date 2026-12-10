from django.conf import settings
from django.db import models


class Department(models.Model):
    name = models.CharField("Назва кафедри", max_length=200)

    def __str__(self):
        return self.name


class Teacher(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    department = models.ForeignKey(Department, on_delete=models.PROTECT)
    position = models.CharField("Посада", max_length=100, blank=True)
    max_students = models.PositiveIntegerField("Ліміт студентів", default=5)

    def __str__(self):
        return self.user.get_full_name() or self.user.username


class Student(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    group = models.CharField("Група", max_length=50)
    course = models.PositiveIntegerField("Курс", default=1)

    def __str__(self):
        return self.user.get_full_name() or self.user.username


class Topic(models.Model):
    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE)
    title = models.CharField("Назва теми", max_length=300)
    description = models.TextField("Опис", blank=True)
    proposed_by = models.ForeignKey(
        Student,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="proposed_topics",
        verbose_name="Запропонував студент",
    )

    def __str__(self):
        return self.title


class Application(models.Model):
    STATUS_CHOICES = [
        ("pending", "Розглядається"),
        ("approved", "Підтверджено"),
        ("rejected", "Відхилено"),
    ]

    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    topic = models.ForeignKey(Topic, on_delete=models.CASCADE)
    priority = models.PositiveIntegerField("Пріоритет", default=1)
    status = models.CharField("Статус", max_length=20, choices=STATUS_CHOICES, default="pending")
    created_at = models.DateTimeField("Дата подання", auto_now_add=True)

    def __str__(self):
        return f"{self.student} → {self.topic} ({self.get_status_display()})"