from django.contrib import admin

from .models import Application, Department, Student, Teacher, Topic

admin.site.register(Department)
admin.site.register(Teacher)
admin.site.register(Student)
admin.site.register(Topic)
admin.site.register(Application)