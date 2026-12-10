#тут вся логіка, пов'язана з переглядом тем та заявок студентами, викладачами та керівником кафедри
import string
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import transaction

from django import forms
import io
import secrets

from django.http import HttpResponse
#Бібліотека для створення Excel файлу з розподілом тем та заявок
from openpyxl import Workbook
from django.db.models import Count, Q
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
#таблиці бази даних
from .models import Application, Department, Student, Teacher, Topic

#ВСЕ ДЛЯ СТОРІНКИ СТУДЕНТА, ЯКИЙ ПОДАЄ ЗАЯВКИ НА ТЕМИ
@login_required
def topic_list(request):
    student = Student.objects.filter(user=request.user).first()
    is_teacher = Teacher.objects.filter(user=request.user).exists()

    # Загальні теми бачать усі; студент додатково бачить власні пропозиції
    topics_qs = Topic.objects.select_related("teacher__user", "teacher__department")
    if student is not None:
        topics_qs = topics_qs.filter(Q(proposed_by__isnull=True) | Q(proposed_by=student))
    else:
        topics_qs = topics_qs.filter(proposed_by__isnull=True)
    topics = list(topics_qs)

    statuses = {}
    has_approved = False
    if student is not None:
        applications = Application.objects.filter(student=student)
        statuses = {a.topic_id: a.get_status_display() for a in applications}
        has_approved = applications.filter(status="approved").exists()
    for topic in topics:
        topic.my_status = statuses.get(topic.id)

    return render(
        request,
        "coursework/topic_list.html",
        {
            "topics": topics,
            "is_student": student is not None,
            "is_teacher": is_teacher,
            "has_approved": has_approved,
            "is_dean": is_dean(request.user),
        },
    )


@login_required
@require_POST # дозволяє лише запит із кнопки форми, а не з простого посилання
def apply_for_topic(request, topic_id):
    student = Student.objects.filter(user=request.user).first()
    if student is None:
        return redirect("topic_list")
    topic = get_object_or_404(Topic, pk=topic_id) # якщо теми нема, повертає 404
    # Чужі пропозиції студентів недоступні для подання заявок
    if topic.proposed_by_id is not None and topic.proposed_by_id != student.id:
        return redirect("topic_list")
     # повторну заявку на ту саму тему не створюємо
    already = Application.objects.filter(student=student, topic=topic).exists()
    if not already:
        priority = Application.objects.filter(student=student).count() + 1
        Application.objects.create(student=student, topic=topic, priority=priority)
    return redirect("my_applications")


@login_required
def my_applications(request):
    student = Student.objects.filter(user=request.user).first()

    if student is None:
        return redirect("topic_list")

    applications = (
        Application.objects.filter(student=student)
        .select_related("topic__teacher__user")
        .order_by("priority")
    )

    return render(
        request,
        "coursework/my_applications.html",
        {
            "applications": applications,
            "student": student,
        },
    )

#ВСЕ ДЛЯ СТОРІНКИ ВИКЛАДАЧА, ЯКИЙ ПЕРЕГЛЯДАЄ ЗАЯВКИ НА ЙОГО ТЕМИ
@login_required
def teacher_applications(request):
    teacher = Teacher.objects.filter(user=request.user).first()

    if teacher is None:
        return redirect("topic_list")

    applications = (
        Application.objects.filter(topic__teacher=teacher)
        .select_related("student__user", "topic")
        .order_by("created_at")
    )

    approved_count = Application.objects.filter(
        topic__teacher=teacher,
        status="approved"
    ).count()

    return render(
        request,
        "coursework/teacher_applications.html",
        {
            "teacher": teacher,
            "applications": applications,
            "approved_count": approved_count,
        },
    )


@login_required
@require_POST
def set_application_status(request, application_id, new_status):
    teacher = Teacher.objects.filter(user=request.user).first()
# Лише викладач може змінювати статус, і лише на «approved» або «rejected»
    if teacher is None or new_status not in ("approved", "rejected"):
        return redirect("topic_list")
# на чужу заявку повернеться помилка 404
    application = get_object_or_404(Application, pk=application_id, topic__teacher=teacher)

    if new_status == "approved" and application.status != "approved":
