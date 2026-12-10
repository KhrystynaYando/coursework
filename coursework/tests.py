#отримує поточну модель користувача, налаштовану в проекті
from django.contrib.auth import get_user_model
from django.test import TestCase
#функція, яка перетворює назву URL-маршруту на фактичну URL-адресу
from django.urls import reverse

from .allocation import load_pending, optimal_allocation, queue_allocation
from .models import Application, Department, Student, Teacher, Topic

User = get_user_model()
PASSWORD = "pass12345"


class BaseTestCase(TestCase):
    def setUp(self):
        self.department = Department.objects.create(name="Тестова кафедра")

        self.teacher1_user = User.objects.create_user("t1", password=PASSWORD)
        self.teacher1 = Teacher.objects.create(
            user=self.teacher1_user, department=self.department, max_students=1
        )
        self.teacher2_user = User.objects.create_user("t2", password=PASSWORD)
        self.teacher2 = Teacher.objects.create(
            user=self.teacher2_user, department=self.department, max_students=5
        )

        self.topic1 = Topic.objects.create(teacher=self.teacher1, title="Тема 1")
        self.topic2 = Topic.objects.create(teacher=self.teacher1, title="Тема 2")
        self.topic3 = Topic.objects.create(teacher=self.teacher2, title="Тема 3")
        self.topic4 = Topic.objects.create(teacher=self.teacher2, title="Тема 4")

        self.students = []
        for i in range(1, 4):
            user = User.objects.create_user(f"s{i}", password=PASSWORD)
            self.students.append(Student.objects.create(user=user, group="ТЕСТ-1"))
        self.s1, self.s2, self.s3 = self.students

    def login(self, username):
        self.client.login(username=username, password=PASSWORD)

    def apply(self, username, topic):
        self.login(username)
        self.client.post(reverse("apply", args=[topic.id]))

    def set_status(self, username, application, status):
        self.login(username)
        return self.client.post(reverse("set_status", args=[application.id, status]))

    def make_application(self, student, topic, priority=1):
        return Application.objects.create(student=student, topic=topic, priority=priority)


class ApplicationTests(BaseTestCase):
    def test_duplicate_application_is_not_created(self):
        self.apply("s1", self.topic1)
        self.apply("s1", self.topic1)
        self.assertEqual(Application.objects.filter(student=self.s1).count(), 1)

    def test_priority_is_assigned_in_order(self):
        self.apply("s1", self.topic1)
        self.apply("s1", self.topic3)
        priorities = list(
            Application.objects.filter(student=self.s1)
            .order_by("created_at")
            .values_list("priority", flat=True)
        )
        self.assertEqual(priorities, [1, 2])


class DistributionRulesTests(BaseTestCase):
    def test_teacher_limit_is_respected(self):
        # ПР-1: у першого викладача ліміт 1 студент
        a1 = self.make_application(self.s1, self.topic1)
        a2 = self.make_application(self.s2, self.topic2)
        self.set_status("t1", a1, "approved")
        self.set_status("t1", a2, "approved")
        a1.refresh_from_db()
        a2.refresh_from_db()
        self.assertEqual(a1.status, "approved")
        self.assertEqual(a2.status, "pending")

    def test_student_gets_only_one_topic(self):
        # ПР-2
        a1 = self.make_application(self.s1, self.topic1)
        a3 = self.make_application(self.s1, self.topic3, priority=2)
        self.set_status("t1", a1, "approved")
        self.set_status("t2", a3, "approved")
        a3.refresh_from_db()
        self.assertEqual(a3.status, "pending")

    def test_topic_goes_to_one_student(self):
        # ПР-3
        a1 = self.make_application(self.s1, self.topic3)
        a2 = self.make_application(self.s2, self.topic3)
        self.set_status("t2", a1, "approved")
        self.set_status("t2", a2, "approved")
        a2.refresh_from_db()
        self.assertEqual(a2.status, "pending")

    def test_teacher_cannot_change_foreign_application(self):
        # ПР-4
        a3 = self.make_application(self.s1, self.topic3)
        response = self.set_status("t1", a3, "approved")
        a3.refresh_from_db()
        self.assertEqual(response.status_code, 404)
        self.assertEqual(a3.status, "pending")

    def test_student_cannot_change_status(self):
        a1 = self.make_application(self.s1, self.topic1)
        self.set_status("s1", a1, "approved")
        a1.refresh_from_db()
        self.assertEqual(a1.status, "pending")


