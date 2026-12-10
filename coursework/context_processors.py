from .models import Student, Teacher


def user_roles(request):
    if not request.user.is_authenticated:
        return {
            "is_student": False,
            "is_teacher": False,
            "is_dean": False,
        }

    return {
        "is_student": Student.objects.filter(user=request.user).exists(),
        "is_teacher": Teacher.objects.filter(user=request.user).exists(),
        "is_dean": (
            request.user.is_superuser
            or request.user.groups.filter(name="Кафедра").exists()
        ),
    }