# Скільки студентів у викладача вже підтверджено
        approved_count = Application.objects.filter(
            topic__teacher=teacher, status="approved"
        ).count()
    # Чи має цей студент іншу підтверджену тему
        student_has_topic = Application.objects.filter(
            student=application.student, status="approved"
        ).exists()
 # Чи ця тема вже закріплена за іншим студентом
        topic_taken = Application.objects.filter(
            topic=application.topic, status="approved"
        ).exists()
        if approved_count >= teacher.max_students or student_has_topic or topic_taken:
            return redirect("teacher_applications")

    application.status = new_status
    application.save()
    return redirect("teacher_applications")

#ВСЕ ДЛЯ СТОРІНКИ КЕРІВНИКА КАФЕДРИ, ЯКИЙ ПЕРЕГЛЯДАЄ ВСІ ЗАЯВКИ І РОЗПОДІЛ ТЕМ
def is_dean(user):
    return user.is_superuser or user.groups.filter(name="Кафедра").exists()


@login_required
def dean_overview(request):
    if not is_dean(request.user):
        return redirect("topic_list")
    
 # Для кожного викладача рахуємо кількість підтверджених заявок на його теми
    teachers = (
        Teacher.objects.select_related("user", "department")
        .annotate(
            approved=Count(
                "topic__application",
                filter=Q(topic__application__status="approved"),
            )
        )
        .order_by("user__last_name")
    )

# Студенти, у яких немає жодної підтвердженої заявки
    students_without_topic = (
        Student.objects.select_related("user")
        .exclude(application__status="approved")
        .order_by("group", "user__last_name")
    )
    return render(
        request,
        "coursework/dean_overview.html",
        {"teachers": teachers, "students_without_topic": students_without_topic},
    )
@login_required
@login_required
def export_distribution_xlsx(request):
    # Перевіряємо, хто хоче завантажити звіт
    if is_dean(request.user):
        applications = Application.objects.all()
    else:
        teacher = Teacher.objects.filter(user=request.user).first()

        if teacher is None:
            return redirect("topic_list")

        # Викладач бачить тільки заявки на власні теми
        applications = Application.objects.filter(topic__teacher=teacher)

    # Створюємо книгу Excel
    wb = Workbook()
    ws = wb.active
    ws.title = "Розподіл"

    ws.append([
        "Студент", "Група", "Тема", "Викладач",
        "Кафедра", "Пріоритет", "Статус"
    ])

    # Отримуємо всі заявки незалежно від статусу
    applications = applications.select_related(
        "student__user",
        "topic__teacher__user",
        "topic__teacher__department"
    ).order_by(
        "student__group",
        "student__user__last_name",
        "priority"
    )

    # Записуємо інформацію про кожну заявку
    for app in applications:
        ws.append([
            str(app.student),
            app.student.group,
            app.topic.title,
            str(app.topic.teacher),
            str(app.topic.teacher.department),
            app.priority,
            app.get_status_display(),
        ])

    # Встановлюємо ширину стовпців
    for col, width in zip("ABCDEFG", (28, 12, 50, 28, 36, 12, 16)):
        ws.column_dimensions[col].width = width

    # Формуємо файл для завантаження
    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = 'attachment; filename="rozpodil.xlsx"'

    wb.save(response)
    return response
@login_required
def export_distribution_docx(request):
    # Перевіряємо права користувача
    if is_dean(request.user):
        applications = Application.objects.all()
    else:
        teacher = Teacher.objects.filter(user=request.user).first()

        if teacher is None:
            return redirect("topic_list")

        applications = Application.objects.filter(topic__teacher=teacher)

    # Створюємо документ Word
    from docx import Document
    from docx.shared import Cm, Pt

    document = Document()

    document.add_heading("Звіт про розподіл тем курсових робіт", 0)

    # Створюємо таблицю
    headers = [
        "Студент", "Група", "Тема", "Викладач",
        "Кафедра", "Пріоритет", "Статус"
    ]

    table = document.add_table(rows=1, cols=7)
    table.style = "Table Grid"

    # Записуємо заголовки
    for i, header in enumerate(headers):
        table.rows[0].cells[i].text = header

    # Додаємо всі заявки
    applications = applications.select_related(
        "student__user",
        "topic__teacher__user",
        "topic__teacher__department"
    ).order_by(
        "student__group",
        "student__user__last_name",
        "priority"
    )

    for app in applications:
        row = table.add_row().cells
        values = [
            str(app.student),
            app.student.group,
            app.topic.title,
            str(app.topic.teacher),
            str(app.topic.teacher.department),
            str(app.priority),
            app.get_status_display(),
        ]

        for i, value in enumerate(values):
            row[i].text = str(value)

    # Встановлюємо альбомну орієнтацію сторінки
    section = document.sections[0]
    section.orientation = 1
    section.page_width, section.page_height = (
        section.page_height,
        section.page_width
    )

    # Зберігаємо документ у пам'яті
    from io import BytesIO

    buffer = BytesIO()
    document.save(buffer)
    buffer.seek(0)

    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    response["Content-Disposition"] = 'attachment; filename="rozpodil.docx"'

    return response

