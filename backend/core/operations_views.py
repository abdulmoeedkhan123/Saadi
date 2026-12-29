from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie


@ensure_csrf_cookie
def operations_dashboard(request):
    if not request.user.is_authenticated:
        return HttpResponse("Authentication required.", status=401)
    return render(request, "core/operations_dashboard.html")