class AccessTests(BaseTestCase):
    def test_student_cannot_open_dean_page(self):
        self.login("s1")
        response = self.client.get(reverse("dean_overview"))
        self.assertEqual(response.status_code, 302)

    def test_superuser_can_open_dean_page(self):
        User.objects.create_superuser("boss", password=PASSWORD)
        self.login("boss")
        response = self.client.get(reverse("dean_overview"))
        self.assertEqual(response.status_code, 200)


class AlgorithmTests(BaseTestCase):
    def test_optimal_assigns_more_students_than_queue(self):
        # s1 першим подав заявку на тему 3 (пріоритет 1) і на тему 4 (пріоритет 2),
        # s2 хоче лише тему 3. Черга віддасть тему 3 студентові s1, а s2 залишиться без теми.
        self.make_application(self.s1, self.topic3, priority=1)
        self.make_application(self.s1, self.topic4, priority=2)
        self.make_application(self.s2, self.topic3, priority=1)
        apps, capacity = load_pending()
        self.assertEqual(len(queue_allocation(apps, capacity)), 1)
        self.assertEqual(len(optimal_allocation(apps, capacity)), 2)

class DeanEditTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        User.objects.create_superuser("boss", password=PASSWORD)

    def test_dean_can_change_teacher_limit(self):
        self.login("boss")
        response = self.client.post(
            reverse("edit_teacher", args=[self.teacher1.id]),
            {
                "last_name": "Новий",
                "first_name": "Викладач",
                "department": self.department.id,
                "position": "професор",
                "max_students": 3,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.teacher1.refresh_from_db()
        self.assertEqual(self.teacher1.max_students, 3)

    def test_limit_cannot_be_below_approved_count(self):
        for student, topic in ((self.s1, self.topic3), (self.s2, self.topic4)):
            app = self.make_application(student, topic)
            app.status = "approved"
            app.save()
        self.login("boss")
        self.client.post(
            reverse("edit_teacher", args=[self.teacher2.id]),
            {
                "last_name": "Тест",
                "first_name": "Викладач",
                "department": self.department.id,
                "position": "",
                "max_students": 1,
            },
        )
        self.teacher2.refresh_from_db()
        self.assertEqual(self.teacher2.max_students, 5)

    def test_student_cannot_open_edit_page(self):
        self.login("s1")
        response = self.client.get(reverse("edit_teacher", args=[self.teacher1.id]))
        self.assertEqual(response.status_code, 302)

    def test_dean_can_reset_password(self):
        self.login("boss")
        self.client.post(reverse("reset_password", args=[self.s1.user.id]))
        self.client.logout()
        self.assertFalse(self.client.login(username="s1", password=PASSWORD))
class ProposalEditTests(BaseTestCase):
    def make_proposal(self, student):
        topic = Topic.objects.create(
            teacher=self.teacher1, title="Стара назва", proposed_by=student
        )
        application = self.make_application(student, topic)
        return topic, application

    def edit_as_student(self, username, topic, title="Нова назва"):
        self.login(username)
        return self.client.post(
            reverse("edit_proposal", args=[topic.id]),
            {"title": title, "description": "Опис"},
        )

    def test_student_can_edit_own_proposal(self):
        topic, _ = self.make_proposal(self.s1)
        self.edit_as_student("s1", topic)
        topic.refresh_from_db()
        self.assertEqual(topic.title, "Нова назва")

    def test_student_can_edit_after_approval(self):
        topic, application = self.make_proposal(self.s1)
        application.status = "approved"
        application.save()
        self.edit_as_student("s1", topic)
        topic.refresh_from_db()
        self.assertEqual(topic.title, "Нова назва")

    def test_student_cannot_edit_foreign_proposal(self):
        topic, _ = self.make_proposal(self.s1)
        response = self.edit_as_student("s2", topic)
        topic.refresh_from_db()
        self.assertEqual(response.status_code, 404)
        self.assertEqual(topic.title, "Стара назва")

    def test_student_cannot_edit_teacher_topic(self):
        response = self.edit_as_student("s1", self.topic1)
        self.topic1.refresh_from_db()
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.topic1.title, "Тема 1")

    def test_teacher_can_edit_student_proposal_title(self):
        topic, _ = self.make_proposal(self.s1)
        self.login("t1")
        self.client.post(
            reverse("topic_edit", args=[topic.id]),
            {"title": "Назва від викладача", "description": ""},
        )
        topic.refresh_from_db()
        self.assertEqual(topic.title, "Назва від викладача")
        self.assertEqual(topic.proposed_by, self.s1)  # автор пропозиції не змінюється
class TeacherBrowseTests(BaseTestCase):
    def test_student_can_open_teachers_list(self):
        self.login("s1")
        response = self.client.get(reverse("teachers_list"))
        self.assertEqual(response.status_code, 200)

    def test_teacher_detail_shows_only_that_teachers_topics(self):
        self.login("s1")
        response = self.client.get(reverse("teacher_detail", args=[self.teacher1.id]))
        self.assertContains(response, "Тема 1")
        self.assertNotContains(response, "Тема 3")

    def test_foreign_proposal_is_hidden(self):
        Topic.objects.create(
            teacher=self.teacher1, title="Чужа пропозиція", proposed_by=self.s2
        )
        self.login("s1")
        response = self.client.get(reverse("teacher_detail", args=[self.teacher1.id]))
        self.assertNotContains(response, "Чужа пропозиція")

    def test_own_proposal_is_visible(self):
        Topic.objects.create(
            teacher=self.teacher1, title="Моя пропозиція", proposed_by=self.s1
        )
        self.login("s1")
        response = self.client.get(reverse("teacher_detail", args=[self.teacher1.id]))
        self.assertContains(response, "Моя пропозиція")

class TeacherEditAfterApprovalTests(BaseTestCase):
    def approve(self, application):
        application.status = "approved"
        application.save()

    def test_teacher_can_edit_topic_after_approval(self):
        application = self.make_application(self.s1, self.topic1)
        self.approve(application)
        self.login("t1")
        self.client.post(
            reverse("topic_edit", args=[self.topic1.id]),
            {"title": "Змінена назва", "description": "Новий опис"},
        )
        self.topic1.refresh_from_db()
        self.assertEqual(self.topic1.title, "Змінена назва")

    def test_teacher_can_edit_student_proposal_after_approval(self):
        topic = Topic.objects.create(
            teacher=self.teacher1, title="Від студента", proposed_by=self.s1
        )
        application = self.make_application(self.s1, topic)
        self.approve(application)
        self.login("t1")
        self.client.post(
            reverse("topic_edit", args=[topic.id]),
            {"title": "Виправлена назва", "description": ""},
        )
        topic.refresh_from_db()
        self.assertEqual(topic.title, "Виправлена назва")
        self.assertEqual(topic.proposed_by, self.s1)  # автор пропозиції не змінився

    def test_edit_returns_to_applications_page(self):
        self.login("t1")
        response = self.client.post(
            reverse("topic_edit", args=[self.topic1.id]) + "?next=applications",
            {"title": "Інша назва", "description": ""},
        )
        self.assertRedirects(response, reverse("teacher_applications"))

    def test_teacher_cannot_edit_foreign_topic(self):
        self.login("t1")
        response = self.client.post(
            reverse("topic_edit", args=[self.topic3.id]),
            {"title": "Чужа тема", "description": ""},
        )
        self.assertEqual(response.status_code, 404)
class ProposeToTeacherTests(BaseTestCase):
    def test_proposal_goes_to_chosen_teacher(self):
        self.login("s1")
        self.client.post(
            reverse("propose_topic", args=[self.teacher2.id]),
            {"title": "Моя ідея", "description": "Опис"},
        )
        topic = Topic.objects.get(title="Моя ідея")
        self.assertEqual(topic.teacher, self.teacher2)
        self.assertEqual(topic.proposed_by, self.s1)
        self.assertTrue(Application.objects.filter(student=self.s1, topic=topic).exists())

    def test_form_has_no_teacher_choice(self):
        self.login("s1")
        response = self.client.get(reverse("propose_topic", args=[self.teacher2.id]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="teacher"')

    def test_student_with_approved_topic_cannot_propose(self):
        application = self.make_application(self.s1, self.topic1)
        application.status = "approved"
        application.save()
        self.login("s1")
        self.client.post(
            reverse("propose_topic", args=[self.teacher2.id]),
            {"title": "Ще одна", "description": ""},
        )
        self.assertFalse(Topic.objects.filter(title="Ще одна").exists())

    def test_teacher_cannot_open_propose_page(self):
        self.login("t1")
        response = self.client.get(reverse("propose_topic", args=[self.teacher2.id]))
        self.assertEqual(response.status_code, 302)

    def test_unknown_teacher_gives_404(self):
        self.login("s1")
        response = self.client.get(reverse("propose_topic", args=[9999]))
        self.assertEqual(response.status_code, 404)