class TopicForm(forms.ModelForm):
    """Форма теми: викладач вводить лише назву й опис."""

    class Meta:
        model = Topic
        fields = ["title", "description"]
        labels = {"title": "Назва теми", "description": "Опис"}


@login_required
def teacher_topics(request):
    """Список тем поточного викладача із кількістю заявок на кожну."""

    teacher = Teacher.objects.filter(user=request.user).first()

    if teacher is None:
        return redirect("topic_list")

    topics = (
        Topic.objects.filter(teacher=teacher)
        .select_related("proposed_by__user")
        .annotate(app_count=Count("application"))
        .order_by("title")
    )

    return render(
        request,
        "coursework/teacher_topics.html",
        {
            "teacher": teacher,
            "topics": topics,
        },
    )


@login_required
def topic_edit(request, topic_id=None):
    """Створення (topic_id порожній) або редагування теми викладача.
    Редагувати можна будь-яку свою тему в будь-якому статусі заявок, зокрема
    пропозицію студента; автор пропозиції (proposed_by) при цьому не змінюється."""
    teacher = Teacher.objects.filter(user=request.user).first()
    if teacher is None:
        return redirect("topic_list")

    topic = None
    if topic_id is not None:
        # Викладач може редагувати лише свої теми
        topic = get_object_or_404(Topic, pk=topic_id, teacher=teacher)

    form = TopicForm(request.POST or None, instance=topic)
    if request.method == "POST" and form.is_valid():
        saved = form.save(commit=False)
        saved.teacher = teacher  # автором-викладачем завжди лишається поточний викладач
        saved.save()
        # Якщо прийшли зі сторінки заявок, повертаємось туди
        if request.GET.get("next") == "applications":
            return redirect("teacher_applications")
        return redirect("teacher_topics")
    return render(request, "coursework/topic_form.html", {"form": form, "topic": topic})


@login_required
@require_POST
def topic_delete(request, topic_id):
    """Видалення теми. Тему із заявками видаляти не можна."""
    teacher = Teacher.objects.filter(user=request.user).first()
    if teacher is None:
        return redirect("topic_list")
    topic = get_object_or_404(Topic, pk=topic_id, teacher=teacher)
    if not topic.application_set.exists():
        topic.delete()
    return redirect("teacher_topics")
class ProposalForm(forms.ModelForm):
    """Форма пропозиції теми студентом: викладач, назва, опис."""

    class Meta:
        model = Topic
        fields = ["teacher", "title", "description"]
        labels = {"teacher": "Викладач", "title": "Назва теми", "description": "Опис"}


@login_required
def propose_topic(request, teacher_id):
    """Студент пропонує власну тему саме тому викладачеві, зі сторінки якого прийшов."""
    student = Student.objects.filter(user=request.user).first()
    if student is None:
        return redirect("topic_list")
    teacher = get_object_or_404(
        Teacher.objects.select_related("user", "department"), pk=teacher_id
    )
    # Студент, який уже має підтверджену тему, нових пропозицій не подає
    if Application.objects.filter(student=student, status="approved").exists():
        return redirect("topic_list")

    form = TopicForm(request.POST or None)  # лише назва й опис, викладача вибирати не треба
    if request.method == "POST" and form.is_valid():
        topic = form.save(commit=False)
        topic.teacher = teacher
        topic.proposed_by = student
        topic.save()
        # Одразу подаємо заявку на цю тему з наступним за порядком пріоритетом
        priority = Application.objects.filter(student=student).count() + 1
        Application.objects.create(student=student, topic=topic, priority=priority)
        return redirect("my_applications")
    return render(request, "coursework/propose_topic.html", {"form": form, "teacher": teacher})
User = get_user_model()


def generate_password(length=10):
    """Випадковий пароль із літер і цифр (криптографічно безпечний генератор)."""
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


class UniqueUsernameMixin:
    """Перевірка, що логін ще не зайнятий (спільна для обох форм)."""

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError("Користувач із таким логіном уже існує.")
        return username


