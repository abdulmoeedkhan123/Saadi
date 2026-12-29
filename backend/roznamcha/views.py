from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie
from roznamcha.api import denied


@ensure_csrf_cookie
def workspace(request):
    error = denied(request)
    if error:
        from django.http import HttpResponse
        return HttpResponse(error.content, status=error.status_code, content_type="application/json")
    return render(request, "roznamcha/workspace.html")
