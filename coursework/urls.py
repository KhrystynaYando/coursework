from django.urls import path

from . import views

urlpatterns = [
    path("", views.topic_list, name="topic_list"),
    path("apply/<int:topic_id>/", views.apply_for_topic, name="apply"),
    path("my/", views.my_applications, name="my_applications"),
    path("teacher/", views.teacher_applications, name="teacher_applications"),
    path("teacher/<int:application_id>/<str:new_status>/", views.set_application_status, name="set_status"),
    path("dean/", views.dean_overview, name="dean_overview"),
    path("dean/export/", views.export_distribution_xlsx, name="export_xlsx"),
    path("dean/export-word/", views.export_distribution_docx, name="export_docx"),
    path("export/excel/", views.export_distribution_xlsx, name="export_teacher_xlsx"),
    path("export/word/", views.export_distribution_docx, name="export_teacher_docx"),
    path("teacher/topics/", views.teacher_topics, name="teacher_topics"),
    path("teacher/topics/new/", views.topic_edit, name="topic_new"),
    path("teacher/topics/<int:topic_id>/edit/", views.topic_edit, name="topic_edit"),
    path("teacher/topics/<int:topic_id>/delete/", views.topic_delete, name="topic_delete"),
    path("teachers/<int:teacher_id>/propose/", views.propose_topic, name="propose_topic"),
    path("dean/add-teacher/", views.add_teacher, name="add_teacher"),
    path("dean/add-student/", views.add_student, name="add_student"),
    path("dean/people/", views.people_list, name="people_list"),
    path("dean/people/student/<int:student_id>/delete/", views.delete_student, name="delete_student"),
    path("dean/people/teacher/<int:teacher_id>/delete/", views.delete_teacher, name="delete_teacher"),
    path("my/<int:application_id>/cancel/", views.cancel_application, name="cancel_application"),
    path("my/<int:application_id>/move/<str:direction>/", views.move_application, name="move_application"),
    path("dean/people/teacher/<int:teacher_id>/edit/", views.edit_teacher, name="edit_teacher"),
    path("dean/people/student/<int:student_id>/edit/", views.edit_student, name="edit_student"),
    path("dean/people/user/<int:user_id>/reset-password/", views.reset_password, name="reset_password"),
    path("my/topic/<int:topic_id>/edit/", views.edit_proposal, name="edit_proposal"),
    path("teachers/", views.teachers_list, name="teachers_list"),
    path("teachers/<int:teacher_id>/", views.teacher_detail, name="teacher_detail"),
]