class TeacherCreateForm(UniqueUsernameMixin, forms.Form):
    username = forms.CharField(label="Логін", max_length=150)
    last_name = forms.CharField(label="Прізвище", max_length=150)
    first_name = forms.CharField(label="Ім'я", max_length=150)
    department = forms.ModelChoiceField(label="Кафедра", queryset=Department.objects.all())
    position = forms.CharField(label="Посада", max_length=100, required=False)
    max_students = forms.IntegerField(label="Ліміт студентів", min_value=1, initial=5)


class StudentCreateForm(UniqueUsernameMixin, forms.Form):
    username = forms.CharField(label="Логін", max_length=150)
    last_name = forms.CharField(label="Прізвище", max_length=150)
    first_name = forms.CharField(label="Ім'я", max_length=150)
    group = forms.CharField(label="Група", max_length=50)
    course = forms.IntegerField(label="Курс", min_value=1, max_value=6, initial=1)


@login_required
def add_teacher(request):
    """Адміністратор кафедри додає викладача й отримує одноразовий пароль."""
    if not is_dean(request.user):
        return redirect("topic_list")

    form = TeacherCreateForm(request.POST or None)
    created = None
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        password = generate_password()
        # transaction.atomic: або створюються обидва записи, або жодного
        with transaction.atomic():
            user = User.objects.create_user(
                username=data["username"],
                password=password,
                first_name=data["first_name"],
                last_name=data["last_name"],
            )
            Teacher.objects.create(
                user=user,
                department=data["department"],
                position=data["position"],
                max_students=data["max_students"],
            )
        created = {
            "username": user.username,
            "name": f"{data['last_name']} {data['first_name']}",
            "password": password,
        }
        form = TeacherCreateForm()  # порожня форма для наступного запису
    return render(
        request,
        "coursework/add_person.html",
        {"form": form, "created": created, "title": "Додати викладача"},
    )


@login_required
def add_student(request):
    """Адміністратор кафедри додає студента й отримує одноразовий пароль."""
    if not is_dean(request.user):
        return redirect("topic_list")

    form = StudentCreateForm(request.POST or None)
    created = None
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        password = generate_password()
        with transaction.atomic():
            user = User.objects.create_user(
                username=data["username"],
                password=password,
                first_name=data["first_name"],
                last_name=data["last_name"],
            )
            Student.objects.create(user=user, group=data["group"], course=data["course"])
        created = {
            "username": user.username,
            "name": f"{data['last_name']} {data['first_name']}",
            "password": password,
        }
        form = StudentCreateForm()
    return render(
        request,
        "coursework/add_person.html",
        {"form": form, "created": created, "title": "Додати студента"},
    )
@login_required
def people_list(request):
    """Список викладачів і студентів із кнопками видалення (для кафедри)."""
    if not is_dean(request.user):
        return redirect("topic_list")
    teachers = (
        Teacher.objects.select_related("user", "department")
        .order_by("user__last_name")
    )
    students = Student.objects.select_related("user").order_by("group", "user__last_name")
    return render(
        request,
        "coursework/people_list.html",
        {"teachers": teachers, "students": students},
    )


@login_required
@require_POST
def delete_student(request, student_id):
    """Видалення студента. Студента з підтвердженою темою видаляти не можна."""
    if not is_dean(request.user):
        return redirect("topic_list")
    student = get_object_or_404(Student, pk=student_id)
    name = str(student)
    if Application.objects.filter(student=student, status="approved").exists():
        messages.error(request, f"Студента {name} видалити не можна: у нього є підтверджена тема.")
        return redirect("people_list")
    with transaction.atomic():
        # Власні пропозиції студента видимі лише йому, тому їх видаляємо разом із ним
        Topic.objects.filter(proposed_by=student).delete()
        # Видалення користувача каскадно видаляє студента й усі його заявки
        student.user.delete()
    messages.success(request, f"Студента {name} видалено.")
    return redirect("people_list")


@login_required
@require_POST
def delete_teacher(request, teacher_id):
    """Видалення викладача. Якщо в нього є підтверджені студенти, видаляти не можна."""
    if not is_dean(request.user):
        return redirect("topic_list")
    teacher = get_object_or_404(Teacher, pk=teacher_id)
    name = str(teacher)
    if Application.objects.filter(topic__teacher=teacher, status="approved").exists():
        messages.error(request, f"Викладача {name} видалити не можна: у нього є підтверджені студенти.")
        return redirect("people_list")
    # Видалення користувача каскадно видаляє викладача, його теми й заявки на них
    teacher.user.delete()
    messages.success(request, f"Викладача {name} видалено.")
    return redirect("people_list")
def renumber_priorities(student):
    """Перенумеровує заявки студента підряд (1, 2, 3...) за поточним порядком."""
    applications = Application.objects.filter(student=student).order_by("priority", "id")
    for number, app in enumerate(applications, start=1):
        if app.priority != number:
            app.priority = number
            app.save(update_fields=["priority"])


@login_required
@require_POST
def cancel_application(request, application_id):
    """Студент скасовує власну заявку зі статусом «Розглядається»."""
    student = Student.objects.filter(user=request.user).first()
    if student is None:
        return redirect("topic_list")
    # Шукаємо лише серед власних заявок: чужу скасувати неможливо (404)
    app = get_object_or_404(Application, pk=application_id, student=student)
    if app.status == "pending":
        topic = app.topic
        app.delete()
        # Власну пропозицію студента без заявок прибираємо разом із заявкою
        if topic.proposed_by_id == student.id and not topic.application_set.exists():
            topic.delete()
        renumber_priorities(student)
    return redirect("my_applications")


@login_required
@require_POST
def move_application(request, application_id, direction):
    """Студент змінює порядок (пріоритет) власної заявки: вгору або вниз."""
    student = Student.objects.filter(user=request.user).first()
    if student is None or direction not in ("up", "down"):
        return redirect("topic_list")
    app = get_object_or_404(Application, pk=application_id, student=student)
    if app.status != "pending":
        return redirect("my_applications")

    renumber_priorities(student)  # гарантуємо, що пріоритети унікальні
    applications = list(Application.objects.filter(student=student).order_by("priority", "id"))
    index = [a.id for a in applications].index(app.id)
    other_index = index - 1 if direction == "up" else index + 1
    if 0 <= other_index < len(applications):
        first, second = applications[index], applications[other_index]
        first.priority, second.priority = second.priority, first.priority
        first.save(update_fields=["priority"])
        second.save(update_fields=["priority"])
    return redirect("my_applications")
class TeacherEditForm(forms.ModelForm):
    """Редагування викладача: ім'я, кафедра, посада, ліміт студентів."""

    last_name = forms.CharField(label="Прізвище", max_length=150)
    first_name = forms.CharField(label="Ім'я", max_length=150)

    class Meta:
        model = Teacher
        fields = ["department", "position", "max_students"]
        labels = {
            "department": "Кафедра",
            "position": "Посада",
            "max_students": "Ліміт студентів",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        user = self.instance.user
        self.fields["last_name"].initial = user.last_name
        self.fields["first_name"].initial = user.first_name
        self.order_fields(["last_name", "first_name", "department", "position", "max_students"])

    def clean_max_students(self):
        value = self.cleaned_data["max_students"]
        if value < 1:
            raise forms.ValidationError("Ліміт має бути не менше 1.")
        # Не можна поставити ліміт менший за вже підтверджених студентів
        approved = Application.objects.filter(
            topic__teacher=self.instance, status="approved"
        ).count()
        if value < approved:
            raise forms.ValidationError(
                f"Ліміт не може бути меншим за кількість підтверджених студентів ({approved})."
            )
        return value


class StudentEditForm(forms.ModelForm):
    """Редагування студента: ім'я, група, курс."""

    last_name = forms.CharField(label="Прізвище", max_length=150)
    first_name = forms.CharField(label="Ім'я", max_length=150)

    class Meta:
        model = Student
        fields = ["group", "course"]
        labels = {"group": "Група", "course": "Курс"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        user = self.instance.user
        self.fields["last_name"].initial = user.last_name
        self.fields["first_name"].initial = user.first_name
        self.order_fields(["last_name", "first_name", "group", "course"])


@login_required
def edit_teacher(request, teacher_id):
    """Керівник кафедри змінює дані викладача, зокрема ліміт студентів."""
    if not is_dean(request.user):
        return redirect("topic_list")
    teacher = get_object_or_404(Teacher.objects.select_related("user"), pk=teacher_id)
    form = TeacherEditForm(request.POST or None, instance=teacher)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            form.save()
            teacher.user.last_name = form.cleaned_data["last_name"]
            teacher.user.first_name = form.cleaned_data["first_name"]
            teacher.user.save(update_fields=["first_name", "last_name"])
        messages.success(request, "Дані викладача збережено.")
        return redirect("people_list")
    return render(
        request,
        "coursework/edit_person.html",
        {"form": form, "title": f"Редагувати викладача: {teacher}"},
    )


@login_required
def edit_student(request, student_id):
    """Керівник кафедри змінює дані студента."""
    if not is_dean(request.user):
        return redirect("topic_list")
    student = get_object_or_404(Student.objects.select_related("user"), pk=student_id)
    form = StudentEditForm(request.POST or None, instance=student)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            form.save()
            student.user.last_name = form.cleaned_data["last_name"]
            student.user.first_name = form.cleaned_data["first_name"]
            student.user.save(update_fields=["first_name", "last_name"])
        messages.success(request, "Дані студента збережено.")
        return redirect("people_list")
    return render(
        request,
        "coursework/edit_person.html",
        {"form": form, "title": f"Редагувати студента: {student}"},
    )


@login_required
@require_POST
def reset_password(request, user_id):
    """Керівник кафедри видає студентові чи викладачеві новий випадковий пароль."""
    if not is_dean(request.user):
        return redirect("topic_list")
    user = get_object_or_404(User, pk=user_id)
    # Дозволяємо лише для студентів і викладачів (не для адміністраторів)
    if not (
        Student.objects.filter(user=user).exists()
        or Teacher.objects.filter(user=user).exists()
    ):
        return redirect("people_list")
    password = generate_password()
    user.set_password(password)
    user.save(update_fields=["password"])
    return render(
        request,
        "coursework/password_result.html",
        {"person": user, "password": password},
    )
@login_required
def edit_proposal(request, topic_id):
    """Студент редагує назву й опис власної пропозиції теми (у будь-якому статусі заявки)."""
    student = Student.objects.filter(user=request.user).first()
    if student is None:
        return redirect("topic_list")
    # Лише теми, які запропонував цей студент; чужі й викладацькі дають 404
    topic = get_object_or_404(Topic, pk=topic_id, proposed_by=student)

    form = TopicForm(request.POST or None, instance=topic)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Тему змінено.")
        return redirect("my_applications")
    return render(request, "coursework/edit_proposal.html", {"form": form, "topic": topic})
@login_required
def teachers_list(request):
    """Список викладачів: кількість їхніх тем і вільних місць."""
    teachers = list(
        Teacher.objects.select_related("user", "department")
        .annotate(
            # distinct=True потрібен, бо обидва підрахунки йдуть через ті самі з'єднання таблиць
            topic_count=Count(
                "topic", filter=Q(topic__proposed_by__isnull=True), distinct=True
            ),
            approved=Count(
                "topic__application",
                filter=Q(topic__application__status="approved"),
                distinct=True,
            ),
        )
        .order_by("user__last_name")
    )
    for t in teachers:
        t.free_places = max(t.max_students - t.approved, 0)
    return render(request, "coursework/teachers_list.html", {"teachers": teachers})


@login_required
def teacher_detail(request, teacher_id):
    """Теми одного викладача з описами та кнопками подання заявки."""
    teacher = get_object_or_404(
        Teacher.objects.select_related("user", "department"), pk=teacher_id
    )
    student = Student.objects.filter(user=request.user).first()

    # Загальні теми викладача; студент додатково бачить власні пропозиції цьому викладачеві
    topics_qs = Topic.objects.filter(teacher=teacher)
    if student is not None:
        topics_qs = topics_qs.filter(Q(proposed_by__isnull=True) | Q(proposed_by=student))
    else:
        topics_qs = topics_qs.filter(proposed_by__isnull=True)
    topics = list(topics_qs.order_by("title"))

    # Статуси заявок цього студента (як у списку тем)
    statuses = {}
    has_approved = False
    if student is not None:
        applications = Application.objects.filter(student=student)
        statuses = {a.topic_id: a.get_status_display() for a in applications}
        has_approved = applications.filter(status="approved").exists()
    for topic in topics:
        topic.my_status = statuses.get(topic.id)

    approved = Application.objects.filter(topic__teacher=teacher, status="approved").count()
    return render(
        request,
        "coursework/teacher_detail.html",
        {
            "teacher": teacher,
            "topics": topics,
            "is_student": student is not None,
            "has_approved": has_approved,
            "free_places": max(teacher.max_students - approved, 0),
        },
    )